"""Weights, colours and LODs: turns the shaped muscles and the bones into skinned, per-muscle runtime meshes.

    python3 pipeline/skin.py        needs numpy, scipy, trimesh, embreex, fast_simplification

Reads fields.npz (left side), the source bones and landmarks.json. Writes build/body/body_<lod>.npz:
    V N F     all pieces concatenated (F indexes into V)      piece     piece index per vertex
    uv        fibre texture coordinates in tiles              rgb belly albedo x occlusion (linear); bulge weight
    idx w     four rig bones per vertex and their weights     tendon
    names / kinds / layers / groups / sides                   one entry per piece
and build/body/lines.json: five points down the middle of every muscle with their weights. The viewer and the renders
measure these lines in the current pose to tell how far each muscle has shortened.

Skinning. A muscle rides the bones it lies on. For every vertex we measure the distance to the real bone geometry of
each rig bone the muscle may follow (the `bones` column of data/src/muscle-ids.tsv) and weight by inverse distance.
A muscle that sits mostly on one bone (its home) is carried by it rigidly and gives weight to another bone only next
to its attachment there, so bellies keep their form and only the stretch by the joint deforms. Twist is spread over
chains of roll bones, so neither the upper arm nor the forearm pinches when it rotates.
"""
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import scipy.sparse as sp
import trimesh
import fast_simplification
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import muscles as M

FALLOFF, SOFT, SMOOTH = 4.0, 0.006, 5
HOME_SHARE, ATTACH, RAMP = 0.55, 0.008, 0.035
SHEETS = {"iliotibial_tract", "tensor_fasciae_latae", "calcaneal_tendon", "linea_alba", "epicranial_aponeurosis"}
WIDE = {"gluteus_maximus": 0.052}            # a longer ramp for a thick muscle that folds around a joint
# triangles: superficial muscles, deep muscles, skeleton
LODS = {"high": (420_000, 230_000, 130_000), "mobile": (150_000, 80_000, 45_000)}
MIN_TRIS = 220
TILE = (0.040, 0.120)                       # metres covered by one fibre texture tile, across x along
smooth = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((np.asarray(x, float) - a) / (b - a), 0, 1))
lin = lambda c: np.array([(x / 12.92) if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c])
BELLY, TENDON, BONE, CARTILAGE = lin((.66, .20, .17)), lin((.88, .82, .73)), lin((.88, .83, .72)), lin((.80, .84, .84))

ARM_ROLLS, FORE_ROLLS = 4, 6
CHAINS = {
    "Arm": [("ArmRoll", .14)] + [(f"ArmRoll{k}", .14 + .72 * k / ARM_ROLLS) for k in range(1, ARM_ROLLS)] + [("Arm", .86)],
    "ForeArm": [("ForeArm", .08)] + [(f"ForeArmRoll{k}", .08 + .82 * k / FORE_ROLLS) for k in range(1, FORE_ROLLS)] + [("ForeArmRoll", .90)]}
SIDED = ["Shoulder", "Arm", "ArmRoll"] + [f"ArmRoll{k}" for k in range(1, ARM_ROLLS)] + ["ForeArm"] + [f"ForeArmRoll{k}" for k in range(1, FORE_ROLLS)] + \
        ["ForeArmRoll", "Hand", "Fingers1", "Fingers2", "Fingers3", "Thumb1", "Thumb2", "Thumb3", "UpLeg", "Leg", "Foot", "ToeBase"]
RIG = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head"] + [s + b for s in ("Left", "Right") for b in SIDED]
IX = {b: i for i, b in enumerate(RIG)}
MIRROR = np.array([IX[b.replace("Left", "Right") if b.startswith("Left") else b.replace("Right", "Left")] for b in RIG])
CODES = {"H": ["Hips"], "S0": ["Spine"], "S1": ["Spine1"], "S2": ["Spine2"], "N": ["Neck"], "HD": ["Head"], "SH": ["{S}Shoulder"], "A": ["{S}Arm"],
         "F": ["{S}ForeArm"], "R": ["{S}ForeArm"], "HA": ["{S}" + b for b in ("Hand", "Fingers1", "Fingers2", "Fingers3", "Thumb1", "Thumb2", "Thumb3")],
         "UL": ["{S}UpLeg"], "L": ["{S}Leg"], "FT": ["{S}Foot"], "T": ["{S}ToeBase"]}


def expand(codes, paired):
    out = []
    for c in codes.split():
        for b in CODES[c]:
            for s in (["Left"] if paired else ["Left", "Right"]) if "{S}" in b else [""]:
                n = b.replace("{S}", s)
                if n not in out:
                    out.append(n)
    return out


def chain_split(t, nodes):
    """Piecewise-linear weights along a limb for (bone, position) nodes; rows sum to 1."""
    pos = np.array([p for _, p in nodes]); out = np.zeros((len(t), len(nodes))); tc = np.clip(t, pos[0], pos[-1])
    for k in range(len(nodes) - 1):
        seg = (tc >= pos[k]) & (tc <= pos[k + 1]); u = (tc[seg] - pos[k]) / (pos[k + 1] - pos[k])
        out[seg, k], out[seg, k + 1] = 1 - u, u
    return out


def adjacency(f, n):
    e = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    A = sp.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n)).tocsr()
    A = ((A + A.T) > 0).astype(float)
    return sp.diags(1 / np.maximum(np.asarray(A.sum(1)).ravel(), 1)) @ A


def along(co, L, side, kind):
    a, b = (L["shoulder"], L["elbow"]) if kind == "Arm" else (L["elbow"], L["wrist"])
    if side == "Right":
        a, b = a * [-1, 1, 1], b * [-1, 1, 1]
    return ((co - a) @ (b - a)) / ((b - a) @ (b - a))


def spread(W, co, L):
    """Hand each limb bone's weight out over its chain of twist bones."""
    for side in ("Left", "Right"):
        for kind, chain in CHAINS.items():
            tot = W[:, IX[side + kind]].copy()
            if not tot.any():
                continue
            s = chain_split(along(co, L, side, kind), chain)
            for k, (b, _) in enumerate(chain):
                W[:, IX[side + b]] = tot * s[:, k]
    return W


def top4(W):
    o = np.argsort(-W, axis=1)[:, :4]; w = np.take_along_axis(W, o, 1); w[w < .01] = 0
    return o.astype(np.uint8), (w / w.sum(1, keepdims=True)).astype(np.float32)


def weights(v, f, base, allowed, L):
    n = len(v); D = np.stack([CTX["trees"][b].query(v)[0] for b in allowed], 1) + SOFT
    F = (D.min(1, keepdims=True) / D) ** FALLOFF; F /= F.sum(1, keepdims=True)
    share = F.mean(0); home = int(share.argmax()); sheet = base in SHEETS
    if len(allowed) > 1 and share[home] >= HOME_SHARE and not sheet:
        A = 1 - smooth(0, 1, (D - SOFT - ATTACH) / WIDE.get(base, RAMP)); A[:, home] = 0
        t = A.sum(1, keepdims=True); A = np.where(t > 1, A / np.maximum(t, 1e-9), A); A[:, home] = 1 - A.sum(1); F = A
    W = np.zeros((n, len(RIG)))
    for j, b in enumerate(allowed):
        W[:, IX[b]] = F[:, j]
    W = spread(W, v, L); P = adjacency(f, n)
    # a set number of millimetres, whatever the mesh density: iterations ~ (reach / edge length)^2
    edge = np.median(np.linalg.norm(v[f[:, 0]] - v[f[:, 1]], axis=1)); it = int(np.clip(((.030 if sheet or base in WIDE else .009) / edge) ** 2, 4, 220))
    for _ in range(it):
        W = .5 * W + .5 * (P @ W)
    return W


CTX = {}


def init():
    A = np.load(C.SOURCE); rng = np.random.default_rng(0); pts = {}
    for k in A.files:
        if k.startswith("b/") and k.endswith("#v"):
            rb = k[:-2].split("/")[2]; m = trimesh.Trimesh(A[k].astype(float), A[k[:-2] + "#f"].astype(np.int64), process=False)
            p = trimesh.sample.sample_surface(m, max(200, int(m.area / 1.6e-6)), seed=int(rng.integers(1 << 30)))[0]
            pts.setdefault(rb, []).append(np.vstack([p, m.vertices]))
    CTX["trees"] = {b: cKDTree(np.vstack(p)) for b, p in pts.items()}


def transfer(v, n, V, N, *attrs):
    """Attributes of a dense surface at nearby points: local linear fit over 8 neighbours that face the same way."""
    d, i = cKDTree(np.c_[V, N * .004]).query(np.c_[v, n * .004], k=min(8, len(V)))
    w = 1 / (d ** 2 + (.0007) ** 2); w /= w.sum(1, keepdims=True); X = V[i] - v[:, None]
    A = np.concatenate([np.ones(X.shape[:2] + (1,)), X], 2); Aw = A * w[..., None]
    H = np.einsum("nki,nkj->nij", Aw, A) + np.diag([0, 1e-7, 1e-7, 1e-7]); S = np.linalg.solve(H, np.eye(4)[None].repeat(len(v), 0))[:, 0]
    c = np.einsum("ni,nki->nk", S, Aw); out = []
    for a in attrs:
        q = a[i]; val = np.einsum("nk,nkc->nc", c, q)
        out.append(np.clip(val, q.min(1), q.max(1)))
    return out


def normals(v, f):
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]); n = np.zeros_like(v)
    for k in range(3):
        for c in range(3):
            n[:, c] += np.bincount(f[:, k], fn[:, c], len(v))
    l = np.linalg.norm(n, axis=1, keepdims=True)
    return np.where(l > 1e-14, n / np.maximum(l, 1e-14), [[0., 0., 1.]])


def simplify(v, f, want):
    if want >= len(f):
        return v, f
    a, b = fast_simplification.simplify(v.astype(np.float32), f.astype(np.int32), target_reduction=1 - want / len(f), agg=4)
    a, b = a.astype(float), b.astype(np.int64)
    b = b[(b[:, 0] != b[:, 1]) & (b[:, 1] != b[:, 2]) & (b[:, 2] != b[:, 0])]; u, g = np.unique(b, return_inverse=True)
    return a[u], g.reshape(-1, 3)


def muscle_job(job):
    name, v, f, a, info, r, wants = job
    L = {k: np.array(x) for k, x in json.load(open(C.p("landmarks.json"))).items()}
    v = v.astype(float); f = f.astype(np.int64); n = normals(v, f); W = weights(v, f, r["id"], expand(r["bones"], r["paired"]), L)
    length = float(info[0]); u = a[:, 0]; line = []
    for c in np.linspace(.04, .96, 5):                       # centre line
        g = np.exp(-((u - c) / .05) ** 2); g /= g.sum(); o, w = top4((g[:, None] * W).sum(0)[None])
        line.append(dict(p=(g[:, None] * v).sum(0).round(4).tolist(), b=o[0].tolist(), w=w[0].round(3).tolist()))
    lods = []
    for want in wants:
        q, g = simplify(v, f, want); qn = normals(q, g)
        at, w = transfer(q, qn, v, n, a.astype(float), W); idx, w = top4(np.maximum(w, 0))
        # a flat border or a crease in the fibre field shows as stretched texture: calm V there
        uv = np.stack([at[:, 1] / TILE[0], at[:, 0] * length / TILE[1]], 1)
        lods.append(dict(v=q, n=qn, f=g, uv=uv, tendon=at[:, 2], belly=at[:, 3], idx=idx, w=w))
    return name, lods, line, length, float(info[1])


def budget(tris, total):
    ratio = total / sum(tris)
    for _ in range(6):
        fixed = sum(min(t, MIN_TRIS) for t in tris if t * ratio < MIN_TRIS); free = sum(t for t in tris if t * ratio >= MIN_TRIS)
        ratio = (total - fixed) / max(free, 1)
    return [int(min(t, max(t * ratio, MIN_TRIS))) for t in tris]


def occlusion(V, N, scene_v, scene_f, reach, rays=40, seed=1):
    mesh = trimesh.Trimesh(scene_v, scene_f, process=False); rng = np.random.default_rng(seed); occ = np.zeros(len(V))
    for i in range(rays):                                    # cosine-weighted directions, stratified in elevation
        r = np.sqrt((i + rng.random(len(V))) / rays); ph = 2 * np.pi * rng.random(len(V))
        t = np.where(np.abs(N[:, :1]) < .9, [[1., 0, 0]], [[0, 1., 0]]); t = np.cross(N, t); t /= np.linalg.norm(t, axis=1, keepdims=True); b = np.cross(N, t)
        d = t * (r * np.cos(ph))[:, None] + b * (r * np.sin(ph))[:, None] + N * np.sqrt(1 - r ** 2)[:, None]
        o = V + N * .0006; loc, ri, _ = mesh.ray.intersects_location(o, d, multiple_hits=False)
        h = np.linalg.norm(loc - o[ri], axis=1); occ[ri] += 1 - smooth(.35 * reach, reach, h)
    return 1 - occ / rays


def jitter(base):
    import hashlib
    h = int(hashlib.md5(base.encode()).hexdigest()[:8], 16); p, q = (h & 0xffff) / 65535 - .5, ((h >> 16) & 0xffff) / 65535 - .5
    return np.array([1 + .16 * p, (1 + .16 * p) * (1 - .10 * q), (1 + .16 * p) * (1 - .14 * q)])


def skeleton(want, L):
    A = np.load(C.SOURCE); keys = [k[:-2] for k in A.files if k.startswith("b/") and k.endswith("#v")]
    raw = [(k, A[k + "#v"].astype(float), A[k + "#f"].astype(np.int64)) for k in keys]
    size = [len(f) for _, _, f in raw]; area = [trimesh.Trimesh(v, f, process=False).area for _, v, f in raw]
    share = np.sqrt(np.array(area)) * np.sqrt(np.array(size)); wants = np.maximum(60, share / share.sum() * want)
    pieces = []
    for (k, v, f), w in zip(raw, wants):
        _, node, rb = k.split("/"); q, g = simplify(v, f, int(w)); W = np.zeros((len(q), len(RIG))); W[:, IX[rb]] = 1
        if rb.endswith("ForeArm"):
            side = rb[:-7]; t = along(q, L, side, "ForeArm") * (.3 if "Ulna" in node else 1)      # the ulna is the axis of pronation
            W[:] = 0
            for j, (b, _) in enumerate(CHAINS["ForeArm"]):
                W[:, IX[side + b]] = chain_split(t, CHAINS["ForeArm"])[:, j]
        soft = any(s in node.lower() for s in ("cartilage", "disc", "symphysis", "ears"))
        col = lin((.93, .92, .90)) if node.startswith("Sclera") else lin((.10, .07, .06)) if node.startswith("Cornea") else lin((.72, .50, .43)) if "ears" in node else CARTILAGE if soft else BONE
        idx, ww = top4(W); pieces.append(dict(v=q, n=normals(q, g), f=g, idx=idx, w=ww, rgb=np.repeat(col[None], len(q), 0)))
    return pieces


def join(ps, keys):
    out, n, F = {k: np.concatenate([p[k] for p in ps]) for k in keys}, 0, []
    for p in ps:
        F.append(p["f"] + n); n += len(p["v"])
    out["f"] = np.vstack(F); return out


def flip(p):
    q = dict(p, v=p["v"] * [-1, 1, 1], n=p["n"] * [-1, 1, 1], f=p["f"][:, ::-1], idx=MIRROR[p["idx"]].astype(np.uint8))
    return q


def main():
    t0 = time.time(); T = M.table(); F = np.load(C.p("fields.npz")); L = {k: np.array(x) for k, x in json.load(open(C.p("landmarks.json"))).items()}
    names = [k[2:-2] for k in F.files if k.endswith("#v")]; base = {n: n[:-5] if n.endswith("_left") else n for n in names}
    wants = {n: [] for n in names}
    for lod, (sup, deep, _) in LODS.items():
        for layer, total in (("superficial", sup), ("deep", deep)):
            g = [n for n in names if T[base[n]]["layer"] == layer]; mult = [2 if T[base[n]]["paired"] else 1 for n in g]
            tr = [len(F[f"m/{n}#f"]) for n in g]; each = budget(tr, total / (sum(m * t for m, t in zip(mult, tr)) / sum(tr)))
            for n, e in zip(g, each):
                wants[n].append(e)
    jobs = sorted(((n, F[f"m/{n}#v"], F[f"m/{n}#f"], F[f"m/{n}#a"], F[f"m/{n}#i"], T[base[n]], wants[n]) for n in names), key=lambda j: -len(j[1]))
    with ProcessPoolExecutor(6, initializer=init) as ex:
        res = list(ex.map(muscle_job, jobs))
    order = {r["id"]: i for i, r in enumerate(M.rows())}; res.sort(key=lambda r: order[base[r[0]]])
    print(f"[skin] {len(res)} muscles weighted in {time.time() - t0:.0f}s")
    lines = {}
    for name, _, line, length, th in res:
        lines[name] = dict(line=line, thickness=round(th, 4))
        if name.endswith("_left"):
            lines[base[name] + "_right"] = dict(thickness=round(th, 4), line=[dict(p=[-q["p"][0]] + q["p"][1:], b=MIRROR[q["b"]].tolist(), w=q["w"]) for q in line])
    json.dump(dict(bones=RIG, muscles=lines), open(C.p("lines.json"), "w"))

    for li, (lod, (_, _, sk)) in enumerate(LODS.items()):
        P = []
        for name, lods, *_ in res:
            r = T[base[name]]; p = dict(lods[li], name=name, kind=r["kind"], layer=r["layer"], group=r["group"], side="left" if r["paired"] else "center")
            P.append(p)
            if r["paired"]:
                P.append(dict(flip(p), name=base[name] + "_right", side="right"))
        S = skeleton(sk, L); bone = join(S, ("v", "n", "idx", "w", "rgb"))
        sv = lambda ps: (np.vstack([p["v"] for p in ps]), np.vstack([p["f"] + o for p, o in zip(ps, np.r_[0, np.cumsum([len(p["v"]) for p in ps])[:-1]])]))
        # light reaches a layer as if the layers above it were taken away
        deep = [p for p in P if p["layer"] == "deep"]
        scenes = {"superficial": sv(P + [bone]), "deep": sv(deep + [bone])}
        half = [p for p in P if p["side"] != "right"]
        for layer in ("superficial", "deep"):
            ps = [p for p in half if p["layer"] == layer]; v, n = np.vstack([p["v"] for p in ps]), np.vstack([p["n"] for p in ps])
            ao = occlusion(v, n, *scenes[layer], .09); i = 0
            for p in ps:
                p["ao"] = ao[i:i + len(p["v"])]; i += len(p["v"])
        bao = occlusion(bone["v"], bone["n"], bone["v"], bone["f"], .07)
        by = {p["name"]: p for p in half}
        for p in P:
            b = p["name"].rsplit("_", 1)[0] if p["side"] != "center" else p["name"]
            ao = by[b + "_left" if p["side"] != "center" else b]["ao"]; t = p["tendon"][:, None]
            p["rgb"] = (BELLY * jitter(b) * (1 - t) + TENDON * t) * (.30 + .70 * np.clip(ao, 0, 1) ** .9)[:, None]
        n = len(bone["v"])
        P.append(dict(bone, rgb=bone["rgb"] * (.32 + .68 * bao)[:, None], uv=np.zeros((n, 2)), belly=np.zeros(n), tendon=np.ones(n), name="skeleton", kind="skeleton",
                      layer="skeleton", group="skeleton", side="center"))
        J = join(P, ("v", "n", "uv", "rgb", "belly", "tendon", "idx", "w")); cnt = [len(p["v"]) for p in P]
        np.savez(C.p(f"body_{lod}.npz"), V=J["v"].astype(np.float32), N=J["n"].astype(np.float32), F=J["f"].astype(np.uint32), uv=J["uv"].astype(np.float32), rgb=J["rgb"].astype(np.float32),
                 belly=J["belly"].astype(np.float32), tendon=J["tendon"].astype(np.float32), idx=J["idx"], w=J["w"], piece=np.repeat(np.arange(len(P)), cnt).astype(np.int32), bones=np.array(RIG),
                 names=np.array([p["name"] for p in P]), kinds=np.array([p["kind"] for p in P]), layers=np.array([p["layer"] for p in P]), groups=np.array([p["group"] for p in P]), sides=np.array([p["side"] for p in P]))
        tri = lambda l: sum(len(p["f"]) for p in P if p["layer"] == l)
        print(f"[skin] {lod}: {len(P)} meshes, {sum(cnt)} vertices, {tri('superficial')} + {tri('deep')} + {tri('skeleton')} triangles ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
