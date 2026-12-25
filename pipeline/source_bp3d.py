"""Pack the BodyParts3D parts we use into source/bodyparts3d/anatomy.npz (needs numpy; run once).

    python3 pipeline/source_bp3d.py <dir holding the unzipped *_obj_99 folders and *_element_parts.txt>

BodyParts3D, (c) The Database Center for Life Science licensed under CC Attribution 4.0 International.
https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html
Units become metres; axes stay Z up, face to -Y, the body's left at +X; soles at z = 0.
"""
import collections
import glob
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bp3d_map as M

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_obj(path):
    v, f = [], []
    for line in open(path):
        if line.startswith("v "):
            v.append(line.split()[1:4])
        elif line.startswith("f "):
            f.append([t.split("/")[0] for t in line.split()[1:4]])
    return np.array(v, np.float64) / 1000, np.array(f, np.int64) - 1


def weld(v, f):
    _, first, inv = np.unique(np.round(v * 1e6).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    f = inv.ravel()[f]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])]
    used, g = np.unique(f, return_inverse=True)
    return v[first][used], g.reshape(-1, 3)


def main(src):
    files = {os.path.basename(p)[:-4]: p for p in glob.glob(os.path.join(src, "*_obj_99", "*.obj"))}
    parts = collections.defaultdict(set)
    for fn in ("isa_element_parts.txt", "partof_element_parts.txt"):
        for line in list(open(os.path.join(src, fn)))[1:]:
            _, n, e = line.rstrip("\n").split("\t")
            parts[n.lower()].add(e)

    def load(names, side=None):
        vs, fs, n = [], [], 0
        for e in sorted({e for name in names for e in parts[name]}):
            v, f = weld(*read_obj(files[e]))
            if side and (v[:, 0].mean() > 0) != (side == "left"):       # also a few files listed under the wrong side
                continue
            vs.append(v); fs.append(f + n); n += len(v)
        if not vs:
            return None
        return np.vstack(vs), np.vstack(fs)

    out, tris = {}, 0
    for mid, names in M.SRC.items():
        paired = mid != "diaphragm"
        for s in ("left", "right") if paired else (None,):
            got = load([n.format(s=s) for n in names], s)
            if got is None:     # only the other side is in the archive
                v, f = out[f"m/{mid}_left"]
                got = (v * [-1, 1, 1], f[:, ::-1])
                print("mirrored", mid)
            out["m/" + (f"{mid}_{s}" if s else mid)] = got
    for node, name, rb in M.bones():
        if name not in parts:
            print("skip bone", name); continue
        out[f"b/{node}/{rb}"] = load([name])
    out["x/skin"] = load(["skin"])
    floor = min(v[:, 2].min() for k, (v, f) in out.items() if k.startswith("b/") and k.endswith(("Foot", "ToeBase")))
    save = {}
    for k, (v, f) in out.items():
        v[:, 2] -= floor
        save[k + "#v"], save[k + "#f"] = v.astype(np.float32), f.astype(np.int32 if len(v) > 65535 else np.uint16)
        tris += len(f)
    dst = os.path.join(ROOT, "source", "bodyparts3d", "anatomy.npz")
    np.savez_compressed(dst, **save)
    print(f"{len(out)} parts, {tris} triangles, {os.path.getsize(dst) / 1e6:.1f} MB")
    for k in ("m/biceps_brachii_long_head_left", "m/deltoid_lateral_right", "x/skin", "b/Femur.l/LeftUpLeg"):
        v = out[k][0]; print(k, v.min(0).round(3), v.max(0).round(3), len(out[k][1]))


main(sys.argv[1])
