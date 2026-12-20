"""Stage 7: muscle labels onto the LOD surfaces.

    python3 pipeline/labels.py

Input: the muscle split in source/own/labels/ (written by pipeline/split; override with BODY_LABELS=<dir>):
    work.ply          the labelled surface (any of: rig space, Blender-import or glTF frame)
    face_labels.npy   int32 label index per face of work.ply (-1 = none)
    labels.json       {"labels": [{"index", "id", "side"}]}  side: l | r | mid
The frame of work.ply is detected by matching its bounding box against the body in each known frame
(transform.json from prep), then every LOD face takes the label of the nearest labelled face centroid,
followed by two passes of neighbour majority voting to clean ragged borders.

Writes build/body/labels_<lod>.npz: node (str per label), kind, group, face_node (int per LOD face), tendon
(float per LOD vertex: 0 at the border of a connective label, rising to 1 within FEATHER of it, so export.py
can fade tendon colour into the muscle around it), and labels_report.json (source, frame, coverage, labels
that map to no known muscle id). Non-muscle labels (hand_l, hand_r, unlabeled_groin, other, unlabelled faces)
become one "surface" node.
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from scipy.spatial import cKDTree
import scipy.sparse as sp

import common as C
import muscles

SURFACE = "body_surface"
FEATHER = 0.02       # metres over which a tendon label fades in from its border


def read_ply(path):
    with open(path, "rb") as f:
        head = []
        while True:
            line = f.readline().decode("ascii", "replace").strip()
            head.append(line)
            if line == "end_header":
                break
        fmt = next(l for l in head if l.startswith("format")).split()[1]
        assert fmt == "binary_little_endian", fmt
        elems, cur = [], None
        for l in head:
            p = l.split()
            if p[0] == "element":
                cur = {"name": p[1], "n": int(p[2]), "props": []}
                elems.append(cur)
            elif p[0] == "property":
                cur["props"].append(p[1:])
        T = {"char": "i1", "uchar": "u1", "short": "i2", "ushort": "u2", "int": "i4", "uint": "u4", "float": "f4", "double": "f8",
             "int8": "i1", "uint8": "u1", "int16": "i2", "uint16": "u2", "int32": "i4", "uint32": "u4", "float32": "f4", "float64": "f8"}
        out = {}
        for e in elems:
            if all(p[0] != "list" for p in e["props"]):
                dt = np.dtype([(p[1], "<" + T[p[0]]) for p in e["props"]])
                out[e["name"]] = np.frombuffer(f.read(dt.itemsize * e["n"]), dtype=dt, count=e["n"])
            else:   # faces: assume a single "list <count> <index>" property, all triangles
                (_, ct, it, _name), = [p for p in e["props"]]
                dt = np.dtype([("n", "<" + T[ct]), ("v", "<" + T[it], 3)])
                arr = np.frombuffer(f.read(dt.itemsize * e["n"]), dtype=dt, count=e["n"])
                assert (arr["n"] == 3).all(), "work.ply must be triangulated"
                out[e["name"]] = arr["v"].astype(np.int64)
    v = out["vertex"]
    return np.stack([v["x"], v["y"], v["z"]], 1).astype(np.float64), out["face"]


def detect_frame(W, body):
    """4x4 transform taking work.ply into rig space: the candidate whose bounding box matches best."""
    with open(C.p("transform.json")) as f:
        tr = json.load(f)
    cands = {"rig": np.eye(4), "blender_import": np.array(tr["from_blender_import"]), "gltf": np.array(tr["from_gltf"])}
    lo, hi = body.min(0), body.max(0)
    best = None
    for name, A in cands.items():
        P = W @ A[:3, :3].T + A[:3, 3]
        err = float(np.abs(P.min(0) - lo).max() + np.abs(P.max(0) - hi).max())
        if best is None or err < best[1]:
            best = (name, err, A)
    return best


def face_adjacency(F):
    n = len(F)
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    e.sort(1)
    fid = np.tile(np.arange(n), 3)
    key = e[:, 0] * (F.max() + 1) + e[:, 1]
    order = np.argsort(key)
    k, f = key[order], fid[order]
    same = k[1:] == k[:-1]
    a, b = f[:-1][same], f[1:][same]
    A = sp.coo_matrix((np.ones(len(a)), (a, b)), shape=(n, n))
    return (A + A.T).tocsr()


def feather(V, F, fn, connective):
    """Per vertex: 0 where a connective label meets anything else, smoothly up to 1 at FEATHER inside it."""
    fc = connective[fn]
    on_c = np.zeros(len(V), bool)
    on_c[F[fc].ravel()] = True
    on_other = np.zeros(len(V), bool)
    on_other[F[~fc].ravel()] = True
    border = on_c & on_other
    t = np.zeros(len(V), np.float32)
    if not on_c.any():
        return t
    if not border.any():
        t[on_c] = 1
        return t
    d, _ = cKDTree(V[border]).query(V[on_c], workers=-1)
    u = np.clip(d / FEATHER, 0, 1)
    t[on_c] = u * u * (3 - 2 * u)
    return t


def main():
    body = np.load(C.p("body.npz"))
    src = C.LABELS_DIR
    W, WF = read_ply(os.path.join(src, "work.ply"))
    flab = np.load(os.path.join(src, "face_labels.npy")).astype(np.int64)
    assert len(flab) == len(WF), f"face_labels has {len(flab)} entries, work.ply {len(WF)} faces"
    meta = json.load(open(os.path.join(src, "labels.json")))
    frame, err, A = detect_frame(W, body["V"])
    W = W @ A[:3, :3].T + A[:3, 3]
    print(f"[labels] {src}: {len(WF)} faces, {len(meta['labels'])} labels, frame '{frame}' (bbox error {err * 1000:.1f} mm)")
    if err > 0.03:
        print("[labels] WARNING: work.ply does not line up with the body in any known frame")

    table = muscles.table()
    nodes, kinds, groups = [SURFACE], ["surface"], ["surface"]
    lab2node = {}
    unknown = []
    for l in meta["labels"]:
        mid, side = l["id"], l.get("side", "mid")
        if mid in table:
            r = table[mid]
            if r["paired"]:
                node = [f"{mid}_left", f"{mid}_right"] if side not in ("l", "r") else f"{mid}_{'left' if side == 'l' else 'right'}"
            else:
                node = mid
            kind, group = r["kind"], r["group"]
        else:
            if mid not in ("hand_l", "hand_r", "unlabeled_groin", "other"):
                unknown.append(mid)
            node, kind, group = SURFACE, "surface", "surface"
        lab2node[l["index"]] = (node, kind, group)
    for node, kind, group in lab2node.values():
        for nd in (node if isinstance(node, list) else [node]):
            if nd not in nodes:
                nodes.append(nd)
                kinds.append(kind)
                groups.append(group)
    idx = {n: i for i, n in enumerate(nodes)}
    cent = W[WF].mean(1)
    tree = cKDTree(cent)
    report = {"source": os.path.relpath(src, C.ROOT), "frame": frame, "bbox_error_m": round(err, 5), "unknown_ids": sorted(set(unknown)),
              "lods": {}}
    for lod in ("high", "mobile"):
        d = np.load(C.p(f"lod_{lod}.npz"))
        V, F = d["V"], d["F"]
        c = V[F].mean(1)
        dist, nn = tree.query(c, workers=-1)
        src_lab = flab[nn]
        fn = np.zeros(len(F), np.int32)
        for li, (node, kind, group) in lab2node.items():
            m = src_lab == li
            if isinstance(node, list):       # paired muscle labelled on the midline: split by side
                fn[m & (c[:, 0] >= 0)] = idx[node[0]]
                fn[m & (c[:, 0] < 0)] = idx[node[1]]
            else:
                fn[m] = idx[node]
        fn[dist > 0.01] = 0                 # nothing labelled near this face
        # majority vote among edge neighbours, twice: removes single-triangle islands on the borders
        Adj = face_adjacency(F)
        for _ in range(2):
            onehot = sp.csr_matrix((np.ones(len(fn)), (np.arange(len(fn)), fn)), shape=(len(fn), len(nodes)))
            votes = (Adj @ onehot + onehot).tocsr()
            best = np.asarray(votes.argmax(1)).ravel()
            cnt = np.asarray(votes.max(1).todense()).ravel()
            fn = np.where(cnt >= 3, best, fn).astype(np.int32)
        tendon = feather(V, F, fn, np.array([k == "connective" for k in kinds]))
        np.savez(C.p(f"labels_{lod}.npz"), node=np.array(nodes), kind=np.array(kinds), group=np.array(groups), face_node=fn,
                 tendon=tendon)
        present = np.bincount(fn, minlength=len(nodes))
        report["lods"][lod] = {"faces": int(len(F)), "surface_share": round(float(present[0] / len(F)), 3),
                               "nodes": int((present[1:] > 0).sum()), "max_transfer_distance_mm": round(float(dist.max() * 1000), 2)}
        print(f"[labels] {lod}: {(present[1:] > 0).sum()} muscle nodes, surface {100 * present[0] / len(F):.0f}% of faces, "
              f"max transfer distance {dist.max() * 1000:.1f} mm")
    if unknown:
        print("[labels] ids not in data/src/muscle-ids.tsv (kept as plain surface):", sorted(set(unknown)))
    with open(C.p("labels_report.json"), "w") as f:
        json.dump(report, f, indent=1)


if __name__ == "__main__":
    main()
