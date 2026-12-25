"""Clean solids: voxel remesh, smoothing and (left side only) one watertight mesh per muscle.

    pipeline/refine.sh        (runs `blender -b -P pipeline/refine.py -- i/n` in parallel and joins the parts)

The source is made of coarse, sometimes self-intersecting pieces. Every muscle is rebuilt as a single closed surface
with OpenVDB at a voxel size that suits its thinnest part, smoothed without shrinking (Taubin), and reduced to a
working density. Reads anatomy.npz + build/body/modelled.npz, writes build/body/refined.npz.
"""
import os
import sys
import time

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = np.load(os.path.join(ROOT, "source", "bodyparts3d", "anatomy.npz"))
mod = np.load(os.path.join(ROOT, "build", "body", "modelled.npz"))
own = {k[:-2]: src for k in src.files if k.startswith("m/") and k.endswith("#v") and "_right" not in k}
own.update({k[:-2]: mod for k in mod.files if k.endswith("#v")})
VOX = {"default": .0009}
FINE = ("hand", "foot", "pollicis", "digit", "indicis", "carpi", "hallucis", "interossei", "lumbricals", "palmaris", "plantaris", "orbicularis",
        "zygomat", "risorius", "depressor", "mentalis", "nasalis", "procerus", "levator_lab", "buccinator", "frontalis", "occipitalis",
        "epicranial", "fibularis", "plantae", "digastric", "omohyoid", "thyroid", "sternohyoid", "iliotibial", "linea", "serratus_post", "longus_c",
        "longissimus_c", "splenius", "semispinalis", "tibialis_posterior", "platysma", "external_oblique", "trapezius")
SMOOTH = {"external_oblique": 3, "external_intercostals": 1, "internal_intercostals": 1, "trapezius": 4, "serratus_anterior": 3, "rectus_abdominis": 4,
          "infraspinatus": 22, "gluteus": 22, "deltoid": 16, "biceps_brachii": 16, "triceps": 16, "teres": 18, "supraspinatus": 18, "subscapularis": 14,
          "adductor": 14, "gastrocnemius": 14, "rectus_femoris": 12, "vastus": 10, "pectoralis_major": 10, "coracobrachialis": 16, "brachialis": 14,
          "tensor_fasciae": 14, "obturator": 14, "popliteus": 14, "iliacus": 14, "gemellus": 14, "quadratus_femoris": 14, "piriformis": 14}


def mesh_of(name, v, f):
    m = bpy.data.meshes.new(name)
    m.vertices.add(len(v)); m.vertices.foreach_set("co", v.astype(np.float32).ravel())
    m.loops.add(f.size); m.loops.foreach_set("vertex_index", f.astype(np.int32).ravel())
    m.polygons.add(len(f)); m.polygons.foreach_set("loop_start", np.arange(0, f.size, 3, dtype=np.int32))
    m.update(calc_edges=True)
    return m


def arrays(ob):
    dg = bpy.context.evaluated_depsgraph_get(); m = ob.evaluated_get(dg).to_mesh()
    m.calc_loop_triangles()
    v = np.empty(len(m.vertices) * 3, np.float32); m.vertices.foreach_get("co", v)
    f = np.empty(len(m.loop_triangles) * 3, np.int32); m.loop_triangles.foreach_get("vertices", f)
    return v.reshape(-1, 3), f.reshape(-1, 3)


def taubin(v, f, n, lam=.53, mu=-.55):
    e = np.unique(np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0)
    N = len(v); deg = np.maximum(np.bincount(e.ravel(), minlength=N), 1)[:, None]
    v = v.astype(np.float64)
    for i in range(2 * n):
        s = np.stack([np.bincount(e[:, 0], v[e[:, 1], c], N) + np.bincount(e[:, 1], v[e[:, 0], c], N) for c in range(3)], 1)
        v += (lam if i % 2 == 0 else mu) * (s / deg - v)
    return v


def islands(v, f):
    """Keep pieces above 1.5% of the largest piece's area."""
    lab = np.arange(len(v))
    while True:
        m = lab[f].min(1); new = lab.copy()
        for c in range(3):
            np.minimum.at(new, f[:, c], m)
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    a = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
    tot = np.bincount(lab[f[:, 0]], a, len(v)); keep = tot[lab[f[:, 0]]] > .015 * tot.max()
    f = f[keep]; u, g = np.unique(f, return_inverse=True)
    return v[u], g.reshape(-1, 3).astype(np.int32)


args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
only = args[0] if args and "/" not in args[0] else ""
shard, shards = (int(x) for x in args[0].split("/")) if args and "/" in args[0] else (0, 1)
bpy.ops.wm.read_factory_settings(use_empty=True)
out, t0 = {}, time.time()
for i, k in enumerate(sorted(own, key=lambda q: -len(own[q][q + "#f"]))):
    if i % shards != shard:
        continue
    name = k[2:]
    if only and only not in name:
        continue
    v, f = own[k][k + "#v"], own[k][k + "#f"].astype(np.int32)
    base = name.replace("_left", "")
    vox = .0006 if any(w in base for w in FINE) else VOX["default"]
    ob = bpy.data.objects.new(name, mesh_of(name, v, f)); bpy.context.scene.collection.objects.link(ob)
    if base in ("external_intercostals", "internal_intercostals"):      # already dense, open sheets: only thin them out
        d = ob.modifiers.new("d", "DECIMATE"); d.ratio = 16000 / len(f)
        v2, f2 = arrays(ob)
    else:
        if base == "external_oblique":      # trimmed to an open sheet: give it its thickness back
            s = ob.modifiers.new("s", "SOLIDIFY"); s.thickness = .0022; s.offset = -1
        r = ob.modifiers.new("r", "REMESH"); r.mode = "VOXEL"; r.voxel_size = vox; r.adaptivity = 0
        # closing: grow, remesh, shrink back. Fills the pits and slits left where the source cuts through itself
        c = .0016 if vox > .0008 else .0007
        for sign in (1, -1):
            d = ob.modifiers.new("c", "DISPLACE"); d.strength = sign * c; d.mid_level = 0; d.direction = "NORMAL"
            r = ob.modifiers.new("r", "REMESH"); r.mode = "VOXEL"; r.voxel_size = vox; r.adaptivity = 0
        v2, f2 = arrays(ob)
        v2 = taubin(v2, f2, next((n for w, n in SMOOTH.items() if w in base), 7))
        v2, f2 = islands(v2, f2)
        area = np.linalg.norm(np.cross(v2[f2[:, 1]] - v2[f2[:, 0]], v2[f2[:, 2]] - v2[f2[:, 0]]), axis=1).sum() / 2
        want = int(np.clip(area / (.0021 ** 2 * .433 if vox > .0008 else .0014 ** 2 * .433), 1500, 60000))     # ~2.1 / 1.4 mm edges
        if len(f2) > want:
            o2 = bpy.data.objects.new("d", mesh_of("d", v2, f2)); bpy.context.scene.collection.objects.link(o2)
            d = o2.modifiers.new("d", "DECIMATE"); d.ratio = want / len(f2)
            v2, f2 = arrays(o2); bpy.data.objects.remove(o2)
    out[k + "#v"], out[k + "#f"] = v2.astype(np.float32), f2
    bpy.data.objects.remove(ob)
np.savez(os.path.join(ROOT, "build", "body", "refined_part.npz" if only else f"refined.{shard}.npz"), **out)
tris = {k[2:-2]: len(out[k]) for k in out if k.endswith("#f")}
print(f"[refine] {len(tris)} muscles, {sum(tris.values())} tris, {time.time() - t0:.0f}s; largest {sorted(((n, k) for k, n in tris.items()), reverse=True)[:8]}")
