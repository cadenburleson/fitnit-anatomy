"""Split the v2 generated écorché (source/own/body_v2.glb) into named surface muscles.

One command reproduces everything (about 15 minutes, one GPU for P3-SAM):

    python3 pipeline/split/split_v2.py all

Steps (each can be run alone):
    import   Blender imports body_v2.glb                     -> $SCRATCH/raw.npz
    prep     merge, decimate to ~250k faces, groove depth  -> source/own/labels/work.ply, $SCRATCH/work.npz
    views    gridded seed-placement views (Blender)        -> $SCRATCH/views/ (their .json camera files are what
                                                              the seeds are cast through)
    p3sam    P3-SAM automatic segments (partllm env, GPU)  -> $SCRATCH/p3sam.npz
    label    seeds -> groove-weighted growth -> graph cut  -> face_labels.npy, labels.json, $SCRATCH/label_dbg.npz
    render   colour-coded renders (Blender)                -> build/split/renders/
    report   per-label stats and the report                -> build/split/stats.json, source/own/labels/report.md
    qa       seed views coloured by label, seeds drawn     -> $SCRATCH/qa/annotated/ (for checking seeds)

Method:
  0. Grooves: band-pass depth of the surface below a smoothed copy of itself (fibre striations smoothed away,
     per-limb shrinkage removed, averaged with its mirror image so both sides cut alike).
  1. Region prior: per-muscle seed points (pipeline/split/seeds_v2.py, placed by eye on gridded views against
     public-domain anatomy plates), mirrored to the other side and nudged out of grooves. All seeds grow
     at once over the face graph (multi-source Dijkstra) with a step cost that rises steeply in grooves, so each
     label first fills its own belly and the growth fronts meet in the grooves.
  2. Graph cut: Potts alpha-expansion over face adjacency. Unary = squared distance (4 mm scale) from the label's
     grown region; seed faces are hard. Pairwise = cut length, cheap in grooves, on concave creases and on P3-SAM
     segment borders, expensive across smooth surface.
  3. Clean-up: single triangles poking across a border join their neighbours; any patch of a label other than its
     largest (and not holding a seed) joins the neighbour it shares the longest border with.
  Hands (past a wrist plane) and feet (below the ankle band) are fixed by geometry.
No third-party 3D model data is read anywhere.
"""
import json
import os
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v2_common import (ROOT, GLB, OUT, RENDERS, SCRATCH, BLENDER, P3SAM_PY, TARGET_FACES, to_canon, from_canon,
                       edges_of, vertex_normals, smooth_operator, laplacian_smooth)

HERE = os.path.dirname(os.path.abspath(__file__))
os.makedirs(SCRATCH, exist_ok=True)
os.makedirs(RENDERS, exist_ok=True)
os.makedirs(OUT, exist_ok=True)


def blender(script, *args):
    cmd = [BLENDER, "-b", "--factory-startup", "-P", os.path.join(HERE, script), "--", *map(str, args)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if line.startswith("[") or "Error" in line or "Traceback" in line:
            print(line)
    if r.returncode != 0:
        print(r.stderr[-3000:])
        raise SystemExit(f"blender {script} failed")


# ------------------------------------------------------------------------------------------------ import / prep
def step_import():
    blender("v2_import.py", GLB, os.path.join(SCRATCH, "raw.npz"))


def step_prep():
    import trimesh
    import fast_simplification
    t0 = time.time()
    d = np.load(os.path.join(SCRATCH, "raw.npz"))
    m = trimesh.Trimesh(d["v"].astype(np.float64), d["f"], process=False)
    m.merge_vertices()
    V, F = m.vertices, m.faces
    if len(F) > TARGET_FACES:
        V, F = fast_simplification.simplify(V.astype(np.float32), F.astype(np.int64),
                                            target_reduction=1 - TARGET_FACES / len(F), agg=5)
    m = trimesh.Trimesh(V.astype(np.float64), F, process=True)
    m.remove_unreferenced_vertices()
    # keep the main shell only (decimation can leave slivers)
    comp = trimesh.graph.connected_components(m.face_adjacency, nodes=np.arange(len(m.faces)), min_len=1)
    keep = max(comp, key=len)
    if len(keep) < len(m.faces):
        m.update_faces(np.isin(np.arange(len(m.faces)), keep))
        m.remove_unreferenced_vertices()
    V, F = m.vertices.astype(np.float64), m.faces.astype(np.int64)
    E = edges_of(F)
    M = smooth_operator(len(V), E)
    N = vertex_normals(V, F)
    # band-pass depth: how far the lightly smoothed surface sits below a heavily smoothed one (positive = groove).
    # Light smoothing removes the sculpted fibre striations; heavy smoothing is about one muscle belly wide.
    fine = laplacian_smooth(V, M, 4)
    coarse = laplacian_smooth(V, M, 150)
    mid = laplacian_smooth(V, M, 40)
    depth = ((coarse - fine) * N).sum(1)
    depth_mid = ((mid - fine) * N).sum(1)
    m.export(os.path.join(OUT, "work.ply"))
    np.savez_compressed(os.path.join(SCRATCH, "work.npz"), v=V.astype(np.float32), f=F.astype(np.int32),
                        depth=depth.astype(np.float32), depth_mid=depth_mid.astype(np.float32))
    print(f"[prep] {len(d['f'])} -> {len(F)} faces, {len(V)} verts, watertight={m.is_watertight}, "
          f"depth p50/p90/p99 = {np.percentile(depth, [50, 90, 99]).round(5)}  ({time.time() - t0:.0f}s)")


def load_work():
    d = np.load(os.path.join(SCRATCH, "work.npz"))
    return d["v"].astype(np.float64), d["f"].astype(np.int64), d


def step_views(*names):
    V, F, _ = load_work()
    np.savez_compressed(os.path.join(SCRATCH, "canon.npz"), v=to_canon(V).astype(np.float32), f=F.astype(np.int32))
    vd = os.path.join(SCRATCH, "views")
    os.makedirs(vd, exist_ok=True)
    blender("v2_views.py", os.path.join(SCRATCH, "canon.npz"), vd, *names)
    grid(vd)


def grid(vd):
    from PIL import Image, ImageDraw
    for f in sorted(os.listdir(vd)):
        if not f.startswith("view_") or not f.endswith(".png"):
            continue
        im = Image.open(os.path.join(vd, f)).convert("RGBA")
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        dr = ImageDraw.Draw(ov)
        W, H = im.size
        for x in range(0, W, 50):
            dr.line([(x, 0), (x, H)], fill=(80, 255, 80, 70 if x % 100 == 0 else 30), width=1)
            dr.line([(x, 0), (x, 14)], fill=(255, 255, 0, 255), width=1)
            if x % 100 == 0:
                dr.text((x + 2, 2), str(x), fill=(255, 255, 0, 255))
                dr.text((x + 2, H - 14), str(x), fill=(255, 255, 0, 255))
        for y in range(0, H, 50):
            dr.line([(0, y), (W, y)], fill=(80, 255, 80, 70 if y % 100 == 0 else 30), width=1)
            dr.line([(0, y), (14, y)], fill=(255, 255, 0, 255), width=1)
            if y % 100 == 0:
                dr.text((2, y + 2), str(y), fill=(255, 255, 0, 255))
                dr.text((W - 34, y + 2), str(y), fill=(255, 255, 0, 255))
        Image.alpha_composite(im, ov).convert("RGB").save(os.path.join(vd, "grid_" + f[5:]))


# ------------------------------------------------------------------------------------------------ P3-SAM
def step_p3sam():
    """P3-SAM wants a GLB in its own (glTF, Y up) frame; we give it the work mesh and map faces back by centroid."""
    import trimesh
    import fast_simplification
    V, F, _ = load_work()
    # the GPUs are shared (about 4 GB free): give P3-SAM an 80k-face copy; borders map back by nearest centroid
    V, F = fast_simplification.simplify(V.astype(np.float32), F, target_reduction=1 - 80_000 / len(F))
    g = trimesh.Trimesh(np.stack([V[:, 0], V[:, 2], -V[:, 1]], 1), F, process=False)
    glb = os.path.join(SCRATCH, "work_gltf.glb")
    g.export(glb)
    gpu = os.environ.get("P3SAM_GPU") or pick_gpu()
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu), PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True")
    r = subprocess.run([P3SAM_PY, os.path.join(HERE, "v2_p3sam.py"), glb, os.path.join(SCRATCH, "p3sam.npz")],
                       env=env, capture_output=True, text=True)
    print("\n".join(l for l in r.stdout.splitlines() if l.startswith("[")))
    if r.returncode != 0:
        print(r.stderr[-3000:])
        raise SystemExit("p3sam failed")


def pick_gpu():
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout.strip().splitlines()
    free = [int(t) - int(u) for u, t in (l.split(",") for l in out)]
    return int(np.argmax(free))


def p3sam_faces(V, F):
    p = os.path.join(SCRATCH, "p3sam.npz")
    if not os.path.exists(p):
        return None
    from scipy.spatial import cKDTree
    d = np.load(p)
    c = V[F].mean(1)
    cg = np.stack([c[:, 0], c[:, 2], -c[:, 1]], 1)
    _, j = cKDTree(d["centers"]).query(cg)
    return d["labels"][j]


# ------------------------------------------------------------------------------------------------ main
if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    if step in ("label", "render", "report", "qa", "all"):
        import v2_label
    if step == "all":
        step_import(); step_prep(); step_views()
        try:
            step_p3sam()
        except SystemExit as e:          # shared GPUs: the cut still runs without the P3-SAM hint
            print(f"[p3sam] skipped ({e}); continuing without segment borders")
            if os.path.exists(os.path.join(SCRATCH, "p3sam.npz")):
                os.remove(os.path.join(SCRATCH, "p3sam.npz"))
        v2_label.step_label(); v2_label.step_render(); v2_label.step_report()
    elif step == "import":
        step_import()
    elif step == "prep":
        step_prep()
    elif step == "views":
        step_views(*sys.argv[2:])
    elif step == "p3sam":
        step_p3sam()
    elif step == "label":
        v2_label.step_label()
    elif step == "render":
        v2_label.step_render(*sys.argv[2:])
    elif step == "qa":
        v2_label.step_qa(*sys.argv[2:])
    elif step == "report":
        v2_label.step_report()
    else:
        raise SystemExit(__doc__)
