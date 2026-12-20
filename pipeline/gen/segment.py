"""Split a generated écorché surface into muscles, growing each muscle from seed points until it meets a groove.

    blender -b -P pipeline/gen/segment.py -- <dir with body.npz + view_*.json> [--render]

Seeds are written per muscle as pixel positions on the gridded views from prep.py (model's left side only;
the right side is mirrored). Each seed is ray-cast onto the surface. Grooves are found as places that sit
below a heavily smoothed copy of the surface (a band-pass, so the fine fibre striations don't count), and
region growing pays a high price to cross them, so boundaries settle into the grooves between muscles.

Writes <dir>/labels.npz (per-vertex label index + names) and, with --render, seg_<view>.png.
"""
import sys
import json
import heapq
import colorsys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

argv = sys.argv[sys.argv.index("--") + 1:]
D = argv[0]
RENDER = "--render" in argv

# (view, u, v) on the 1200 px gridded torso views. Model's LEFT side only.
SEEDS = {
    "pectoralis_major_clavicular": [("front", 655, 365), ("front", 705, 372), ("front", 755, 388)],
    "pectoralis_major_sternocostal": [("front", 640, 430), ("front", 690, 455), ("front", 745, 445), ("front", 660, 490)],
    "deltoid_anterior": [("front", 805, 365), ("left", 655, 385), ("left", 668, 430)],
    "deltoid_lateral": [("left", 722, 360), ("left", 730, 410), ("left", 726, 455)],
    "deltoid_posterior": [("left", 785, 385), ("back", 345, 390), ("back", 370, 420)],
    "sternocleidomastoid": [("front", 662, 205), ("front", 642, 248), ("front", 622, 292)],
    "trapezius_upper": [("back", 540, 250), ("back", 500, 290), ("back", 450, 315), ("front", 700, 295)],
    "trapezius_middle": [("back", 535, 395), ("back", 505, 375)],
    "trapezius_lower": [("back", 566, 510), ("back", 575, 585)],
    "infraspinatus": [("back", 462, 450), ("back", 482, 475)],
    "teres_major": [("back", 425, 507)],
    "latissimus_dorsi": [("back", 440, 560), ("back", 455, 625), ("back", 482, 690)],
    "longissimus_thoracis": [("back", 572, 700), ("back", 576, 760)],
    "serratus_anterior": [("front", 778, 548), ("left", 612, 560), ("left", 628, 598)],
    "rectus_abdominis": [("front", 640, 565), ("front", 645, 640), ("front", 645, 720), ("front", 640, 800), ("front", 632, 862)],
    "external_oblique": [("front", 735, 650), ("front", 752, 720), ("front", 732, 792), ("left", 560, 700)],
    "gluteus_medius": [("back", 440, 812), ("back", 418, 790)],
    "gluteus_maximus": [("back", 480, 880), ("back", 520, 925), ("back", 540, 962)],
    # ---- head and neck
    "epicranial_aponeurosis": [("head_front", 600, 160), ("head_left", 950, 230), ("back", 560, 60)],
    "frontalis": [("head_front", 660, 250), ("head_front", 720, 320)],
    "temporalis": [("head_left", 780, 300), ("head_left", 870, 335)],
    "orbicularis_oculi": [("head_front", 705, 505), ("head_front", 745, 470)],
    "zygomaticus_major": [("head_front", 722, 612)],
    "orbicularis_oris": [("head_front", 655, 662)],
    "masseter": [("head_left", 680, 645), ("head_left", 700, 700)],
    "sternohyoid": [("head_front", 618, 900)],
    "splenius_capitis": [("head_left", 905, 760)],
    "levator_scapulae": [("head_left", 885, 880)],
    "scalenus_medius": [("head_left", 822, 935)],
    "~face": [("head_front", 600, 540), ("head_front", 690, 455), ("head_front", 600, 690)],
    "~ear": [("head_left", 830, 520)],
    # ---- upper arm
    "biceps_brachii_long_head": [("uarm_front", 560, 690), ("uarm_front", 610, 820), ("uarm_top", 760, 800)],
    "biceps_brachii_short_head": [("uarm_front", 430, 680), ("uarm_front", 500, 820)],
    "brachialis": [("uarm_top", 850, 1000)],
    "triceps_brachii_long_head": [("uarm_back", 790, 640), ("uarm_back", 740, 800)],
    "triceps_brachii_lateral_head": [("uarm_back", 650, 620), ("uarm_back", 600, 760), ("uarm_top", 965, 760), ("uarm_top", 980, 880)],
    # ---- forearm (front = flexor side, palm forward)
    "brachioradialis": [("farm_front", 500, 330), ("farm_front", 560, 450), ("farm_front", 615, 590), ("farm_top", 812, 420), ("farm_top", 815, 560)],
    "pronator_teres": [("farm_front", 430, 420), ("farm_front", 470, 480)],
    "flexor_carpi_radialis": [("farm_front", 495, 620), ("farm_front", 570, 760)],
    "palmaris_longus": [("farm_front", 345, 480), ("farm_front", 430, 610), ("farm_front", 520, 760)],
    "flexor_carpi_ulnaris": [("farm_front", 290, 470), ("farm_front", 370, 610), ("farm_front", 460, 760)],
    "extensor_carpi_radialis_longus": [("farm_back", 640, 420), ("farm_back", 610, 500)],
    "extensor_carpi_radialis_brevis": [("farm_back", 690, 520), ("farm_back", 570, 700)],
    "extensor_digitorum": [("farm_back", 765, 540), ("farm_back", 655, 710), ("farm_back", 560, 850)],
    "extensor_carpi_ulnaris": [("farm_back", 850, 520), ("farm_back", 745, 705), ("farm_back", 640, 850)],
    "abductor_pollicis_longus": [("farm_back", 490, 800)],
    # ---- hand
    "abductor_pollicis_brevis": [("hand_front", 600, 330)],
    "abductor_digiti_minimi_hand": [("hand_front", 360, 420), ("hand_front", 390, 520)],
    "~palm": [("hand_front", 490, 480)],
    "~fingers": [("hand_front", 480, 800), ("hand_front", 640, 880), ("hand_front", 760, 850), ("hand_front", 830, 750), ("hand_front", 860, 390)],
    "~hand_dorsum": [("hand_back", 600, 500), ("hand_back", 650, 650)],
    # ---- hip and thigh
    "tensor_fasciae_latae": [("thigh_outer", 640, 150), ("thigh_outer", 660, 230), ("thigh_front", 760, 120)],
    "iliotibial_tract": [("thigh_outer", 725, 450), ("thigh_outer", 735, 700), ("thigh_outer", 742, 880)],
    "rectus_femoris": [("thigh_front", 640, 350), ("thigh_front", 630, 550), ("thigh_front", 620, 720)],
    "vastus_lateralis": [("thigh_front", 745, 450), ("thigh_front", 730, 650), ("thigh_outer", 600, 550), ("thigh_outer", 640, 750)],
    "vastus_medialis": [("thigh_front", 560, 800), ("thigh_front", 575, 720)],
    "sartorius": [("thigh_front", 600, 200), ("thigh_front", 555, 380), ("thigh_inner", 600, 520), ("thigh_inner", 540, 720)],
    "adductor_longus": [("thigh_front", 525, 240), ("thigh_inner", 560, 420)],
    "pectineus": [("thigh_front", 532, 150)],
    "gracilis": [("thigh_inner", 430, 700), ("thigh_inner", 420, 850)],
    "adductor_magnus": [("thigh_inner", 380, 500), ("thigh_back", 720, 470)],
    "biceps_femoris_long_head": [("thigh_back", 500, 550), ("thigh_back", 490, 720), ("thigh_outer", 830, 650), ("thigh_outer", 800, 800)],
    "semitendinosus": [("thigh_back", 620, 560), ("thigh_back", 630, 720)],
    "semimembranosus": [("thigh_back", 700, 700), ("thigh_back", 690, 830), ("thigh_inner", 330, 700)],
    "~knee": [("thigh_front", 620, 930)],
    # ---- lower leg and foot
    "gastrocnemius_lateral_head": [("shank_back", 440, 380), ("shank_back", 450, 450), ("shank_outer", 880, 350)],
    "gastrocnemius_medial_head": [("shank_back", 580, 400), ("shank_back", 590, 470), ("shank_front", 575, 400)],
    "soleus": [("shank_back", 430, 620), ("shank_back", 555, 640), ("shank_outer", 850, 650)],
    "calcaneal_tendon": [("shank_back", 500, 850), ("shank_back", 500, 950)],
    "tibialis_anterior": [("shank_front", 720, 300), ("shank_front", 710, 500), ("shank_front", 700, 700)],
    "extensor_digitorum_longus": [("shank_front", 780, 450), ("shank_front", 765, 650), ("shank_outer", 722, 560)],
    "fibularis_longus": [("shank_outer", 760, 300), ("shank_outer", 770, 500)],
    "fibularis_brevis": [("shank_outer", 800, 750)],
    "extensor_digitorum_brevis": [("foot_top", 850, 420)],
    "abductor_hallucis": [("leg_inner", 560, 1135)],
    "~tibia": [("shank_front", 640, 450), ("shank_front", 645, 650)],
    "~foot": [("foot_top", 720, 500), ("foot_top", 660, 840), ("foot_top", 800, 760)],
    "~pelvis_cover": [("front", 600, 960)],
}


def load():
    z = np.load(f"{D}/body.npz")
    return z["verts"].astype(np.float64), z["faces"].astype(np.int64)


def vertex_normals(V, F):
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    N = np.zeros_like(V)
    for k in range(3):
        np.add.at(N, F[:, k], fn)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)


def edges_of(F):
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    E.sort(1)
    return np.unique(E, axis=0)


def laplacian_smooth(V, E, iters, lam=0.6):
    n = len(V)
    deg = np.bincount(E.ravel(), minlength=n).astype(np.float64)[:, None]
    P = V.copy()
    for _ in range(iters):
        acc = np.zeros_like(P)
        np.add.at(acc, E[:, 0], P[E[:, 1]])
        np.add.at(acc, E[:, 1], P[E[:, 0]])
        P = P + lam * (acc / np.maximum(deg, 1) - P)
    return P


def groove_strength(V, F, E):
    """Depth below the smoothed surface, in metres (positive = groove). Band-pass: muscle-scale minus fibre-scale."""
    N = vertex_normals(V, F)
    coarse = laplacian_smooth(V, E, 120)
    fine = laplacian_smooth(V, E, 6)
    depth = ((coarse - fine) * N).sum(1)          # fine surface sitting below the coarse one = groove
    return depth


def seed_vertices(V, F, kd):
    bvh = BVHTree.FromPolygons([Vector(p) for p in V], F.tolist())
    out = {}
    for name, pts in SEEDS.items():
        idx = []
        for view, u, v in pts:
            m = json.load(open(f"{D}/view_{view}.json"))
            c, r, up, ray = (np.array(m[k], float) for k in ("centre", "right", "up", "ray"))
            p = c + r * (u / m["px"] - 0.5) * m["size"] + up * (0.5 - v / m["px"]) * m["size"]
            hit = bvh.ray_cast(Vector(p - ray * m.get("dist", 2.0)), Vector(ray), 10.0)
            if hit[0] is None:
                print(f"  seed miss: {name} {view} {u},{v}")
                continue
            idx.append(kd.find(hit[0])[1])
        out[name] = idx
    return out


def grow(V, E, cost_v, seeds):
    """Multi-source Dijkstra; edge cost = length * mean(cost of its two vertices)."""
    n = len(V)
    L = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1) * 0.5 * (cost_v[E[:, 0]] + cost_v[E[:, 1]])
    order = np.argsort(np.r_[E[:, 0], E[:, 1]], kind="stable")
    src = np.r_[E[:, 0], E[:, 1]][order]
    dst = np.r_[E[:, 1], E[:, 0]][order]
    w = np.r_[L, L][order]
    start = np.searchsorted(src, np.arange(n + 1))
    dist = np.full(n, np.inf)
    lab = np.full(n, -1, dtype=np.int32)
    heap = []
    for li, vs in enumerate(seeds):
        for v in vs:
            dist[v] = 0.0
            lab[v] = li
            heap.append((0.0, v, li))
    heapq.heapify(heap)
    dst_l, w_l, start_l = dst.tolist(), w.tolist(), start.tolist()
    dist_l = dist.tolist()
    lab_l = lab.tolist()
    while heap:
        d, v, li = heapq.heappop(heap)
        if d > dist_l[v]:
            continue
        for k in range(start_l[v], start_l[v + 1]):
            u = dst_l[k]
            nd = d + w_l[k]
            if nd < dist_l[u]:
                dist_l[u] = nd
                lab_l[u] = li
                heapq.heappush(heap, (nd, u, li))
    return np.array(lab_l, dtype=np.int32)


def clean(lab, E, iters=4):
    """Majority filter over each vertex's ring, to remove single-vertex speckle along boundaries."""
    n = len(lab)
    for _ in range(iters):
        nb_src = np.r_[E[:, 0], E[:, 1]]
        nb_lab = np.r_[lab[E[:, 1]], lab[E[:, 0]]]
        same = np.zeros(n)
        np.add.at(same, nb_src, (nb_lab == lab[nb_src]).astype(float))
        deg = np.bincount(nb_src, minlength=n)
        lonely = same < 0.34 * deg
        if not lonely.any():
            break
        # adopt the most common neighbour label
        idx = np.nonzero(lonely)[0]
        pick = {}
        for s, l in zip(nb_src, nb_lab):
            pass
        sel = np.isin(nb_src, idx)
        pairs = np.stack([nb_src[sel], nb_lab[sel]], 1)
        uniq, counts = np.unique(pairs, axis=0, return_counts=True)
        best = {}
        for (v, l), c in zip(uniq, counts):
            if c > best.get(v, (0, -1))[0]:
                best[v] = (c, l)
        for v, (c, l) in best.items():
            lab[v] = l
    return lab


def main():
    V, F = load()
    E = edges_of(F)
    print(f"[seg] {len(V)} verts, {len(E)} edges")
    depth = groove_strength(V, F, E)
    d0 = np.percentile(depth[depth > 0], 85)
    g = np.clip(depth / d0, 0, 3)
    cost = 1.0 + 60.0 * g ** 2
    print(f"[seg] groove scale d0 = {d0 * 1000:.2f} mm; {100 * (g > 1).mean():.1f}% of vertices count as groove")

    kd = KDTree(len(V))
    for i, p in enumerate(V):
        kd.insert(Vector(p), i)
    kd.balance()
    left = seed_vertices(V, F, kd)
    names, seeds = [], []
    for name, idx in left.items():
        if not idx:
            continue
        mirror = [kd.find(Vector((-V[i][0], V[i][1], V[i][2])))[1] for i in idx]
        if name.startswith("~"):
            names += [name + "_left", name + "_right"]
        else:
            names += [name + "_left", name + "_right"]
        seeds += [idx, mirror]
    lab = grow(V, E, cost, seeds)
    lab = clean(lab, E)
    np.savez_compressed(f"{D}/labels.npz", labels=lab, names=np.array(names), depth=depth.astype(np.float32))
    counts = np.bincount(lab, minlength=len(names))
    print("[seg] regions:", ", ".join(f"{n}:{c}" for n, c in zip(names, counts) if not n.startswith("~") and n.endswith("_left")))
    if RENDER:
        render(V, F, lab, names)


def render(V, F, lab, names):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    me = bpy.data.meshes.new("seg")
    me.from_pydata(V.tolist(), [], F.tolist())
    for p in me.polygons:
        p.use_smooth = True
    me.update()
    distinct = [(0.90, 0.30, 0.30), (0.95, 0.65, 0.20), (0.95, 0.90, 0.30), (0.45, 0.80, 0.35), (0.25, 0.75, 0.75),
                (0.30, 0.50, 0.95), (0.60, 0.40, 0.90), (0.90, 0.45, 0.75), (0.65, 0.35, 0.20), (0.15, 0.55, 0.40),
                (0.95, 0.80, 0.70), (0.55, 0.85, 0.95), (0.80, 0.95, 0.60), (0.50, 0.20, 0.50), (0.95, 0.55, 0.55),
                (0.30, 0.30, 0.65), (0.70, 0.70, 0.30), (0.20, 0.85, 0.55), (0.85, 0.25, 0.55), (0.45, 0.65, 0.85)]
    bases = []
    for n in names:
        b = n.rsplit("_", 1)[0]
        if not n.startswith("~") and b not in bases:
            bases.append(b)
    pal = [(0.32, 0.32, 0.34) if n.startswith("~") else distinct[bases.index(n.rsplit("_", 1)[0]) % len(distinct)] for n in names]
    col = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
    rgba = np.concatenate([np.array(pal)[lab], np.ones((len(V), 1))], 1)
    col.data.foreach_set("color", rgba.ravel())
    ob = bpy.data.objects.new("seg", me)
    scene.collection.objects.link(ob)
    scene.render.engine = "BLENDER_WORKBENCH"
    sh = scene.display.shading
    sh.light, sh.color_type, sh.show_cavity, sh.cavity_type = "STUDIO", "VERTEX", True, "BOTH"
    sh.cavity_valley_factor = 1.6
    scene.display.render_aa = "8"
    w = bpy.data.worlds.new("w")
    w.color = (0.03, 0.03, 0.03)
    scene.world = w
    scene.render.resolution_x = scene.render.resolution_y = 1000
    cd = bpy.data.cameras.new("cam")
    cd.type, cd.ortho_scale = "ORTHO", 1.0
    cam = bpy.data.objects.new("cam", cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    for name, d in (("front", (0, -1, 0)), ("back", (0, 1, 0)), ("left", (1, 0, 0)), ("q", (0.7, -0.7, 0.1))):
        d = Vector(d).normalized()
        cam.location = Vector((0, 0, 1.2)) + d * 5
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = f"{D}/seg_{name}.png"
        bpy.ops.render.render(write_still=True)
    print("[seg] rendered")


main()
