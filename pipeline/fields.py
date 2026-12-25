"""Fibre fields and body condition for every muscle (left side).

    python3 pipeline/fields.py [name filter]        needs numpy, scipy, trimesh, embreex

For each solid in build/body/refined.npz:
  u        harmonic field from origin (0) to insertion (1), re-parameterised to arc length: runs along the fibres
  v        distance across the fibres (metres), from a Poisson solve against the surface rotated gradient of u.
           Hidden faces carry almost no weight, so the unavoidable wrap-around lands where nobody sees it
  tendon   1 on tendon and aponeurosis: the thin stretches of the muscle, read off its local thickness
  belly    how much a point moves out when the muscle shortens (used by the viewer and the renders)
Then the body's condition: visible bellies grow part of the way toward the real skin surface (BUILD), so the figure
is athletic but still fits the person it was measured from. Writes build/body/fields.npz.
"""
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import scipy.sparse as sp
import trimesh
from scipy.sparse.csgraph import dijkstra
from scipy.sparse.linalg import spsolve, splu
from scipy.spatial import cKDTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = lambda *p: os.path.join(ROOT, "build", "body", *p)

# Fibre direction for muscles that are broader than they are long: the origin is the edge lying furthest back along
# the vector, the insertion the edge furthest forward (x = out to the side, y = backward, z = up). The third value is
# how deep those edges are, as a share of the extent. Everything else runs between its two most distant ends.
AXIS = {
    "pectoralis_major_clavicular": ((1, 0, -.55), .08, .06), "pectoralis_major_sternocostal": ((1, 0, .10), .07, .05),
    "pectoralis_major_abdominal": ((1, 0, .9), .10, .06), "pectoralis_minor": ((.7, .3, 1), .10, .06),
    "trapezius_upper": ((1, -.2, -.35), .08, .08), "trapezius_middle": ((1, 0, .05), .05, .10), "trapezius_lower": ((1, 0, .75), .07, .10),
    "deltoid_anterior": ((.55, .2, -1), .08, .06), "deltoid_lateral": ((.1, 0, -1), .08, .06), "deltoid_posterior": ((.8, -.3, -.9), .10, .06),
    "gluteus_maximus": ((.75, -.2, -.65), .08, .08), "gluteus_medius": ((.25, 0, -1), .10, .06), "gluteus_minimus": ((.3, 0, -1), .10, .06),
    "infraspinatus": ((1, -.3, .5), .10, .06), "subscapularis": ((1, -.3, .4), .10, .06), "rhomboid_major": ((1, 0, -.6), .06, .06),
    "rhomboid_minor": ((1, 0, -.6), .06, .06), "serratus_anterior": ((-.1, 1, .1), .10, .05),
    "serratus_posterior_superior": ((1, 0, -.6), .06, .06), "serratus_posterior_inferior": ((1, 0, .6), .06, .06),
    "external_oblique": ((-.75, -.35, -.75), .10, .08), "iliacus": ((-.3, -.3, -1), .12, .06), "adductor_magnus": ((.65, 0, -.8), .10, .08),
    "adductor_longus": ((.6, .1, -.8), .06, .06), "adductor_brevis": ((.7, .1, -.7), .08, .08), "pectineus": ((.7, .1, -.7), .08, .08),
    "quadratus_femoris": ((1, 0, 0), .08, .08), "obturator_internus": ((1, .3, 0), .10, .06), "obturator_externus": ((1, .4, 0), .10, .06),
    "pronator_quadratus": ((1, 0, 0), .08, .08), "popliteus": ((-.7, 0, -1), .08, .08), "vastus_lateralis": ((-.22, -.25, -1), .06, .05),
    "vastus_medialis": ((.10, -.25, -1), .06, .05), "vastus_intermedius": ((0, 0, -1), .05, .05), "diaphragm": ((0, 0, 1), .06, .10),
    "external_intercostals": ((0, 0, -1), .03, .03), "internal_intercostals": ((0, 0, -1), .03, .03), "iliotibial_tract": ((0, 0, -1), .04, .03),
    "tensor_fasciae_latae": ((0, 0, -1), .06, .06), "calcaneal_tendon": ((0, 0, -1), .04, .04), "soleus": ((0, 0, -1), .05, .04),
    "gastrocnemius_medial_head": ((0, 0, -1), .04, .04), "gastrocnemius_lateral_head": ((0, 0, -1), .04, .04), "mylohyoid": ((-1, 0, -.2), .08, .08),
    "transversus_abdominis": None, "adductor_pollicis": ((1, 0, 0), .10, .08), "brachialis": ((0, 0, -1), .06, .05),
    "supraspinatus": ((1, -.2, 0), .10, .06), "piriformis": ((1, .2, -.2), .08, .06),
    "triceps_brachii_lateral_head": ((0, 0, -1), .05, .05), "triceps_brachii_medial_head": ((0, 0, -1), .05, .05),
    "biceps_femoris_short_head": ((.2, 0, -1), .06, .05), "semispinalis": ((0, 0, 1), .05, .05), "multifidus": ((0, 0, 1), .03, .03)}
# how far visible bellies grow toward the skin: (share of the gap beyond 3 mm, most mm)
BUILD = {"deltoid": (.6, 4.0), "biceps_brachii": (.65, 6.5), "brachialis": (.4, 3), "triceps": (.6, 7.5), "pectoralis_major": (.6, 5.5), "trapezius": (.5, 4.5),
         "latissimus": (.5, 3), "teres_major": (.5, 5), "infraspinatus": (.5, 4), "rectus_femoris": (.55, 6), "vastus": (.55, 5.5), "sartorius": (.4, 2.5),
         "adductor": (.5, 5), "gracilis": (.4, 3.5), "biceps_femoris_long": (.55, 6), "semitend": (.55, 5.5), "semimem": (.5, 4.5), "gluteus_maximus": (.55, 8),
         "gluteus_medius": (.5, 5), "tensor_fasciae": (.5, 4), "gastrocnemius": (.6, 5), "soleus": (.4, 2.5), "tibialis_anterior": (.5, 3),
         "brachioradialis": (.5, 3), "extensor_carpi": (.45, 2.5), "extensor_digitorum_left": (.45, 2), "flexor_carpi": (.5, 3), "flexor_digitorum_superf": (.4, 2),
         "pronator_teres": (.4, 2), "palmaris": (.3, 1.5), "sternocleido": (.5, 3), "iliotibial": (.5, 2.2), "longissimus_thoracis": (.4, 3)}
CONNECTIVE = ("iliotibial_tract", "calcaneal_tendon", "linea_alba", "epicranial_aponeurosis")
NO_TENDON = ("orbicularis", "zygomat", "frontalis", "occipitalis", "procerus", "nasalis", "risorius", "depressor", "mentalis", "levator_lab", "buccinator",
             "diaphragm", "external_oblique", "intercostals", "interossei", "lumbricals", "platysma", "multifidus", "pyramidalis")
smooth = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((np.asarray(x, float) - a) / (b - a), 0, 1))


def cot_laplacian(v, f, w=None):
    n = len(v); I, J, W = [], [], []
    w = np.ones(len(f)) if w is None else w
    for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
        e1, e2 = v[f[:, a]] - v[f[:, c]], v[f[:, b]] - v[f[:, c]]
        cot = (e1 * e2).sum(1) / np.maximum(np.linalg.norm(np.cross(e1, e2), axis=1), 1e-12)
        cot = np.clip(cot, .02, 20) * .5 * w
        I += [f[:, a], f[:, b]]; J += [f[:, b], f[:, a]]; W += [cot, cot]
    A = sp.coo_matrix((np.concatenate(W), (np.concatenate(I), np.concatenate(J))), shape=(n, n)).tocsr()
    return sp.diags(np.asarray(A.sum(1)).ravel()) - A


def adjacency(f, n):
    e = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    A = sp.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n)).tocsr()
    A = ((A + A.T) > 0).astype(float)
    return sp.diags(1 / np.maximum(np.asarray(A.sum(1)).ravel(), 1)) @ A


def ends(name, v, f):
    base = name.replace("_left", "")
    if AXIS.get(base):
        d, a, b = AXIS[base]; p = v @ (np.array(d, float) / np.linalg.norm(d)); lo, hi = p.min(), p.max(); L = hi - lo
        return p < lo + a * L, p > hi - b * L
    e = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    G = sp.coo_matrix((np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1), (e[:, 0], e[:, 1])), shape=(len(v),) * 2).tocsr()
    fin = lambda x: np.where(np.isfinite(x), x, -1)
    a = fin(dijkstra(G, False, 0)).argmax(); da = fin(dijkstra(G, False, a)); b = da.argmax(); db = fin(dijkstra(G, False, b))
    if v[a, 2] < v[b, 2]:                   # origin = the upper end
        a, b, da, db = b, a, db, da
    L = da.max()
    return (da >= 0) & (da < .035 * L), (db >= 0) & (db < .035 * L)


def largest(v, f):
    return trimesh.Trimesh(v, f, process=False)


def solve(job):
    name, v, f, grid = job
    v = v.astype(float); f = f.astype(np.int64); n = len(v); base = name.replace("_left", "")
    P = adjacency(f, n)
    # ---- u
    if grid is not None and base not in AXIS:             # modelled here: its fibre coordinate is known
        gv, guv, gt = grid; dd, nn = cKDTree(gv).query(v, k=4); w = 1 / (dd + 1e-5); w /= w.sum(1, keepdims=True)
        h = (guv[nn, 1] * w).sum(1); vx = None
        given_t = (gt[nn] * w).sum(1) if gt is not None else None
    else:
        given_t = None
        A, C = ends(name, v, f)
        L = cot_laplacian(v, f)
        ncomp, lab = sp.csgraph.connected_components(P > 0, directed=False)
        for c in range(ncomp):                           # loose pieces: order them along the main axis
            m = lab == c
            if not A[m].any() or not C[m].any():
                q = v[m] @ (np.array(AXIS[base][0]) if AXIS.get(base) else np.array([0, 0, -1.])); idx = np.nonzero(m)[0]
                A[idx[q <= np.quantile(q, .06)]] = True; C[idx[q >= np.quantile(q, .94)]] = True; C[A] = False
        fixed = A | C; free = ~fixed; h = np.where(C, 1.0, 0.0)
        h[free] = spsolve(L[free][:, free].tocsc(), -(L[free][:, fixed] @ h[fixed]))
    h = np.clip(h, 0, 1)
    # arc length along the centre line -> metric parameter
    q = np.linspace(0, 1, 41); cb = np.clip(np.digitize(h, q) - 1, 0, 39)
    area = trimesh.Trimesh(v, f, process=False).area_faces; va = np.bincount(f.ravel(), np.repeat(area / 3, 3), n)
    cen = np.stack([np.bincount(cb, v[:, c] * va, 40) for c in range(3)], 1) / np.maximum(np.bincount(cb, va, 40), 1e-15)[:, None]
    ok = np.bincount(cb, minlength=40) > 0; cen = cen[ok]
    seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(cen, axis=0), axis=1))]; length = max(seg[-1], 1e-3)
    u = np.interp(h, ((q[:-1] + q[1:]) / 2)[ok], seg / length)
    # ---- visible share, thickness
    mesh = trimesh.Trimesh(v, f, process=False); vn = mesh.vertex_normals
    skin, world = CTX["skin"], CTX["world"]
    hit = lambda M, o, d: (lambda r: (lambda out: (out.__setitem__(r[1], np.linalg.norm(r[0] - o[r[1]], axis=1)), out)[1])(np.full(len(o), np.inf)))(M.ray.intersects_location(o, d, multiple_hits=False)[:2])
    gap = hit(skin, v + vn * 1e-4, vn); block = hit(world, v + vn * 6e-4, vn)
    vis = ((gap < .05) & (block > np.minimum(gap, .02))).astype(float)
    for _ in range(12):
        vis = .5 * vis + .5 * (P @ vis)
    th = np.minimum(hit(mesh, v - vn * 1e-4, -vn), .06)
    for _ in range(6):
        th = .5 * th + .5 * (P @ th)
    # ---- v
    fv = v[f]; fn = mesh.face_normals; a2 = np.maximum(2 * area, 1e-14)[:, None]
    grad = sum(u[f[:, i]][:, None] * np.cross(fn, fv[:, (i + 2) % 3] - fv[:, (i + 1) % 3]) for i in range(3)) / a2
    gl = np.linalg.norm(grad, axis=1, keepdims=True); fd = grad / np.maximum(gl, 1e-9)
    X = np.cross(fn, fd) * (gl > 1e-6)
    out_w = .02 + vis[f].mean(1) ** 2
    rhs = np.zeros(n)
    for i in range(3):
        j, k = (i + 1) % 3, (i + 2) % 3
        e1, e2 = fv[:, j] - fv[:, i], fv[:, k] - fv[:, i]
        ck = np.clip((lambda p, q_: (p * q_).sum(1) / np.maximum(np.linalg.norm(np.cross(p, q_), axis=1), 1e-12))(fv[:, i] - fv[:, k], fv[:, j] - fv[:, k]), .02, 20)
        cj = np.clip((lambda p, q_: (p * q_).sum(1) / np.maximum(np.linalg.norm(np.cross(p, q_), axis=1), 1e-12))(fv[:, i] - fv[:, j], fv[:, k] - fv[:, j]), .02, 20)
        rhs += np.bincount(f[:, i], -.5 * out_w * (ck * (e1 * X).sum(1) + cj * (e2 * X).sum(1)), n)
    Lw = cot_laplacian(v, f, out_w) + sp.identity(n) * 1e-7
    across = spsolve(Lw.tocsc(), rhs)
    # ---- tendon and belly
    bins = np.linspace(0, 1, 33); ub = np.clip(np.digitize(u, bins) - 1, 0, 31)
    prof = np.array([np.quantile(th[ub == i], .8) if (ub == i).sum() > 3 else np.nan for i in range(32)])
    prof = np.interp(np.arange(32), np.nonzero(np.isfinite(prof))[0], prof[np.isfinite(prof)])
    prof = np.convolve(np.pad(prof, 2, mode="edge"), [.1, .2, .4, .2, .1], "valid"); rel = prof / prof.max()
    tp = np.interp(u, (np.arange(32) + .5) / 32, 1 - smooth(.27, .50, rel))
    if any(w in base for w in CONNECTIVE):
        T = np.ones(n)
    elif any(w in base for w in NO_TENDON):
        T = np.zeros(n)
    else:
        T = given_t if given_t is not None else tp
        T = np.maximum(T, .85 * np.maximum(1 - smooth(.0, .035, u), smooth(.965, 1, u))) if base != "rectus_abdominis" else T
        T = np.clip(T + .10 * np.sin(across * 2 * np.pi / .006) * (T > .03) * (T < .97), 0, 1)       # fibres and tendon interdigitate
    bell = np.interp(u, (np.arange(32) + .5) / 32, smooth(.25, .95, rel)) * np.sin(np.pi * np.clip(u, 0, 1)) ** .6 * (1 - T)
    # ---- condition
    share, cap = next((b for k, b in BUILD.items() if k in name), (0, 0))
    if share:
        d = np.where(vis > .02, np.clip(share * (np.where(np.isfinite(gap), gap, 0) - .003), 0, cap / 1000), 0) * smooth(.15, .85, vis)
        d *= (.25 + .75 * np.sin(np.pi * np.clip(u, .02, .98)) ** .8) * (1 - .8 * T)
        for _ in range(40):
            d = .5 * d + .5 * (P @ d)
        v = v + vn * d[:, None]
    return name, v.astype(np.float32), f.astype(np.int32), np.stack([u, across, T, bell * smooth(.1, .7, vis), vis], 1).astype(np.float32), length, prof.max()


CTX = {}


def init():
    s = np.load(os.path.join(ROOT, "source", "bodyparts3d", "anatomy.npz")); r = np.load(B("refined.npz"))
    CTX["skin"] = trimesh.Trimesh(s["x/skin#v"].astype(float), s["x/skin#f"].astype(np.int64), process=False)
    vs, fs, n = [], [], 0
    def add(v, f):
        nonlocal n
        vs.append(v); fs.append(f.astype(np.int64) + n); n += len(v)
    for k in r.files:
        if k.endswith("#v"):
            v, f = r[k], r[k[:-2] + "#f"]; add(v, f)
            if k.endswith("_left#v"):
                near = v[:, 0].min() < .03
                if near:
                    add(v * [-1, 1, 1], f[:, ::-1])
    for k in s.files:
        if k.startswith("b/") and k.endswith("#v") and ".r/" not in k:
            add(s[k], s[k[:-2] + "#f"])
    CTX["world"] = trimesh.Trimesh(np.vstack(vs).astype(float), np.vstack(fs), process=False)


def main():
    t0 = time.time(); flt = sys.argv[1] if len(sys.argv) > 1 else ""
    r = np.load(B("refined.npz")); m = np.load(B("modelled.npz"))
    jobs = []
    for k in r.files:
        if k.endswith("#v") and flt in k:
            q = k[:-2]; grid = None
            if q + "#uv" in m.files and np.ptp(m[q + "#uv"]) > 0:
                grid = (m[q + "#v"], m[q + "#uv"], m[q + "#t"] if q + "#t" in m.files else None)
            jobs.append((q[2:], r[k], r[q + "#f"], grid))
    jobs.sort(key=lambda j: -len(j[1]))
    out = {}
    with ProcessPoolExecutor(6, initializer=init) as ex:
        for name, v, f, a, L, th in ex.map(solve, jobs):
            out[f"m/{name}#v"], out[f"m/{name}#f"], out[f"m/{name}#a"], out[f"m/{name}#i"] = v, f, a, np.array([L, th], np.float32)
    np.savez(B("fields.npz" if not flt else "fields_part.npz"), **out)
    print(f"[fields] {len(jobs)} muscles in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
