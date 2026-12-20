"""Stage 4: skin weights for the single fused surface.

    python3 pipeline/skin.py [--mesh build/body/body.npz] [--out weights_full.npz] [--png]

A surface body has no bones to measure distances to, so weights are computed from body *parts*: every vertex is scored by a normalised distance to each part,

    d_part(v) = (distance of v from the part's axis) / (the part's own surface radius in that direction)

which is ~1 on that part's skin and grows quickly away from it. The radius comes from the mesh itself: an
angular profile r(t, theta) measured slice by slice along every limb segment, and r(z, theta) around the
trunk. Where a limb is still fused to the trunk (armpit, groin) the limb's profile is frozen at the last
slice where it was separate, so the chest wall, the lats and the pecs are judged against the arm's real
thickness, not against whatever surface happens to be near the humerus, and they stay on the trunk.

Parts -> groups (trunk, arm L/R, leg L/R) by a steep soft-min of d, then inside each group the weight is
split along the chain by position, with a smooth band at every joint:
    trunk  Hips | Spine | Spine1 | Spine2 | Neck | Head by height (neck/head only inside the neck column),
           plus the Shoulder (clavicle/scapula) share over the shoulder girdle
    arm    Shoulder share at the root, Arm (+ArmRoll twist chain), ForeArm (+ForeArmRoll chain), Hand
    leg    UpLeg, Leg, Foot, ToeBase (the foot by height and depth, not by distance to the shin)
Then Laplacian smoothing over the surface, four influences per vertex. Hands are rigid on Hand (the hand
mesh will be replaced). Judge the result with pipeline/rom.py, not by these numbers.
"""
import os
import sys
import json
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import scipy.sparse as sp

import common as C

ARM_ROLLS, FORE_ROLLS = 4, 6            # must match rig.py / clips.py
CHAINS = {
    "Arm": [("ArmRoll", 0.14)] + [(f"ArmRoll{k}", 0.14 + 0.72 * k / ARM_ROLLS) for k in range(1, ARM_ROLLS)] + [("Arm", 0.86)],
    "ForeArm": [("ForeArm", 0.08)] + [(f"ForeArmRoll{k}", 0.08 + 0.82 * k / FORE_ROLLS) for k in range(1, FORE_ROLLS)] + [("ForeArmRoll", 0.90)],
}
SIDE_BONES = ["Shoulder", "Arm", "ArmRoll", "ArmRoll1", "ArmRoll2", "ArmRoll3", "ForeArm", "ForeArmRoll1", "ForeArmRoll2",
              "ForeArmRoll3", "ForeArmRoll4", "ForeArmRoll5", "ForeArmRoll", "Hand", "Fingers1", "Fingers2", "Fingers3",
              "Thumb1", "Thumb2", "Thumb3", "UpLeg", "Leg", "Foot", "ToeBase"]
BONES = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head"] + [s + b for s in ("Left", "Right") for b in SIDE_BONES]

K_GROUP = 9.0           # steepness of the part soft-min
SMOOTH_ITERS = 24       # Laplacian passes on the full-resolution surface (~2.5 mm edges)
GROUP_SMOOTH_ITERS = 80 # extra passes on the limb/trunk membership only
SHOULDER_ROOT = 0.25    # share of the arm's root (under the acromion) that rides the shoulder girdle
NB = 32                 # angular bins of the radius profiles


def smoothstep(e0, e1, x):
    u = np.clip((x - e0) / (e1 - e0), 0, 1)
    return u * u * (3 - 2 * u)


def chain_split(t, nodes):
    pos = np.array([p for _, p in nodes])
    out = np.zeros((len(t), len(nodes)))
    tc = np.clip(t, pos[0], pos[-1])
    for k in range(len(nodes) - 1):
        seg = (tc >= pos[k]) & (tc <= pos[k + 1])
        u = (tc[seg] - pos[k]) / (pos[k + 1] - pos[k])
        out[seg, k], out[seg, k + 1] = 1 - u, u
    return out


def band_split(x, cuts, widths):
    """Partition of unity over len(cuts)+1 consecutive bins of a scalar x, smooth over +-width at each cut."""
    n = len(x)
    out = np.zeros((n, len(cuts) + 1))
    # rebuild cleanly: bin k = s_{k} - s_{k+1} where s_k = smoothstep at cut k-1 (s_0 = 1, s_last+1 = 0)
    S = [np.ones(n)] + [smoothstep(c - w, c + w, x) for c, w in zip(cuts, widths)] + [np.zeros(n)]
    for k in range(len(cuts) + 1):
        out[:, k] = np.clip(S[k] - S[k + 1], 0, 1)
    return out


class Segment:
    """A limb segment a->b with an angular radius profile measured from the surface points near it."""

    def __init__(self, a, b, pts, cap, freeze_below=None, step=0.006):
        self.a, self.b = np.asarray(a, float), np.asarray(b, float)
        ab = self.b - self.a
        self.len = float(np.linalg.norm(ab))
        self.u = ab / self.len
        ref = np.array([0.0, 1.0, 0.0]) if abs(self.u[1]) < 0.9 else np.array([1.0, 0, 0])
        self.e1 = np.cross(self.u, ref)
        self.e1 /= np.linalg.norm(self.e1)
        self.e2 = np.cross(self.u, self.e1)
        t, rho, th = self.coords(pts)
        self.step = step
        self.nt = int(np.ceil(self.len / step)) + 1
        ok = (t >= 0) & (t <= self.len) & (rho < cap)
        ti = np.clip(np.round(t[ok] / step).astype(int), 0, self.nt - 1)
        bi = (th[ok] / (2 * np.pi) * NB).astype(int) % NB
        flat = np.full(self.nt * NB, -1.0)
        np.maximum.at(flat, ti * NB + bi, rho[ok])
        prof = flat.reshape(self.nt, NB)
        prof[prof <= 0] = np.nan
        # fill gaps: around the circle, then along the segment
        for i in range(self.nt):
            row = prof[i]
            if np.isfinite(row).sum() >= 3:
                idx = np.nonzero(np.isfinite(row))[0]
                prof[i] = np.interp(np.arange(NB), idx, row[idx], period=NB)
        good = np.nonzero(np.isfinite(prof).all(1))[0]
        for j in range(NB):
            prof[:, j] = np.interp(np.arange(self.nt), good, prof[good, j])
        if freeze_below is not None:     # limb root still fused to the trunk: keep the first separate slice
            f = int(np.clip(round(freeze_below / step), 0, self.nt - 1))
            prof[:f] = prof[f]
        # light smoothing along t
        k = np.ones(3) / 3
        prof = np.stack([np.convolve(np.pad(prof[:, j], 1, mode="edge"), k, "valid") for j in range(NB)], 1)
        self.prof = prof

    def coords(self, p):
        r = p - self.a
        t = r @ self.u
        x, y = r @ self.e1, r @ self.e2
        return t, np.hypot(x, y), np.arctan2(y, x) % (2 * np.pi)

    def ndist(self, p):
        t, rho, th = self.coords(p)
        ti = np.clip(np.round(t / self.step).astype(int), 0, self.nt - 1)
        f = th / (2 * np.pi) * NB - 0.5
        j0 = np.floor(f).astype(int) % NB
        w = f - np.floor(f)
        r = (1 - w) * self.prof[ti, j0] + w * self.prof[ti, (j0 + 1) % NB]
        out = np.clip(-t, 0, None) + np.clip(t - self.len, 0, None)
        return np.sqrt((rho / r) ** 2 + (out / r) ** 2), t


class Trunk:
    """Angular radius profile r(z, theta) of the trunk between the crotch and the armpits, around a per-slice
    centre. Above the armpits (where the arms join) the slice at the armpit is held; below the crotch the
    distance grows with the drop."""

    def __init__(self, V, z0, z1, step=0.006):
        self.z0, self.step = z0, step
        zs = np.arange(z0, z1 + step, step)
        cen, prof = [], []
        self.top_ok = z0
        for zz in zs:
            s = V[np.abs(V[:, 2] - zz) < step / 2]
            xs = np.sort(s[:, 0])
            g = np.diff(xs)
            i0 = np.searchsorted(xs, 0.0)
            lo, hi = i0 - 1, i0
            while lo > 0 and g[lo - 1] < 0.012:
                lo -= 1
            while hi < len(xs) - 1 and g[hi] < 0.012:
                hi += 1
            run = s[(s[:, 0] >= xs[max(lo, 0)]) & (s[:, 0] <= xs[min(hi, len(xs) - 1)])]
            separated = lo > 0 and hi < len(xs) - 1     # something (an arm) lies beyond a gap on both sides
            c = np.array([0.0, 0.5 * (run[:, 1].min() + run[:, 1].max())])
            rel = run[:, :2] - c
            rho = np.hypot(rel[:, 0], rel[:, 1])
            th = np.arctan2(rel[:, 1], rel[:, 0]) % (2 * np.pi)
            flat = np.full(NB, -1.0)
            np.maximum.at(flat, (th / (2 * np.pi) * NB).astype(int) % NB, rho)
            flat[flat <= 0] = np.nan
            idx = np.nonzero(np.isfinite(flat))[0]
            flat = np.interp(np.arange(NB), idx, flat[idx], period=NB)
            cen.append(c)
            prof.append(flat)
            if separated:
                self.top_ok = zz
        self.zs = zs
        self.cen = np.array(cen)
        self.prof = np.array(prof)
        top = int(np.searchsorted(zs, self.top_ok))
        self.prof[top:] = self.prof[top]
        self.cen[top:] = self.cen[top]
        self.z1 = zs[-1]

    def ndist(self, p):
        z = p[:, 2]
        zi = np.clip(np.round((z - self.z0) / self.step).astype(int), 0, len(self.zs) - 1)
        c = self.cen[zi]
        rel = p[:, :2] - c
        rho = np.hypot(rel[:, 0], rel[:, 1])
        th = np.arctan2(rel[:, 1], rel[:, 0]) % (2 * np.pi)
        f = th / (2 * np.pi) * NB - 0.5
        j0 = np.floor(f).astype(int) % NB
        w = f - np.floor(f)
        r = (1 - w) * self.prof[zi, j0] + w * self.prof[zi, (j0 + 1) % NB]
        below = np.clip(self.z0 - z, 0, None)
        return np.sqrt((rho / r) ** 2 + (below / 0.04) ** 2)


def laplacian(F, n):
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    A = sp.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n)).tocsr()
    A = ((A + A.T) > 0).astype(np.float32)
    deg = np.asarray(A.sum(1)).ravel()
    return sp.diags(1.0 / np.maximum(deg, 1)) @ A


def load_landmarks():
    with open(C.p("landmarks.json")) as f:
        L = json.load(f)
    return {k: (np.array(v) if isinstance(v, list) else v) for k, v in L.items()}


def mir(p):
    return np.array([-p[0], p[1], p[2]])


def compute(V, F, L, ref=None, verbose=True):
    """Weights for mesh (V, F). The radius profiles are measured on `ref` (default: V itself)."""
    t0 = time.time()
    R = V if ref is None else ref
    n = len(V)
    nb = len(BONES)
    W = np.zeros((n, nb), np.float32)
    col = {b: i for i, b in enumerate(BONES)}

    # ---------------------------------------------------------- part distances
    trunk = Trunk(R, L["crotch_z"], L["c7t1"][2])
    d_torso = trunk.ndist(V)
    # neck + head column
    neck = Segment(L["c7t1"] - np.array([0, 0, 0.03]), L["head_top"], R, cap=0.13, step=0.006)
    d_neck, t_neck = neck.ndist(V)
    d_trunk = np.minimum(d_torso, d_neck)

    groups = {"trunk": d_trunk}
    segs = {}
    for S, f in (("Left", lambda p: p), ("Right", mir)):
        sideR = R[(R[:, 0] > 0.0) if S == "Left" else (R[:, 0] < 0.0)]
        gh, el, wr, tip = f(L["shoulder"]), f(L["elbow"]), f(L["wrist"]), f(L["tip_row"])
        # the arm separates from the trunk ~ at the armpit: freeze the upper-arm profile until then
        up = Segment(gh, el, sideR, cap=0.085, freeze_below=0.09)
        fo = Segment(el, wr, sideR, cap=0.075)
        ha = Segment(wr, tip + (tip - wr) * 0.05, sideR, cap=0.09)
        d_up, t_up = up.ndist(V)
        d_fo, t_fo = fo.ndist(V)
        d_ha, t_ha = ha.ndist(V)
        groups["arm" + S] = np.minimum(np.minimum(d_up, d_fo), d_ha)
        hip, kn, an = f(L["hip"]), f(L["knee"]), f(L["ankle"])
        th_ = Segment(hip, kn, sideR, cap=0.13, freeze_below=(L["hip"][2] - L["crotch_z"]) + 0.03)
        sh_ = Segment(kn, an, sideR, cap=0.10)
        heel, toe, toetip = f(L["heel"]), f(L["toe"]), f(L["toe_tip"])
        foot_a = np.array([an[0], heel[1] - 0.01, 0.035])
        ft = Segment(foot_a, toetip + np.array([0, -0.01, 0.0]), sideR, cap=0.09)
        d_th, t_th = th_.ndist(V)
        d_sh, t_sh = sh_.ndist(V)
        d_ft, t_ft = ft.ndist(V)
        groups["leg" + S] = np.minimum(np.minimum(d_th, d_sh), d_ft)
        segs[S] = dict(up=(up, t_up), fo=(fo, t_fo), ha=(ha, t_ha), th=(th_, t_th), sh=(sh_, t_sh))

    names = list(groups)
    D = np.stack([groups[k] for k in names], 1)
    D = np.maximum(D, 1e-4)
    G = (D.min(1, keepdims=True) / D) ** K_GROUP
    G /= G.sum(1, keepdims=True)
    gi = {k: i for i, k in enumerate(names)}
    # the limb/trunk boundary itself is smoothed over a few centimetres of surface first: a sharp membership
    # step leaves torn-looking creases in the armpit and groin when the limb swings
    P = laplacian(F, n)
    for _ in range(GROUP_SMOOTH_ITERS):
        G = 0.5 * G + 0.5 * (P @ G)
    if verbose:
        print(f"[skin] part distances {time.time() - t0:.1f}s; group shares:",
              {k: round(float((G.argmax(1) == i).mean()), 3) for k, i in gi.items()})

    # ---------------------------------------------------------- trunk chain
    z = V[:, 2]
    gtr = G[:, gi["trunk"]]
    cuts = [L["l5s1"][2], L["l3l4"][2], L["t12l1"][2], L["c7t1"][2], L["c2c3"][2]]
    widths = [0.035, 0.035, 0.04, 0.035, 0.025]
    B = band_split(z, cuts, widths)          # Hips, Spine, Spine1, Spine2, Neck, Head
    # neck and head only inside the neck column; outside it the shoulders/trapezius stay on Spine2
    rho_neck = np.hypot(V[:, 0], V[:, 1] - np.interp(z, [L["c7t1"][2], L["c2c3"][2]], [L["c7t1"][1], L["c2c3"][1]]))
    inside = 1 - smoothstep(0.065, 0.11, rho_neck)
    # head vs neck: a plane through C2/C3 tilted down toward the front, so the jaw and chin ride the head
    # while the throat stays on the neck
    zp = (z - L["c2c3"][2]) + 0.45 * (L["c2c3"][1] - V[:, 1])
    head = smoothstep(-0.02, 0.02, zp)
    nh = B[:, 4] + B[:, 5]
    B[:, 5] = nh * head
    B[:, 4] = nh * (1 - head)
    inside = np.maximum(inside, head * (z > L["c7t1"][2]))
    for k in (4, 5):
        moved = B[:, k] * (1 - inside)
        B[:, k] -= moved
        B[:, 3] += moved
    # shoulder girdle (clavicle + scapula): lateral upper trunk, front above the upper chest, back over the scapula
    cy = np.interp(z, trunk.zs, trunk.cen[:, 1])
    front = V[:, 1] < cy
    lat = smoothstep(0.055, 0.13, np.abs(V[:, 0]))
    zf = smoothstep(L["sc"][2] - 0.07, L["sc"][2] - 0.01, z)
    zb = smoothstep(L["t12l1"][2] + 0.06, L["t12l1"][2] + 0.16, z)
    gird = lat * np.where(front, zf, zb) * (1 - smoothstep(L["c2c3"][2] - 0.04, L["c2c3"][2], z))
    gird *= 0.85 * (1 - inside * smoothstep(L["c7t1"][2], L["c7t1"][2] + 0.04, z))
    trunk_names = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head"]
    for k, b in enumerate(trunk_names):
        W[:, col[b]] += gtr * B[:, k] * (1 - gird)
    for S in ("Left", "Right"):
        sgn = 1 if S == "Left" else -1
        W[:, col[S + "Shoulder"]] += gtr * gird * (sgn * V[:, 0] > 0)

    # ---------------------------------------------------------- limbs
    for S, f in (("Left", lambda p: p), ("Right", mir)):
        g = G[:, gi["arm" + S]]
        up, t_up = segs[S]["up"]
        fo, t_fo = segs[S]["fo"]
        ha, t_ha = segs[S]["ha"]
        # position along the arm: 0 at the shoulder joint, 1 at the elbow, 2 at the wrist, 3 at the finger tips
        s = np.where(t_up < up.len, t_up / up.len, np.where(t_fo < fo.len, 1 + t_fo / fo.len, 2 + t_ha / ha.len))
        s = np.clip(s, -0.5, 3)
        # joints: elbow band +-0.035 m, wrist +-0.02 m
        Bt = band_split(s, [1.0, 2.0], [0.035 / up.len, 0.022 / fo.len])
        root = (1 - smoothstep(-0.10, 0.20, s)) * SHOULDER_ROOT   # girdle share under the deltoid's origin
        arm_w = g * Bt[:, 0] * (1 - root)
        W[:, col[S + "Shoulder"]] += g * Bt[:, 0] * root
        split = chain_split(np.clip(t_up / up.len, 0, 1), CHAINS["Arm"])
        for k, (b, _) in enumerate(CHAINS["Arm"]):
            W[:, col[S + b]] += arm_w * split[:, k]
        split = chain_split(np.clip(t_fo / fo.len, 0, 1), CHAINS["ForeArm"])
        for k, (b, _) in enumerate(CHAINS["ForeArm"]):
            W[:, col[S + b]] += g * Bt[:, 1] * split[:, k]
        W[:, col[S + "Hand"]] += g * Bt[:, 2]

        g = G[:, gi["leg" + S]]
        th_, t_th = segs[S]["th"]
        sh_, t_sh = segs[S]["sh"]
        an = f(L["ankle"])
        sl = np.where(t_th < th_.len, t_th / th_.len, 1 + t_sh / sh_.len)
        Bl = band_split(sl, [1.0], [0.045 / th_.len])        # UpLeg | Leg (knee band +-4.5 cm)
        # foot: by height above the floor (ankle band) and depth (toe joint band)
        footness = 1 - smoothstep(an[2] - 0.03, an[2] + 0.03, z)
        toe_y = L["toe"][1]
        toeness = 1 - smoothstep(toe_y - 0.012, toe_y + 0.018, V[:, 1])
        W[:, col[S + "UpLeg"]] += g * Bl[:, 0] * (1 - footness)
        W[:, col[S + "Leg"]] += g * Bl[:, 1] * (1 - footness)
        W[:, col[S + "Foot"]] += g * footness * (1 - toeness)
        W[:, col[S + "ToeBase"]] += g * footness * toeness

    W /= np.maximum(W.sum(1, keepdims=True), 1e-9)
    # ---------------------------------------------------------- smoothing + 4 influences
    for _ in range(SMOOTH_ITERS):
        W = 0.5 * W + 0.5 * (P @ W)
    order = np.argsort(-W, axis=1)[:, :4]
    w4 = np.take_along_axis(W, order, 1)
    w4[w4 < 0.01] = 0
    w4 /= w4.sum(1, keepdims=True)
    if verbose:
        dom = np.bincount(order[:, 0], minlength=nb)
        print(f"[skin] done in {time.time() - t0:.1f}s; vertices per dominant bone:",
              {BONES[i]: int(c) for i, c in enumerate(dom) if c})
        print(f"[skin] {100 * (w4[:, 0] < 0.95).mean():.0f}% of vertices blend two or more bones")
    return order.astype(np.int16), w4.astype(np.float32), G, names


def palette(nb):
    rng = np.random.default_rng(3)
    return rng.integers(60, 255, size=(nb, 3))


def main():
    argv = sys.argv[1:]
    mesh = argv[argv.index("--mesh") + 1] if "--mesh" in argv else C.p("body.npz")
    out = argv[argv.index("--out") + 1] if "--out" in argv else C.p("weights_full.npz")
    d = np.load(mesh)
    V, F = d["V"], d["F"]
    L = load_landmarks()
    ref = np.load(C.p("body.npz"))["V"]
    idx, w, G, names = compute(V, F, L, ref=ref)
    np.savez_compressed(out, idx=idx, w=w, bones=np.array(BONES))
    print("[skin] wrote", out)
    # LODs get the full-resolution weights of their nearest full-resolution vertex
    from scipy.spatial import cKDTree
    tree = cKDTree(V)
    for lod in ("high", "mobile"):
        f = C.p(f"lod_{lod}.npz")
        if os.path.exists(f):
            lv = np.load(f)["V"]
            _, nn = tree.query(lv, workers=-1)
            np.savez_compressed(C.p(f"weights_{lod}.npz"), idx=idx[nn], w=w[nn], bones=np.array(BONES))
            print(f"[skin] transferred to {lod} ({len(lv)} verts)")
    if "--png" in argv:
        from preview import render, sheet
        pal = palette(len(BONES))
        colors = (pal[idx] * w[..., None]).sum(1)
        gpal = np.array([[200, 200, 200], [230, 80, 70], [70, 120, 230], [90, 200, 90], [220, 200, 60]])
        gcol = G @ gpal[: G.shape[1]]
        ims = [render(V, F, v, res=650, colors=colors) for v in ("front", "back", "left")]
        ims += [render(V, F, v, res=650, colors=gcol) for v in ("front", "back", "left")]
        ims += [render(V, F, v, res=650, colors=gcol, center=np.array([0.2, 0.03, 1.3]), scale=0.45) for v in ("front", "back", "q")]
        sheet(ims, 3, C.p("weights.png"))


if __name__ == "__main__":
    main()
