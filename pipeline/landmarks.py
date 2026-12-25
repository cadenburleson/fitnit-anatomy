"""Joint centres, measured on the real bones (femoral and humeral head sphere fits, condyles, vertebral bodies).

    python3 pipeline/landmarks.py        needs numpy

Reads source/bodyparts3d/anatomy.npz, writes build/body/landmarks.json (left side; rig.py mirrors it).
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

A = np.load(C.SOURCE)
BONES = {k.split("/")[1]: k for k in A.files if k.startswith("b/") and k.endswith("#v")}
V = lambda name: A[BONES[name]].astype(float)
unit = lambda a: a / np.linalg.norm(a)


def sphere_fit(p):
    s = np.linalg.lstsq(np.c_[2 * p, np.ones(len(p))], (p ** 2).sum(1), rcond=None)[0]
    return s[:3]


def vbody(name):
    """Centroid of a vertebral body (its front 28 mm)."""
    v = V(name); v = v[np.abs(v[:, 0]) < 0.02]
    c = v[v[:, 1] < v[:, 1].min() + 0.028].mean(0); c[0] = 0
    return c


def main():
    L = {}
    fem = V("Femur.l")
    L["hip"] = sphere_fit(fem[(fem[:, 0] < fem[:, 0].min() + 0.042) & (fem[:, 2] > fem[:, 2].max() - 0.055)])
    L["knee"] = fem[fem[:, 2] < fem[:, 2].min() + 0.04].mean(0)
    tal = V("Talus.l")
    L["ankle"] = np.array([tal[:, 0].mean(), tal[:, 1].mean(), tal[:, 2].min() + 0.7 * np.ptp(tal[:, 2])])
    mts = [V(f"{n} metatarsal bone.l") for n in ("First", "Second", "Third", "Fourth", "Fifth")]
    L["toe"] = np.vstack([m[m[:, 1] < m[:, 1].min() + 0.012] for m in mts]).mean(0)
    toes = np.vstack([V(n) for n in BONES if n.startswith("Distal phalanx of") and n.endswith("of foot.l")])
    L["toe_tip"] = np.array([L["toe"][0], toes[:, 1].min(), toes[:, 2].mean()])
    heel = V("Calcaneus.l"); L["floor"] = 0.0
    L["heel"] = np.array([L["ankle"][0], heel[:, 1].max(), 0.0])

    hum = V("Humerus.l"); top = hum[hum[:, 2] > hum[:, 2].max() - 0.04]
    L["shoulder"] = sphere_fit(top[top[:, 0] < np.median(top[:, 0]) + 0.01])
    L["elbow"] = hum[hum[:, 2] < hum[:, 2].min() + 0.022].mean(0)
    carp = np.vstack([V(n + ".l") for n in ("Lunate", "Scaphoid", "Triquetral", "Capitate")])
    ru = np.vstack([V("Radius.l"), V("Ulna.l")])
    L["wrist"] = (ru[ru[:, 2] < ru[:, 2].min() + 0.008].mean(0) + carp.mean(0)) / 2

    def ends(name):
        v = V(name); c = v.mean(0); t = (v - c) @ np.linalg.svd(v - c, full_matrices=False)[2][0]
        a, b = v[t < np.quantile(t, .12)].mean(0), v[t > np.quantile(t, .88)].mean(0)
        return (a, b) if np.linalg.norm(a - L["wrist"]) < np.linalg.norm(b - L["wrist"]) else (b, a)

    L["mcp"] = ends("Third metacarpal bone.l")[1]
    order = ("second", "third", "fourth", "fifth")
    rows = {k: [ends(f"{k} phalanx of {n} finger of hand.l") for n in order] for k in ("Proximal", "Middle", "Distal")}
    for key, k, e in (("mcp_row", "Proximal", 0), ("pip_row", "Middle", 0), ("dip_row", "Distal", 0), ("tip_row", "Distal", 1)):
        L[key] = np.mean([r[e] for r in rows[k]], 0)
    L["finger_tip"] = rows["Distal"][1][1]
    L["knuckle_axis"] = rows["Proximal"][0][0] - rows["Proximal"][3][0]            # little finger -> index
    # back of the hand: across the knuckles x along the fingers, signed away from the thumb's side of the palm
    n = unit(np.cross(L["knuckle_axis"], L["mcp_row"] - L["wrist"]))
    palm = V("Pisiform.l").mean(0) - V("Triquetral.l").mean(0)                      # the pisiform sits on the palm side
    L["hand_normal"] = n if n @ palm < 0 else -n
    L["cmc1"], L["mcp1"] = ends("First metacarpal bone.l")
    L["ip1"] = ends("Proximal phalanx of first finger of hand.l")[1]
    L["tip1"] = ends("Distal phalanx of first finger of hand.l")[1]
    cl = V("Clavicle.l"); L["sc"] = cl[cl[:, 0] < cl[:, 0].min() + 0.012].mean(0)

    sac = V("Sacrum"); s1 = sac[sac[:, 2] > sac[:, 2].max() - 0.02]
    s1 = s1[s1[:, 1] < s1[:, 1].min() + 0.03].mean(0); s1[0] = 0
    mid = lambda a, b: (vbody(a) + vbody(b)) / 2
    L["l5s1"] = (vbody("Vertebra L5") + s1) / 2
    L["l3l4"], L["t12l1"] = mid("Vertebra L3", "Vertebra L4"), mid("Vertebra T12", "Vertebra L1")
    L["c7t1"], L["c2c3"] = mid("Vertebra C7", "Vertebra T1"), mid("Axis (C2)", "Vertebra C3")
    L["head_top"] = np.array([0, L["c2c3"][1], V("Parietal bone.l")[:, 2].max()])
    hipc = L["hip"].copy(); hipc[0] = 0
    L["pelvis"] = (hipc + L["l5s1"]) / 2
    with open(C.p("landmarks.json"), "w") as f:
        json.dump({k: ([round(float(x), 5) for x in v] if isinstance(v, np.ndarray) else v) for k, v in L.items()}, f, indent=1)
    for k, v in L.items():
        print(f"[landmarks] {k:12s}", np.round(v, 3))


main()
