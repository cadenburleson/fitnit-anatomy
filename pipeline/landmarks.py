"""Stage 3: joint centres measured from the surface itself.

    python3 pipeline/landmarks.py

Reads build/body/body.npz, writes build/body/landmarks.json (+ landmarks.png to check by eye).

There is no bone geometry, so joints come from cross-sections and surface landmarks of this mesh:
  * limb centre lines are the midpoints of slices taken across the limb;
  * the knee is the narrowest frontal width between thigh and calf, the wrist the narrowest slice of the
    distal forearm, the ankle sits between the malleoli just above the foot's flare;
  * the hip centre is placed above the crotch and inside the thigh's top slice, the glenohumeral centre
    under the deltoid cap on the upper-arm axis;
  * spine joints sit at standard fractions of the hip-to-C7 span, at a fixed depth in front of the back.
Only proportions from general anatomy are used as priors; nothing is read from another model. Left and
right are measured separately and averaged into one symmetric skeleton (+X = the model's left).
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import common as C

d = np.load(C.p("body.npz"))
V0, F = d["V"], d["F"]
H = float(np.ptp(V0[:, 2]))


def band(V, axis, at, w):
    return V[np.abs(V[:, axis] - at) < w]


def smooth(a, k=3):
    if len(a) < 2 * k + 1:
        return a
    ker = np.ones(2 * k + 1) / (2 * k + 1)
    pad = np.pad(a, k, mode="edge")
    return np.convolve(pad, ker, mode="valid")


def side(V):
    """Landmarks of the left side (x > 0) of V. Call with a mirrored copy for the right side."""
    L = {}
    z = V[:, 2]
    # ---------------------------------------------------------------- legs
    legs = V[(V[:, 0] > 0.0) & (V[:, 0] < 0.3) & (z < 1.05)]
    # crotch: lowest height at which the two thighs' inner surfaces close the gap across the midline
    crotch = None
    for zz in np.arange(0.40 * H, 0.60 * H, 0.002):
        s = V[(np.abs(z - zz) < 0.0015) & (np.abs(V[:, 0]) < 0.06)]
        xs = np.sort(s[:, 0])
        i = np.searchsorted(xs, 0.0)
        if 0 < i < len(xs) and xs[i] - xs[i - 1] < 0.003:
            crotch = float(zz)
            break
    L["crotch_z"] = crotch
    # knee: narrowest frontal (x) width of the leg between 0.24H and 0.34H
    zs = np.arange(0.24 * H, 0.34 * H, 0.004)
    widths = np.array([np.ptp(band(legs, 2, zz, 0.003)[:, 0]) for zz in zs])
    kz = float(zs[np.argmin(smooth(widths, 2))])
    s = band(legs, 2, kz, 0.004)
    L["knee"] = np.array([0.5 * (s[:, 0].min() + s[:, 0].max()), s[:, 1].min() + 0.55 * np.ptp(s[:, 1]), kz])
    # ankle: talus centre ~0.048 H above the floor; x/y from the slice just above the malleoli
    az = 0.048 * H
    s = band(legs, 2, az + 0.035, 0.004)
    L["ankle"] = np.array([0.5 * (s[:, 0].min() + s[:, 0].max()), s[:, 1].min() + 0.45 * np.ptp(s[:, 1]), az])
    # hip: ~0.055 H above the crotch, inside the top of the thigh
    hz = crotch + 0.055 * H
    s = band(legs[legs[:, 0] > 0.03], 2, crotch - 0.03, 0.004)
    hx = 0.5 * (s[:, 0].min() + s[:, 0].max()) - 0.006
    s2 = band(legs[(legs[:, 0] > 0.04) & (legs[:, 0] < 0.2)], 2, hz, 0.004)
    L["hip"] = np.array([hx, s2[:, 1].min() + 0.42 * np.ptp(s2[:, 1]), hz])
    # foot
    foot = legs[(legs[:, 2] < 0.035) & (np.abs(legs[:, 0] - L["ankle"][0]) < 0.08)]
    heel_y = foot[:, 1].max()
    tip = foot[np.argmin(foot[:, 1])]
    L["heel"] = np.array([L["ankle"][0], heel_y, 0.0])
    L["toe_tip"] = np.array([tip[0], tip[1], 0.022])
    L["toe"] = L["heel"] + 0.73 * (L["toe_tip"] - L["heel"])
    L["toe"][2] = 0.024
    L["floor"] = float(V[:, 2].min())

    # ---------------------------------------------------------------- arm
    armpts = V[(V[:, 0] > 0.24) & (z > 0.6 * H)]
    c = armpts.mean(0)
    ax = np.linalg.svd(armpts[armpts[:, 0] < 0.42] - armpts[armpts[:, 0] < 0.42].mean(0), full_matrices=False)[2][0]
    if ax[0] < 0:
        ax = -ax                               # shoulder -> hand
    # shoulder top: highest surface above the shoulder joint region
    cap = V[(V[:, 0] > 0.15) & (V[:, 0] < 0.21) & (z > 0.75 * H) & (z < 0.88 * H)]
    top = float(cap[:, 2].max())
    # glenohumeral centre: under the deltoid cap, 0.02 H in from its lateral surface and 0.015 H below its top,
    # in the middle of the cap's front-back depth
    tz = top - 0.015 * H
    lat = V[(np.abs(V[:, 2] - tz) < 0.004) & (V[:, 0] > 0.1)]
    gx = float(lat[:, 0].max()) - 0.02 * H
    capz = V[(np.abs(V[:, 0] - gx) < 0.01) & (z > 0.75 * H) & (z < 0.88 * H)]
    tz = float(capz[:, 2].max()) - 0.015 * H
    sl = V[(np.abs(V[:, 2] - tz) < 0.004) & (V[:, 0] > gx - 0.005)]
    gh = np.array([gx, 0.5 * (sl[:, 1].min() + sl[:, 1].max()), tz])
    base = armpts[armpts[:, 0] < 0.42].mean(0)
    L["shoulder"] = gh
    # arm slices perpendicular to the axis, from the shoulder to the finger tips
    arm = V[(V[:, 0] > 0.12) & (z > 0.4 * H)]
    rel = arm - gh
    t = rel @ ax
    radial = rel - np.outer(t, ax)
    arm, t, radial = arm[t > 0], t[t > 0], radial[t > 0]
    rad = np.linalg.norm(radial, axis=1)
    keep = rad < 0.09                          # drop torso points that fall inside the slab near the armpit
    arm, t, radial = arm[keep], t[keep], radial[keep]
    tip_t = float(t.max())
    ts = np.arange(0.05, tip_t, 0.005)
    width, cent = [], []
    for tt in ts:
        m = np.abs(t - tt) < 0.004
        if m.sum() < 8:
            width.append(np.nan); cent.append(np.full(3, np.nan)); continue
        r = radial[m]
        # extent across the slice (max distance between points ~ diameter)
        width.append(float(np.linalg.norm(r - r.mean(0), axis=1).max() * 2))
        lo, hi = arm[m].min(0), arm[m].max(0)
        cent.append(0.5 * (lo + hi))
    width = np.array(width)
    cent = np.array(cent)
    # wrist: narrowest slice in the distal forearm, between 0.55 and 0.8 of the shoulder->finger-tip span
    sel = (ts > 0.55 * tip_t) & (ts < 0.8 * tip_t)
    wi = np.nanargmin(np.where(sel, smooth(np.nan_to_num(width, nan=9), 2), 9))
    L["wrist"] = gh + ax * ts[wi] + 0 * cent[wi]
    wslice = cent[wi]
    L["wrist"] = wslice if np.all(np.isfinite(wslice)) else L["wrist"]
    # elbow: humerus : radius ~ 0.186 : 0.146 of stature, so 56% of the way from the joint to the wrist
    e_t = 0.56 * ts[wi]
    ei = int(np.argmin(np.abs(ts - e_t)))
    L["elbow"] = cent[ei] if np.all(np.isfinite(cent[ei])) else gh + ax * e_t
    L["arm_t"] = {"wrist": float(ts[wi]), "tip": tip_t}

    # ---------------------------------------------------------------- hand (approximate; hands get replaced)
    hand = V[((V - L["wrist"]) @ ax > 0.0) & (V[:, 0] > 0.2) & (z > 0.3 * H)]
    hc = hand.mean(0)
    U, S, Wt = np.linalg.svd(hand - hc, full_matrices=False)
    hax = Wt[0] if Wt[0] @ ax > 0 else -Wt[0]
    across = Wt[1] - (Wt[1] @ hax) * hax
    across /= np.linalg.norm(across)
    lateral = np.array([np.cos(np.radians(45)), 0, np.sin(np.radians(45))])
    if across @ lateral < 0:
        across = -across                        # pinky -> index points to the thumb side
    normal = np.cross(hax, across)
    normal /= np.linalg.norm(normal)
    if normal[1] < 0:
        normal = -normal                        # dorsum faces back (palms forward)
    ht = (hand - L["wrist"]) @ hax
    tip_len = float(np.quantile(ht, 0.998))
    L["mcp"] = L["wrist"] + hax * 0.45 * tip_len
    L["mcp_row"] = L["mcp"]
    L["pip_row"] = L["wrist"] + hax * 0.66 * tip_len
    L["dip_row"] = L["wrist"] + hax * 0.83 * tip_len
    L["tip_row"] = L["wrist"] + hax * 0.98 * tip_len
    L["finger_tip"] = L["tip_row"]
    L["knuckle_axis"] = across
    L["hand_normal"] = normal
    thumb_c = hand[(ht > 0.12 * tip_len) & (ht < 0.6 * tip_len)]
    tt = thumb_c[np.argmax((thumb_c - L["wrist"]) @ across)]
    L["cmc1"] = L["wrist"] + hax * 0.12 * tip_len + across * 0.015 - normal * 0.008
    L["tip1"] = tt
    L["mcp1"] = L["cmc1"] + 0.45 * (tt - L["cmc1"])
    L["ip1"] = L["cmc1"] + 0.75 * (tt - L["cmc1"])
    return L


def trunk(V, Lm):
    L = {}
    z = V[:, 2]
    midline = V[np.abs(V[:, 0]) < 0.012]
    # jugular notch: where the front midline steps back fastest between chest and neck
    zs = np.arange(0.77 * H, 0.86 * H, 0.004)
    front = np.array([band(midline, 2, zz, 0.004)[:, 1].min() for zz in zs])
    dfront = np.gradient(smooth(front, 2), zs)
    jz = float(zs[np.argmax(dfront)])
    jf = float(band(midline, 2, jz, 0.004)[:, 1].min())
    s = band(V[np.abs(V[:, 0] - 0.022) < 0.006], 2, jz, 0.004)
    L["sc"] = np.array([0.022, s[:, 1].min() + 0.016, jz])
    # chin: underside of the jaw, where the front midline steps forward fastest going up from the neck
    zc = np.arange(0.84 * H, 0.91 * H, 0.003)
    fr = np.array([band(midline, 2, zz, 0.003)[:, 1].min() for zz in zc])
    chin = float(zc[np.argmin(np.gradient(smooth(fr, 2), zc))])
    hip_z = Lm["hip"][2]
    # C7/T1 sits ~0.02 H above the jugular notch
    c7z = jz + 0.02 * H
    span = c7z - hip_z
    f = span / 0.54

    def back_y(zz):
        s = band(V[np.abs(V[:, 0]) < 0.06], 2, zz, 0.004)
        return float(s[:, 1].max())

    def neck_mid(zz, k=0.5):
        s = band(midline, 2, zz, 0.004)
        return float(s[:, 1].min() + k * np.ptp(s[:, 1]))

    L["l5s1"] = np.array([0, back_y(hip_z + 0.11 * f) - 0.075, hip_z + 0.11 * f])
    L["l3l4"] = np.array([0, back_y(hip_z + 0.18 * f) - 0.075, hip_z + 0.18 * f])
    L["t12l1"] = np.array([0, back_y(hip_z + 0.28 * f) - 0.072, hip_z + 0.28 * f])
    L["c7t1"] = np.array([0, neck_mid(c7z, 0.55), c7z])
    c2z = chin + 0.014 * H
    L["c2c3"] = np.array([0, neck_mid(chin - 0.02 * H, 0.52), c2z])
    L["head_top"] = np.array([0, L["c2c3"][1], float(z.max())])
    hipc = Lm["hip"].copy()
    hipc[0] = 0
    L["pelvis"] = (hipc + L["l5s1"]) / 2
    L["jugular_z"] = jz
    L["chin_z"] = chin
    return L


def main():
    left = side(V0)
    mirrored = V0 * np.array([-1, 1, 1])
    right = side(mirrored)
    L = {}
    for k, v in left.items():
        if isinstance(v, np.ndarray) and v.shape == (3,):
            L[k] = 0.5 * (v + right[k])
        elif isinstance(v, float):
            L[k] = 0.5 * (v + right[k])
        else:
            L[k] = v
    for k in ("knuckle_axis", "hand_normal"):
        L[k] = L[k] / np.linalg.norm(L[k])
    L.update(trunk(V0, L))
    asym = {k: round(float(np.linalg.norm(left[k] - right[k])), 4) for k in ("hip", "knee", "ankle", "shoulder", "elbow", "wrist")}
    print("[landmarks] left/right disagreement (m):", asym)
    out = {k: (v.round(5).tolist() if isinstance(v, np.ndarray) else v) for k, v in L.items()}
    out["asymmetry"] = asym
    with open(C.p("landmarks.json"), "w") as f:
        json.dump(out, f, indent=1)
    for k in ("hip", "knee", "ankle", "toe", "shoulder", "elbow", "wrist", "mcp", "sc", "pelvis", "l5s1", "l3l4", "t12l1", "c7t1", "c2c3", "head_top"):
        print(f"  {k:9s}", np.round(L[k], 3))
    print("  arm: upper", round(float(np.linalg.norm(L["elbow"] - L["shoulder"])), 3), "fore", round(float(np.linalg.norm(L["wrist"] - L["elbow"])), 3),
          " leg: thigh", round(float(np.linalg.norm(L["knee"] - L["hip"])), 3), "shank", round(float(np.linalg.norm(L["ankle"] - L["knee"])), 3))
    # check image
    try:
        from preview import render, sheet
        mir = lambda p: np.array([-p[0], p[1], p[2]])
        pts = [L[k] for k in ("hip", "knee", "ankle", "toe", "toe_tip", "heel", "shoulder", "elbow", "wrist", "mcp", "pip_row", "tip_row", "cmc1", "mcp1", "tip1", "sc")]
        pts += [mir(p) for p in pts]
        pts += [L[k] for k in ("pelvis", "l5s1", "l3l4", "t12l1", "c7t1", "c2c3", "head_top")]
        segs = []
        chain = [("pelvis", "l5s1"), ("l5s1", "l3l4"), ("l3l4", "t12l1"), ("t12l1", "c7t1"), ("c7t1", "c2c3"), ("c2c3", "head_top")]
        lchain = [("hip", "knee"), ("knee", "ankle"), ("ankle", "toe"), ("toe", "toe_tip"), ("sc", "shoulder"), ("shoulder", "elbow"), ("elbow", "wrist"), ("wrist", "mcp"), ("mcp", "tip_row"), ("cmc1", "tip1")]
        for a, b in chain:
            segs.append((L[a], L[b], (80, 220, 255)))
        for a, b in lchain:
            segs.append((L[a], L[b], (255, 230, 60)))
            segs.append((mir(L[a]), mir(L[b]), (255, 230, 60)))
        mk = [(p, (40, 255, 120)) for p in pts]
        ims = [render(V0, F, v, res=700, markers=mk, segs=segs) for v in ("front", "left", "back")]
        ims.append(render(V0, F, "front", res=700, center=np.array([0.3, 0, 1.2]), scale=0.6, markers=mk, segs=segs))
        ims.append(render(V0, F, "left", res=700, center=np.array([0, 0, 1.25]), scale=0.7, markers=mk, segs=segs))
        ims.append(render(V0, F, "front", res=700, center=np.array([0.1, 0, 0.5]), scale=1.0, markers=mk, segs=segs))
        sheet(ims, 3, C.p("landmarks.png"))
    except Exception as e:  # the picture is a convenience, never a failure
        print("[landmarks] no check image:", e)


main()
