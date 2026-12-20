"""Label step of split_v2.py: seeds -> groove-weighted growth (region prior) -> graph cut -> crumb clean-up."""
import json
import os
import time

import numpy as np
import scipy.sparse as sp
import scipy.sparse.csgraph as csg
from scipy.spatial import cKDTree

from v2_common import OUT, BUILD, RENDERS, SCRATCH, to_canon, smooth_operator, laplacian_smooth, edges_of, label_colour
import split_v2 as S
from seeds_v2 import SEEDS
from v2_viewdefs import HALF_X

MID = {"unlabeled_groin": [("torso_front", 600, 950), ("torso_front", 600, 1010), ("torso_front", 545, 930),
                           ("torso_front", 655, 930), ("torso_front", 515, 905), ("torso_front", 685, 905),
                           ("torso_front", 600, 900), ("torso_front", 600, 1030)]}
# Hand: everything past a plane across the wrist, just proximal to the wrist band (canonical frame, left side).
WRIST_P = np.array([0.236, 0.0, 0.052])
WRIST_N = np.array([0.56, 0.0, -0.83]) / np.linalg.norm([0.56, 0.0, -0.83])
FOOT_Z = -0.418          # below the ankle band: foot -> other
P = dict(
    groove_A=40.0,        # growth: step cost multiplier at full groove strength
    band=0.004,           # graph cut: prior tolerance (m) around each grown region
    cap=8.0,              # max unary per unit area
    lam=2.0,              # pairwise weight
    eps=0.04,             # pairwise floor (cut across perfectly smooth surface)
    crumb_area=4e-4,      # m^2: smaller islands of a label are merged into a neighbour (0.98 m figure: ~2 cm x 2 cm)
)


# ------------------------------------------------------------------------------------------------ geometry
class Mesh:
    def __init__(self):
        V, F, d = S.load_work()
        self.V, self.F = V, F
        self.C = to_canon(V)                                  # canonical vertices
        self.cen = self.C[F].mean(1)
        e1, e2 = self.C[F[:, 1]] - self.C[F[:, 0]], self.C[F[:, 2]] - self.C[F[:, 0]]
        cr = np.cross(e1, e2)
        self.area = 0.5 * np.linalg.norm(cr, axis=1)
        self.fn = cr / np.maximum(2 * self.area[:, None], 1e-15)
        # face adjacency via shared edges
        E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        fid = np.tile(np.arange(len(F)), 3)
        E.sort(1)
        key = E[:, 0] * (len(V) + 1) + E[:, 1]
        o = np.argsort(key, kind="stable")
        key, E, fid = key[o], E[o], fid[o]
        same = key[1:] == key[:-1]
        i = np.nonzero(same)[0]
        self.adj = np.stack([fid[i], fid[i + 1]], 1)
        self.adj_edge = E[i]
        self.el = np.linalg.norm(self.C[self.adj_edge[:, 0]] - self.C[self.adj_edge[:, 1]], axis=1)
        self.d = d


def mirror_vertices(m):
    """Index of each vertex's mirror image (x -> -x) on the mesh; the figure is symmetric to about 1 mm."""
    _, j = cKDTree(m.C).query(m.C * [-1, 1, 1])
    return j


def groove_field(m):
    """Per-vertex groove strength (>0 in grooves), shrink-compensated band-pass depth, normalised to ~1 in grooves."""
    E = edges_of(m.F)
    M = smooth_operator(len(m.V), E)
    out = []
    for key, k in (("depth", 60), ("depth_mid", 30)):
        g = m.d[key].astype(np.float64)
        g = g - laplacian_smooth(g[:, None], M, k)[:, 0]        # remove the per-limb shrinkage bias
        s = np.percentile(g[g > 0], 80)
        out.append(np.clip(g / s, 0, 3))
    g = np.maximum(out[0], out[1])
    return 0.5 * (g + g[mirror_vertices(m)])          # symmetric, so left and right cut the same way


def edge_features(m, gv):
    ge = 0.5 * (gv[m.adj_edge[:, 0]] + gv[m.adj_edge[:, 1]])
    n0, n1 = m.fn[m.adj[:, 0]], m.fn[m.adj[:, 1]]
    ang = np.degrees(np.arccos(np.clip((n0 * n1).sum(1), -1, 1)))
    # concave if the neighbour's centroid sits above this face's plane
    concave = ((m.cen[m.adj[:, 1]] - m.cen[m.adj[:, 0]]) * n0).sum(1) > 0
    crease = np.where(concave, ang, 0.0)
    return ge, crease


# ------------------------------------------------------------------------------------------------ seeds
def cast_seeds(m):
    import trimesh
    tm = trimesh.Trimesh(m.C, m.F, process=False)
    ray = trimesh.ray.ray_triangle.RayMeshIntersector(tm)
    vd = os.path.join(SCRATCH, "views")
    groups = {}
    for name, pts in list(SEEDS.items()) + list(MID.items()):
        groups[name] = []
        for view, u, v in pts:
            j = json.load(open(os.path.join(vd, f"view_{view}.json")))
            c, r, up, rd = (np.array(j[k], float) for k in ("centre", "right", "up", "ray"))
            p = c + r * (u / j["px"] - 0.5) * j["size"] + up * (0.5 - v / j["px"]) * j["size"]
            org = p - rd * j["dist"]
            loc, ri, fi = ray.intersects_location([org], [rd], multiple_hits=True)
            lo, hi = HALF_X.get(view, (-9, 9))
            keep = (loc[:, 0] > lo) & (loc[:, 0] < hi) if len(fi) else []
            loc, fi = (loc[keep], fi[keep]) if len(fi) else (loc, fi)
            if len(fi) == 0:
                print(f"  seed miss: {name} {view} {u},{v}")
                continue
            k = np.argmin(np.linalg.norm(loc - org, axis=1))
            groups[name].append((int(fi[k]), loc[k]))
    return groups


def snap_seeds(m, groups, gf, radius=0.003):
    """A seed that lands in a groove is walled in by the growth costs, so move it to the least-grooved face within
    `radius` (3 mm), preferring nearer faces."""
    kd = cKDTree(m.cen)
    out = {}
    for name, hits in groups.items():
        out[name] = []
        for f, p in hits:
            near = np.array(kd.query_ball_point(m.cen[f], radius))
            score = gf[near] + 30.0 * np.linalg.norm(m.cen[near] - m.cen[f], axis=1)
            g = int(near[np.argmin(score)])
            out[name].append((g, m.cen[g]))
    return out


# ------------------------------------------------------------------------------------------------ labels
def build_labels(m, groups):
    """Label table + seed faces. Left seeds as placed, right seeds mirrored (x -> -x, nearest face)."""
    kd = cKDTree(m.cen)
    names, sides, seeds = [], [], []
    other = []
    for name, hits in groups.items():
        if not hits:
            continue
        L = [f for f, _ in hits]
        R = [int(kd.query(p * [-1, 1, 1])[1]) for _, p in hits]
        if name.startswith("~"):
            other += L + R
        elif name in MID:
            names.append(name); sides.append("mid"); seeds.append(sorted(set(L + R)))
        else:
            names += [name, name]; sides += ["l", "r"]; seeds += [L, R]
    names.append("other"); sides.append("mid"); seeds.append(other)
    names += ["hand_l", "hand_r"]; sides += ["l", "r"]; seeds += [[], []]
    return names, sides, seeds


def hard_masks(m):
    """Faces fixed by geometry: hands (past the wrist plane) and feet (below the ankle band)."""
    c = m.cen
    hand_l = ((c - WRIST_P) @ WRIST_N > 0) & (c[:, 0] > 0.15)
    cm = c * [-1, 1, 1]
    hand_r = ((cm - WRIST_P) @ WRIST_N > 0) & (c[:, 0] < -0.15)
    foot = c[:, 2] < FOOT_Z
    return hand_l, hand_r, foot


def grow(m, seeds, cost_e, fixed):
    """Multi-source Dijkstra on the face graph; returns the label of the nearest seed (groove-weighted)."""
    n = len(m.F)
    a, b = m.adj[:, 0], m.adj[:, 1]
    w = np.linalg.norm(m.cen[a] - m.cen[b], axis=1) * cost_e + 1e-9
    G = sp.coo_matrix((np.r_[w, w], (np.r_[a, b], np.r_[b, a])), shape=(n, n)).tocsr()
    src, lab_of = [], []
    for k, s in enumerate(seeds):
        src += list(s); lab_of += [k] * len(s)
    for k, mask in fixed.items():
        idx = np.nonzero(mask)[0]
        src += list(idx); lab_of += [k] * len(idx)
    src = np.array(src); lab_of = np.array(lab_of)
    uniq, first = np.unique(src, return_index=True)
    dist, pred, sources = csg.dijkstra(G, directed=False, indices=uniq, return_predecessors=True, min_only=True)
    lut = dict(zip(uniq.tolist(), lab_of[first].tolist()))
    lab = np.array([lut.get(s, -1) for s in sources.tolist()])
    return lab, dist


def alpha_expansion(m, lab, U_of, w, cand_of, K, sweeps=3):
    """Potts alpha-expansion where label a may only expand into its candidate faces cand_of(a).
    U_of(a, idx) gives the unary of label a on faces idx; unary of the current labels is cached."""
    import maxflow
    n = len(lab)
    a_, b_ = m.adj[:, 0], m.adj[:, 1]
    nb_ptr, nb_idx, nb_w = csr_neigh(n, a_, b_, w)
    cur_u = np.zeros(n)
    for k in range(K):
        idx = np.nonzero(lab == k)[0]
        if len(idx):
            cur_u[idx] = U_of(k, idx)
    for sweep in range(sweeps):
        changed = 0
        for a in np.random.RandomState(sweep).permutation(K):
            cand = cand_of(a, lab)
            cand = cand[lab[cand] != a]
            if len(cand) == 0:
                continue
            ua = U_of(a, cand)
            pos = -np.ones(n, np.int64)
            pos[cand] = np.arange(len(cand))
            keep = cur_u[cand].copy()           # cost of x=0 (keep current label)
            sw = ua.copy()                       # cost of x=1 (switch to a)
            # edges from candidates to fixed (non-candidate) neighbours
            cnt = nb_ptr[cand + 1] - nb_ptr[cand]
            rows = np.repeat(np.arange(len(cand)), cnt)
            eidx = np.repeat(nb_ptr[cand] - np.r_[0, np.cumsum(cnt)[:-1]], cnt) + np.arange(cnt.sum())
            cols, ww = nb_idx[eidx], nb_w[eidx]
            fixed_nb = pos[cols] < 0
            lq = lab[cols]
            lp = lab[cand[rows]]
            np.add.at(keep, rows[fixed_nb], ww[fixed_nb] * (lp[fixed_nb] != lq[fixed_nb]))
            np.add.at(sw, rows[fixed_nb], ww[fixed_nb] * (lq[fixed_nb] != a))
            # candidate-candidate edges (each once)
            inner = (~fixed_nb) & (pos[cols] > rows)
            p, q, we = rows[inner], pos[cols[inner]], ww[inner]
            lpp, lqq = lab[cand[p]], lab[cand[q]]
            A = we * (lpp != lqq)               # both keep
            B = we * (lpp != a)                 # p keep, q switch
            C = we * (a != lqq)                 # p switch, q keep
            # both switch costs 0. E(xp,xq) = A + (C-A) xp - C xq + (B+C-A)(1-xp) xq, and B+C-A >= 0 for Potts
            np.add.at(sw, p, np.maximum(C - A, 0)); np.add.at(keep, p, np.maximum(A - C, 0))
            np.add.at(keep, q, C)
            g = maxflow.Graph[float]()
            nodes = g.add_nodes(len(cand))
            g.add_grid_tedges(nodes, sw, keep)
            pw = B + C - A
            s = pw > 0
            g.add_edges(p[s], q[s], pw[s], np.zeros(s.sum()))
            g.maxflow()
            take = g.get_grid_segments(nodes)    # True = sink side = x=1 (switch)
            if take.any():
                idx = cand[take]
                lab[idx] = a
                cur_u[idx] = ua[take]
                changed += int(take.sum())
        print(f"  sweep {sweep}: {changed} faces changed")
        if changed == 0:
            break
    return lab


def csr_neigh(n, a, b, w):
    src = np.r_[a, b]; dst = np.r_[b, a]; ww = np.r_[w, w]
    o = np.argsort(src, kind="stable")
    src, dst, ww = src[o], dst[o], ww[o]
    ptr = np.searchsorted(src, np.arange(n + 1))
    return ptr, dst, ww


def smooth_teeth(m, lab, locked, iters=4):
    """Single triangles poking across a border: a face whose neighbours (2 of 3 or more) share another label joins it."""
    n = len(lab)
    a, b = m.adj[:, 0], m.adj[:, 1]
    for _ in range(iters):
        src = np.r_[a, b]; nl = np.r_[lab[b], lab[a]]
        diff = nl != lab[src]
        key = src[diff] * 100000 + nl[diff]
        u, c = np.unique(key, return_counts=True)
        f, l = u // 100000, u % 100000
        sel = (c >= 2) & ~locked[f]
        if not sel.any():
            break
        lab = lab.copy()
        lab[f[sel]] = l[sel]
    return lab


def components(m, mask):
    idx = np.nonzero(mask)[0]
    sel = mask[m.adj[:, 0]] & mask[m.adj[:, 1]]
    a, b = m.adj[sel, 0], m.adj[sel, 1]
    n = len(m.F)
    G = sp.coo_matrix((np.ones(len(a)), (a, b)), shape=(n, n))
    _, comp = csg.connected_components(G, directed=False)
    return idx, comp[idx]


def clean_crumbs(m, lab, names, keep_multi, seed_owner):
    """Every patch of a label other than its largest joins the neighbour label it shares the longest border with,
    unless it holds one of that label's seeds. Labels in keep_multi keep any patch bigger than crumb_area / 8."""
    total = 0
    for it in range(6):
        moved = 0
        for k in range(len(names)):
            idx, comp = components(m, lab == k)
            if len(idx) == 0:
                continue
            areas = np.bincount(comp, weights=m.area[idx])
            ids = np.nonzero(areas)[0]
            big = ids[np.argmax(areas[ids])]
            seeded = set(comp[seed_owner[idx] == k].tolist())
            seeded = {c for c in seeded if areas[c] >= P["crumb_area"]}      # a seed stranded on a crumb was wrong
            bad = [c for c in ids if c != big and c not in seeded
                   and (names[k] not in keep_multi or areas[c] < P["crumb_area"] / 8)]
            if not bad:
                continue
            badmask = np.zeros(len(lab), bool)
            badmask[idx[np.isin(comp, bad)]] = True
            compof = -np.ones(len(lab), np.int64)
            compof[idx] = comp
            # border length to each other label, per bad patch
            a, b = m.adj[:, 0], m.adj[:, 1]
            s1 =badmask[a] & (lab[b] != k); s2 = badmask[b] & (lab[a] != k)
            pc = np.r_[compof[a[s1]], compof[b[s2]]]
            pl = np.r_[lab[b[s1]], lab[a[s2]]]
            pw = np.r_[m.el[s1], m.el[s2]]
            best = {}
            for c_, l_, w_ in zip(pc.tolist(), pl.tolist(), pw.tolist()):
                d = best.setdefault(c_, {})
                d[l_] = d.get(l_, 0) + w_
            for c_ in bad:
                if c_ in best:
                    tgt = max(best[c_], key=best[c_].get)
                    sel = idx[comp == c_]
                    lab[sel] = tgt
                    moved += len(sel)
        total += moved
        if moved == 0:
            break
    return lab, total


def step_label():
    t0 = time.time()
    m = Mesh()
    gv = groove_field(m)
    ge, crease = edge_features(m, gv)
    print(f"[label] mesh {len(m.F)} faces; groove>1 on {100 * (gv > 1).mean():.1f}% of verts")
    groups = cast_seeds(m)
    gf = gv[m.F].mean(1)
    groups = snap_seeds(m, groups, gf)
    names, sides, seeds = build_labels(m, groups)
    K = len(names)
    hand_l, hand_r, foot = hard_masks(m)
    i_other, i_hl, i_hr = names.index("other"), names.index("hand_l"), names.index("hand_r")
    fixed_mask = hand_l | hand_r | foot
    # drop seeds that fell into fixed areas
    seeds = [[f for f in s if not fixed_mask[f]] for s in seeds]
    print(f"[label] {K} labels, {sum(map(len, seeds))} seed faces ({time.time() - t0:.0f}s)")
    # seeds are hard: a seed face (and its 1-ring) keeps its label through the cut and the clean-up
    seed_owner = -np.ones(len(m.F), np.int64)
    for k, s_ in enumerate(seeds):
        seed_owner[s_] = k
    for _ in range(2):
        a_, b_ = m.adj[:, 0], m.adj[:, 1]
        grow_ = (seed_owner[a_] >= 0) & (seed_owner[b_] < 0)
        seed_owner[b_[grow_]] = seed_owner[a_[grow_]]
        grow_ = (seed_owner[b_] >= 0) & (seed_owner[a_] < 0)
        seed_owner[a_[grow_]] = seed_owner[b_[grow_]]

    # 1. region prior: groove-weighted growth
    cost_e = 1.0 + P["groove_A"] * np.clip(ge, 0, 3) ** 2 + 0.05 * np.clip(crease - 15, 0, None) ** 1.5
    fixed = {i_hl: hand_l, i_hr: hand_r, i_other: foot}
    lab0, dist0 = grow(m, seeds, cost_e, fixed)
    lab0[lab0 < 0] = i_other
    print(f"[label] grown ({time.time() - t0:.0f}s)")

    # 2. graph cut
    p3 = S.p3sam_faces(m.V, m.F)
    p3border = (p3[m.adj[:, 0]] != p3[m.adj[:, 1]]) if p3 is not None else np.zeros(len(m.adj), bool)
    cheap = np.exp(-1.2 * np.clip(ge, 0, 3)) * np.exp(-np.clip(crease - 8, 0, None) / 20.0)
    cheap = cheap * np.where(p3border, 0.5, 1.0)
    w = P["lam"] * m.el * (P["eps"] + cheap) * 400.0           # ~unit cost per 2.5 mm of smooth cut
    amean = m.area.mean()
    trees = {}

    def region_tree(k):
        if k not in trees:
            idx = np.nonzero(lab0 == k)[0]
            trees[k] = cKDTree(m.cen[idx]) if len(idx) else None
        return trees[k]

    def U_of(k, idx):
        if k in (i_hl, i_hr):
            msk = hand_l if k == i_hl else hand_r
            return np.where(msk[idx], 0.0, 1e6)
        u = np.zeros(len(idx))
        u[fixed_mask[idx]] = 1e6
        so = seed_owner[idx]
        u[(so >= 0) & (so != k)] = 1e6
        if k == i_other:
            u[foot[idx]] = 0.0
        t = region_tree(k)
        if t is None:
            return np.full(len(idx), 1e6)
        d, _ = t.query(m.cen[idx], distance_upper_bound=4 * P["band"])
        d = np.where(np.isinf(d), 4 * P["band"], d)
        return u + (m.area[idx] / amean) * np.minimum((d / P["band"]) ** 2, P["cap"])

    def cand_of(k, lab):
        if k in (i_hl, i_hr):
            return np.nonzero(hand_l if k == i_hl else hand_r)[0]
        t = region_tree(k)
        if t is None:
            return np.zeros(0, np.int64)
        near = cand_cache.get(k)
        if near is None:
            d, _ = t.query(m.cen, distance_upper_bound=3 * P["band"])
            near = np.nonzero(np.isfinite(d) & ~fixed_mask & ((seed_owner < 0) | (seed_owner == k)))[0]
            cand_cache[k] = near
        return near

    cand_cache = {}
    lab = alpha_expansion(m, lab0.copy(), U_of, w, cand_of, K)
    print(f"[label] graph cut done ({time.time() - t0:.0f}s)")

    # 3. teeth and crumbs
    lab = smooth_teeth(m, lab, locked=fixed_mask | (seed_owner >= 0))
    lab, moved = clean_crumbs(m, lab, names, keep_multi={"other"}, seed_owner=seed_owner)
    print(f"[label] crumbs merged: {moved} faces ({time.time() - t0:.0f}s)")

    # drop labels that ended empty, write outputs
    used = np.unique(lab)
    remap = -np.ones(K, np.int64)
    remap[used] = np.arange(len(used))
    out_lab = remap[lab].astype(np.int32)
    out_names = [names[k] for k in used]
    out_sides = [sides[k] for k in used]
    np.save(os.path.join(OUT, "face_labels.npy"), out_lab)
    json.dump({"labels": [{"index": i, "id": n, "side": s} for i, (n, s) in enumerate(zip(out_names, out_sides))]},
              open(os.path.join(OUT, "labels.json"), "w"), indent=1)
    np.savez_compressed(os.path.join(SCRATCH, "label_dbg.npz"), lab0=lab0, lab=lab, gv=gv.astype(np.float32),
                        names=np.array(names), cut_w=w.astype(np.float32), cheap=cheap.astype(np.float32))
    print(f"[label] wrote {len(out_names)} labels ({time.time() - t0:.0f}s)")


# ------------------------------------------------------------------------------------------------ render / report
def step_render(*which):
    """Colour renders (+ annotated copies) of the final labels; `render lab0` shows the grown prior instead,
    `render groove` adds the groove-strength map (both into $SCRATCH for debugging)."""
    m = Mesh()
    views = [w for w in which if w not in ("lab0", "groove", "borders")]
    if "borders" in which:
        pass
    elif "lab0" in which:
        d = np.load(os.path.join(SCRATCH, "label_dbg.npz"))
        render_labels(m, d["lab0"], [str(x) for x in d["names"]], os.path.join(SCRATCH, "lab0"), views)
    else:
        lab = np.load(os.path.join(OUT, "face_labels.npy"))
        names = [l["id"] for l in json.load(open(os.path.join(OUT, "labels.json")))["labels"]]
        render_labels(m, lab, names, RENDERS, views)
    if "borders" in which:
        lab = np.load(os.path.join(OUT, "face_labels.npy"))
        bad = np.zeros(len(lab), bool)
        cut = lab[m.adj[:, 0]] != lab[m.adj[:, 1]]
        bad[m.adj[cut, 0]] = True
        bad[m.adj[cut, 1]] = True
        col = np.where(bad[:, None], [[0.05, 0.05, 0.9]], [[0.75, 0.62, 0.58]])
        np.savez_compressed(os.path.join(SCRATCH, "render_borders.npz"), v=m.C.astype(np.float32),
                            f=m.F.astype(np.int32), col=col.astype(np.float32))
        S.blender("v2_render.py", os.path.join(SCRATCH, "render_borders.npz"), os.path.join(SCRATCH, "borders"), *views)
    if "groove" in which:
        d = np.load(os.path.join(SCRATCH, "label_dbg.npz"))
        g = np.clip(d["gv"][m.F].mean(1) / 2, 0, 1)
        col = np.stack([0.4 + 0.6 * g, 0.4 - 0.3 * g, 0.4 - 0.3 * g], 1)
        np.savez_compressed(os.path.join(SCRATCH, "render_groove.npz"), v=m.C.astype(np.float32),
                            f=m.F.astype(np.int32), col=col.astype(np.float32))
        S.blender("v2_render.py", os.path.join(SCRATCH, "render_groove.npz"), os.path.join(SCRATCH, "groove"), *views)


# Kelly's colours of maximum contrast (minus white, black, grey) plus a teal
PALETTE = [(0.95, 0.76, 0.00), (0.53, 0.34, 0.57), (0.95, 0.52, 0.00), (0.63, 0.79, 0.95), (0.75, 0.00, 0.20),
           (0.76, 0.70, 0.50), (0.00, 0.53, 0.34), (0.90, 0.56, 0.67), (0.00, 0.40, 0.65), (0.98, 0.58, 0.47),
           (0.38, 0.31, 0.59), (0.96, 0.65, 0.00), (0.70, 0.27, 0.42), (0.86, 0.83, 0.00), (0.53, 0.18, 0.09),
           (0.55, 0.71, 0.00), (0.40, 0.27, 0.13), (0.89, 0.35, 0.13), (0.17, 0.24, 0.15), (0.37, 0.83, 0.78)]


def palette_for(m, lab, names):
    """Colour per label so that touching muscles differ; a left/right pair shares its colour."""
    base = sorted(set(names))
    bi = np.array([base.index(n) for n in names])
    cut = lab[m.adj[:, 0]] != lab[m.adj[:, 1]]
    pa, pb = bi[lab[m.adj[cut, 0]]], bi[lab[m.adj[cut, 1]]]
    nb = {i: set() for i in range(len(base))}
    for x, y in set(zip(pa.tolist(), pb.tolist())):
        if x != y:
            nb[x].add(y); nb[y].add(x)
    col, count = {}, np.zeros(len(PALETTE))
    for i in sorted(nb, key=lambda i: (-len(nb[i]), base[i])):
        n = base[i]
        if n in ("other", "unlabeled_groin") or n.startswith("hand"):
            continue
        used = {col.get(j) for j in nb[i]}
        free = [k for k in range(len(PALETTE)) if k not in used] or list(range(len(PALETTE)))
        col[i] = min(free, key=lambda k: (count[k], k))
        count[col[i]] += 1
    out = []
    for k, n in enumerate(names):
        out.append(label_colour(0, n) if bi[k] not in col else PALETTE[col[bi[k]]])
    return np.array(out)


def step_qa(*which):
    """Seed views (same cameras as the seed-placement grids) coloured by the final labels, with the seeds drawn:
    $SCRATCH/qa/annotated/<view>.png."""
    from v2_viewdefs import VIEWS
    m = Mesh()
    lab = np.load(os.path.join(OUT, "face_labels.npy"))
    names = [l["id"] for l in json.load(open(os.path.join(OUT, "labels.json")))["labels"]]
    pal = palette_for(m, lab, names)
    qd = os.path.join(SCRATCH, "qa")
    os.makedirs(qd, exist_ok=True)
    np.savez_compressed(os.path.join(SCRATCH, "qa_in.npz"), v=m.C.astype(np.float32), f=m.F.astype(np.int32),
                        col=pal[lab].astype(np.float32))
    S.blender("v2_views.py", os.path.join(SCRATCH, "qa_in.npz"), qd, *which)
    annotate(m, lab, names, qd, which, views=VIEWS, fname="view_{}.png", seeds=True, pal=pal)


def render_labels(m, lab, names, outdir, views):
    pal = palette_for(m, lab, names)
    col = pal[lab]
    np.savez_compressed(os.path.join(SCRATCH, "render_in.npz"), v=m.C.astype(np.float32), f=m.F.astype(np.int32),
                        col=col.astype(np.float32))
    S.blender("v2_render.py", os.path.join(SCRATCH, "render_in.npz"), outdir, *views)
    annotate(m, lab, names, outdir, views)


ABBR = [("brachii_", ""), ("_head", ""), ("pectoralis_major_", "pec_"), ("extensor_", "ext_"), ("flexor_", "flex_"),
        ("digitorum", "dig"), ("carpi_", "c_"), ("radialis", "rad"), ("ulnaris", "uln"), ("gastrocnemius", "gastroc"),
        ("trapezius", "trap"), ("latissimus_dorsi", "lats"), ("gluteus_", "glut_"), ("tensor_fasciae_latae", "TFL"),
        ("iliotibial_tract", "ITB"), ("sternocleidomastoid", "SCM"), ("longus", "lng"), ("brevis", "brv")]


def annotate(m, lab, names, outdir, which=(), views=None, fname="{}.png", seeds=False, pal=None):
    """Write <outdir>/annotated/<view>.png: the colour render with each visible patch's label name on it.
    With seeds=True (QA on the seed views) the seed pixels are drawn as dots too."""
    from PIL import Image, ImageDraw, ImageFont
    from v2_viewdefs import RENDER_VIEWS, HALF_X
    views = views or RENDER_VIEWS
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 13)
    except OSError:
        font = ImageFont.load_default()
    od = os.path.join(outdir, "annotated")
    os.makedirs(od, exist_ok=True)
    for name, (centre, size, d, right, dist) in views.items():
        if which and name not in which:
            continue
        B = max(3, int(round(0.003 / size * 1200)))      # ~3 mm bins: no holes in the centroid splat
        d = np.array(d, float); d /= np.linalg.norm(d)
        r = np.array(right, float); r = r - d * (r @ d); r /= np.linalg.norm(r)
        up = np.cross(d, r)
        rel = m.cen - np.array(centre)
        u = ((rel @ r) / size + 0.5) * 1200
        v = (0.5 - (rel @ up) / size) * 1200
        depth = rel @ d
        ok = (depth < dist) & (u >= 0) & (u < 1200) & (v >= 0) & (v < 1200)
        lo, hi = HALF_X.get(name, (-9, 9))
        ok &= (m.cen[:, 0] > lo) & (m.cen[:, 0] < hi)
        idx = np.nonzero(ok)[0]
        bins = (v[idx] // B).astype(int) * (1200 // B) + (u[idx] // B).astype(int)
        o = np.lexsort((-depth[idx], bins))
        bins, idx = bins[o], idx[o]
        first = np.r_[True, bins[1:] != bins[:-1]]
        vis = idx[first]
        vis = vis[m.fn[vis] @ d > 0.05]                 # nearest face per pixel bin, kept if it faces the camera
        im = Image.open(os.path.join(outdir, fname.format(name))).convert("RGB")
        dr = ImageDraw.Draw(im)
        from scipy import ndimage
        G = 1200 // B
        bu, bv = (u[vis] // B).astype(int).clip(0, G - 1), (v[vis] // B).astype(int).clip(0, G - 1)
        for k in np.unique(lab[vis]):
            s_ = lab[vis] == k
            grid = np.zeros((G, G), bool)
            grid[bv[s_], bu[s_]] = True
            cc, ncc = ndimage.label(grid)
            for c in range(1, ncc + 1):
                yy, xx = np.nonzero(cc == c)
                if len(yy) < max(12, (15 / B) ** 2):
                    continue
                j = np.argmin((xx - xx.mean()) ** 2 + (yy - yy.mean()) ** 2)
                t = names[k]
                for a_, b_ in ABBR:
                    t = t.replace(a_, b_)
                x, y = (xx[j] + 0.5) * B, (yy[j] + 0.5) * B
                dr.text((x + 1, y + 1), t, fill=(0, 0, 0), font=font, anchor="mm")
                dr.text((x, y), t, fill=(255, 255, 255), font=font, anchor="mm")
        if seeds:
            allseeds = list(SEEDS.items()) + list(MID.items())
            for sname, pts in allseeds:
                for view, su, sv in pts:
                    if view != name:
                        continue
                    k = names.index(sname) if sname in names else -1
                    c = tuple(int(255 * x) for x in (pal[k] if k >= 0 else (0.3, 0.3, 0.3)))
                    dr.ellipse([su - 7, sv - 7, su + 7, sv + 7], fill=c, outline=(255, 255, 255), width=2)
                    t = sname
                    for a_, b_ in ABBR:
                        t = t.replace(a_, b_)
                    dr.text((su + 10, sv), t, fill=(255, 255, 0), font=font, anchor="lm")
        im.save(os.path.join(od, f"{name}.png"))


def step_report():
    m = Mesh()
    lab = np.load(os.path.join(OUT, "face_labels.npy"))
    labels = json.load(open(os.path.join(OUT, "labels.json")))["labels"]
    stats = []
    tot = m.area.sum()
    cut = lab[m.adj[:, 0]] != lab[m.adj[:, 1]]
    d = np.load(os.path.join(SCRATCH, "label_dbg.npz"))
    gv = d["gv"]
    ge = 0.5 * (gv[m.adj_edge[:, 0]] + gv[m.adj_edge[:, 1]])
    for L in labels:
        k = L["index"]
        idx, comp = components(m, lab == k)
        areas = np.bincount(comp, weights=m.area[idx]) if len(idx) else np.zeros(1)
        areas = areas[areas > 0]
        stats.append(dict(id=L["id"], side=L["side"], faces=int(len(idx)), area_cm2=round(float(areas.sum() * 1e4), 2),
                          patches=int(len(areas)), crumbs=int(((areas < P["crumb_area"])).sum()) if len(areas) > 1 else 0))
    # symmetry: does the mirror image of each face carry the mirrored label?
    ids = [(L["id"], L["side"]) for L in labels]
    flip = {"l": "r", "r": "l", "mid": "mid"}
    mlab = np.array([ids.index((i, flip[sd])) if (i, flip[sd]) in ids else -1 for i, sd in ids])
    _, mf = cKDTree(m.cen).query(m.cen * [-1, 1, 1])
    sym = float(m.area[mlab[lab] == lab[mf]].sum() / tot)
    summary = dict(faces=int(len(lab)), labels=len(labels), symmetric_area=sym, cut_length_m=float(m.el[cut].sum()),
                   cut_in_groove=float(m.el[cut & (ge > 0.5)].sum() / max(m.el[cut].sum(), 1e-9)),
                   total_crumbs=int(sum(s["crumbs"] for s in stats)))
    json.dump(dict(summary=summary, labels=stats), open(os.path.join(BUILD, "stats.json"), "w"), indent=1)
    print(json.dumps(summary))
    step_report_md(stats, summary)


# ------------------------------------------------------------------------------------------------ report.md
NOT_PLACED = {
    "nasalis": "face labelled coarsely: nose is `other`",
    "procerus": "face labelled coarsely: between the brows is `frontalis`/`other`",
    "zygomaticus_minor": "merged into the `zygomaticus_major` cheek region",
    "levator_labii_superioris": "merged into the `zygomaticus_major` cheek region",
    "risorius": "merged into the `zygomaticus_major`/`masseter` regions",
    "depressor_anguli_oris": "chin/lower lip left as `orbicularis_oris`/`other`",
    "depressor_labii_inferioris": "chin/lower lip left as `orbicularis_oris`/`other`",
    "mentalis": "chin is `other`",
    "omohyoid": "thin strap not separable; inside the `sternohyoid`/`scalenus_medius` regions",
    "mylohyoid": "under-jaw surface labelled `digastric`",
    "pectineus": "on this model the femoral triangle is covered by the groin plate (`unlabeled_groin`)",
    "triceps_brachii_medial_head": "only a sliver shows by the elbow; it went to the long/lateral heads",
    "extensor_digiti_minimi": "no visible groove between it and `extensor_digitorum`",
    "flexor_digitorum_superficialis": "its visible strip (distal, between palmaris and FCU) is tendon-striated on this "
                                      "model; seeds there stay walled in, so that area is in `palmaris_longus`/"
                                      "`flexor_carpi_ulnaris`",
    "abductor_pollicis_longus": "thumb muscles by the wrist are not separable from `extensor_carpi_radialis_brevis`/"
                                "`extensor_digitorum`",
    "extensor_pollicis_brevis": "as abductor_pollicis_longus",
    "pyramidalis": "under the groin plate",
    "linea_alba": "not a separate label: left and right `rectus_abdominis` meet in the midline groove",
    "extensor_hallucis_longus": "only its tendon shows; it is inside the `extensor_digitorum_longus`/ankle regions",
    "fibularis_tertius": "not separable from `extensor_digitorum_longus`",
    "abductor_pollicis_brevis": "hand (replaced later)", "flexor_pollicis_brevis": "hand (replaced later)",
    "abductor_digiti_minimi_hand": "hand (replaced later)", "flexor_digiti_minimi_hand": "hand (replaced later)",
    "lumbricals_hand": "hand (replaced later)", "dorsal_interossei_hand": "hand (replaced later)",
    "abductor_hallucis": "feet are one `other` region", "flexor_digitorum_brevis": "feet are one `other` region",
    "abductor_digiti_minimi_foot": "feet are one `other` region",
    "extensor_digitorum_brevis": "feet are one `other` region", "extensor_hallucis_brevis": "feet are one `other` region",
    "dorsal_interossei_foot": "feet are one `other` region",
    "occipitalis": None,
}

KNOWN_ISSUES = """\
- **Splits with no groove are drawn by the seeds alone.** Pec clavicular/sternocostal/abdominal, the three deltoid
  heads, the three trapezius parts and the two biceps heads have no visible groove between them on this model. Their
  borders run where the seed regions meet, then straightened by the cut. They are plausible but not anatomical
  landmarks. Check them against the plates before relying on exact percentages.
- **Forearm is the weakest region.** The sculpt's forearm grooves are shallow and partly fibre striation. Brachioradialis
  is large (about the radial third of the front). The flexor group (pronator teres, FCR, palmaris, FDS, FCU) and the
  extensor group (ECRL, ECRB, extensor digitorum, ECU, anconeus) are in the right order around the arm, but their
  borders are approximate. FDS is one small seed between palmaris and FCU.
- **Medial upper arm and inner thigh are hard to see in the A-pose.** Triceps long head vs biceps short head on the
  inner arm, and gracilis vs the adductors on the inner thigh, were seeded from half-body views and may be off by a
  centimetre or two.
- **Lower back.** Below the trapezius apex the model shows the thoracolumbar fascia over the erector spinae bulge.
  The diamond is labelled `longissimus_thoracis`, because so many exercises reference it. `iliocostalis_lumborum` is
  not separated from it, and anatomically the surface there is fascia.
- **Face is coarse.** Only the larger facial muscles are labelled. Nose, ears, zygomatic arch, eyelid/eye, chin and lips
  partly go to `other`.
- **Borders follow triangle edges**, so at full zoom they are slightly saw-toothed (about 1 mm triangles). There is
  no sub-triangle re-cut.
- **Left/right symmetry** is enforced through mirrored seeds and a mirrored groove field, but the decimated
  triangulation differs per side. About {sym:.0%} of the surface area has the mirrored label at its mirror point;
  most of the difference is a few-millimetre shift of borders.
- **Multi-patch labels** (listed in the table) are intended: soleus shows on both sides of the Achilles. Any
  other split comes from a seed on the far side of a groove that the clean-up kept because it held a seed.
- **P3-SAM** only found {p3n} segments on the whole figure (limbs and trunk). Its borders are a weak cue here, so
  almost every cut is driven by the groove field.
"""


def step_report_md(stats, summary):
    import csv
    ids = list(csv.DictReader(open(os.path.join(S.ROOT, "data/src/muscle-ids.tsv")), delimiter="\t"))
    ex = json.load(open(os.path.join(S.ROOT, "data/exercises.json")))["exercises"]
    use = {}
    for e in ex:
        for role, lst in e["muscles"].items():
            for i in lst:
                use[i] = use.get(i, 0) + 1
    by = {}
    for s_ in stats:
        by.setdefault(s_["id"], {})[s_["side"]] = s_
    p3 = os.path.join(SCRATCH, "p3sam.npz")
    p3n = len(np.unique(np.load(p3)["labels"])) if os.path.exists(p3) else 0
    L = ["# v2 muscle split: report", "",
         "Split of the AI-generated écorché `source/own/body_v2.glb` into named surface muscles. Built only from",
         "the mesh, hand-placed seeds and public-domain anatomy plates (Gray's, Albinus). No third-party 3D model",
         "data was used.", "",
         "## Reproduce", "", "```sh",
         "python3 pipeline/split/split_v2.py all      # needs numpy, scipy, trimesh, fast_simplification, PyMaxflow, Pillow",
         "```", "",
         "This takes about 5 minutes. P3-SAM needs about 4 GB on one GPU; if it fails, the run carries on without it.",
         "Scratch files go to `build/split/scratch` (override with `FITNIT_SCRATCH`; `P3SAM_PY` names a Python with",
         "P3-SAM installed, `BLENDER` the Blender binary). The steps can also be",
         "run one at a time; see the docstring of `pipeline/split/split_v2.py`. `split_v2.py qa` draws the",
         "seeds over label-coloured copies of the seed views, for editing `seeds_v2.py`.", "",
         "## Outputs (source/own/labels)", "",
         f"- `work.ply`: the labelled mesh, {summary['faces']:,} faces, in the coordinates of a plain Blender import of"
         " body_v2.glb (Z up, figure faces +X, the model's left is +Y, about 0.98 tall). It is the merged import,"
         " decimated with fast_simplification.",
         "- `face_labels.npy`: int32, one label index per face of work.ply.",
         "- `labels.json`: `{\"labels\": [{\"index\", \"id\", \"side\"}]}`. Muscle ids come from data/src/muscle-ids.tsv,"
         " with `side` `l`/`r`. `hand_l`/`hand_r`, `unlabeled_groin` and `other` are `mid`, except the hands, which"
         " are l/r. `other` holds bone and tendon surface (clavicles, knees, tibia, ankle bands), the feet and face"
         " features.",
         "- `build/split/renders/` (not committed): colour-coded renders (front, back, left, right, close-ups of torso,"
         " head, arm and leg). `renders/annotated/` has the same images with every visible patch named.",
         "- `build/split/stats.json` (not committed): per-label faces, area, patch and crumb counts, plus the summary"
         " numbers below.", "",
         "## Method", "",
         "A seam-cut segmentation (groove-weighted region growing, then a graph cut) applied to muscles:",
         "",
         "1. **Grooves.** For each vertex, the depth below a heavily smoothed copy of the surface, minus a local average.",
         "   The sculpted fibre striations are smoothed out first, and the field is averaged with its mirror image.",
         "2. **Region prior.** 1-5 seed pixels per muscle (left side, mirrored) on gridded orthographic views",
         "   (`seeds_v2.py`), placed against the Gray's/Albinus and Wikimedia public-domain plates. A multi-source",
         "   Dijkstra over the faces, with a steep cost for stepping through a groove, grows every seed at once.",
         "3. **Graph cut.** Potts alpha-expansion. The unary is the squared distance from the label's grown region",
         "   (4 mm scale), and seed faces are hard. The pairwise term is the cut length, cheap in grooves, on concave",
         "   creases and on P3-SAM segment borders, and expensive across smooth surface.",
         "4. **Clean-up.** Saw-tooth triangles are absorbed. A patch of a label that is not its largest piece joins",
         "   its longest-border neighbour, unless it carries a seed.", "",
         "## Summary", "",
         f"- Labels: {summary['labels']} (muscles counted per side, plus hands, groin and other).",
         f"- Faces with a label other than `other`/hands: "
         f"{sum(s_['faces'] for s_ in stats if s_['id'] not in ('other', 'hand_l', 'hand_r')):,} of {summary['faces']:,}.",
         f"- Cut length {summary['cut_length_m']:.1f} m (model units). {summary['cut_in_groove']:.0%} of it lies in a "
         "detected groove. The rest is mostly the no-groove splits listed under known problems.",
         f"- Crumbs (extra patches under 4 cm² of a label): {summary['total_crumbs']}.",
         f"- Left/right agreement: {summary['symmetric_area']:.0%} of surface area has the mirrored label at its "
         "mirror point.", "",
         "## Labelled muscles", "",
         "Faces and areas are per side, as left / right. Area is in cm² of the 0.98-unit model. `ex` is how many",
         "exercises in data/exercises.json use the muscle.", "",
         "| id | faces L / R | area L / R (cm²) | patches L / R | ex |", "|---|---|---|---|---|"]
    order = [r["id"] for r in ids]
    for mid in sorted(by, key=lambda i: (order.index(i) if i in order else 999, i)):
        if mid in ("other", "hand_l", "hand_r", "unlabeled_groin"):
            continue
        l, r = by[mid].get("l", {}), by[mid].get("r", {})
        L.append(f"| {mid} | {l.get('faces', 0)} / {r.get('faces', 0)} | {l.get('area_cm2', 0)} / "
                 f"{r.get('area_cm2', 0)} | {l.get('patches', 0)} / {r.get('patches', 0)} | {use.get(mid, 0)} |")
    L += ["", "Non-muscle labels:", ""]
    for mid in ("hand_l", "hand_r", "unlabeled_groin", "other"):
        for sd, s_ in by.get(mid, {}).items():
            L.append(f"- `{mid}`: {s_['faces']:,} faces, {s_['area_cm2']} cm², {s_['patches']} patch(es)")
    placed = set(by)
    sup = [r for r in ids if r["id"] not in placed and r["layer"] == "superficial"]
    deep = [r for r in ids if r["id"] not in placed and r["layer"] == "deep"]
    L += ["", "## Not labelled", "", "Superficial in muscle-ids.tsv but not placed on this mesh:", ""]
    for r in sup:
        why = NOT_PLACED.get(r["id"]) or "not separable on this model's surface"
        L.append(f"- `{r['id']}` (ex {use.get(r['id'], 0)}): {why}")
    L += ["", "Deep in muscle-ids.tsv, so not visible on a surface model and not labelled (ex = exercise uses):", "",
          ", ".join(f"`{r['id']}` ({use.get(r['id'], 0)})" for r in deep), "",
          "## Known problems", "", KNOWN_ISSUES.format(sym=summary["symmetric_area"], p3n=p3n)]
    open(os.path.join(OUT, "report.md"), "w").write("\n".join(L) + "\n")
    print("[report] wrote", os.path.join(OUT, "report.md"))
