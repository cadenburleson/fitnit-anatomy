"""Model the muscles BodyParts3D does not have (left side; assemble.py mirrors them).

    python3 pipeline/model_missing.py        needs numpy, scipy, trimesh, embreex

Each muscle is a grid of fibre curves. Rows run along the fibres (s: 0 = origin, 1 = insertion), columns across
them (k). Sheets are laid on the real layers beneath them by casting rays at the bones and muscles they cover,
their thickness is a function of (k, s), and nothing comes closer to the skin than SKIN_GAP. Reads
source/bodyparts3d/anatomy.npz, writes build/body/modelled.npz (same keys, plus #uv = the fibre coordinates).
"""
import os
import sys

import numpy as np
import trimesh
from scipy.interpolate import CubicSpline, PchipInterpolator, RegularGridInterpolator
from scipy.ndimage import gaussian_filter, grey_closing

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = np.load(os.path.join(ROOT, "source", "bodyparts3d", "anatomy.npz"))
KEYS = sorted({k[:-2] for k in SRC.files})
SKIN_GAP = 0.0025
OUT = {}
soft_max = lambda a, b, e: .5 * (a + b + np.sqrt((a - b) ** 2 + e * e))        # maximum without a crease
smooth = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((np.asarray(x, float) - a) / (b - a), 0, 1))


def part(*prefixes):
    vs, fs, n = [], [], 0
    for k in KEYS:
        if k.startswith(prefixes):
            v, f = SRC[k + "#v"], SRC[k + "#f"].astype(np.int64)
            vs.append(v); fs.append(f + n); n += len(v)
    return trimesh.Trimesh(np.vstack(vs), np.vstack(fs), process=False)


def cast(mesh, o, d):
    """Distance along each ray to its first hit (nan = miss)."""
    o, d = np.asarray(o, float).reshape(-1, 3), np.asarray(d, float).reshape(-1, 3)
    out = np.full(len(o), np.nan)
    loc, ri, _ = mesh.ray.intersects_location(o, d, multiple_hits=False)
    out[ri] = np.linalg.norm(loc - o[ri], axis=1)
    return out


def shell(outer, inner):
    """Closed mesh between two (n, m, 3) grids; returns v, f, uv (uv = across, along)."""
    n, m = outer.shape[:2]
    v = np.vstack([outer.reshape(-1, 3), inner.reshape(-1, 3)])
    q = lambda i, j: i * m + j
    i, j = np.meshgrid(np.arange(n - 1), np.arange(m - 1), indexing="ij")
    a, b, c, d = (x.ravel() for x in (q(i, j), q(i, j + 1), q(i + 1, j + 1), q(i + 1, j)))
    N = n * m
    f = [np.c_[a, b, c], np.c_[a, c, d], np.c_[a, c, b] + N, np.c_[a, d, c] + N]
    ring = [q(0, x) for x in range(m)] + [q(x, m - 1) for x in range(1, n)] + [q(n - 1, x) for x in range(m - 2, -1, -1)] + [q(x, 0) for x in range(n - 2, 0, -1)]
    r = np.array(ring); r2 = np.roll(r, -1)
    f += [np.c_[r, r + N, r2], np.c_[r2, r + N, r2 + N]]
    f = np.vstack(f)
    mesh = trimesh.Trimesh(v, f, process=False)
    if mesh.volume < 0:
        f = f[:, ::-1]
    kk, ss = np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, m), indexing="ij")
    uv = np.c_[kk.ravel(), ss.ravel()]
    return v, f, np.vstack([uv, uv])


def put(name, *pieces):
    vs, fs, us, n = [], [], [], 0
    for v, f, u in pieces:
        vs.append(v); fs.append(f + n); us.append(u); n += len(v)
    OUT["m/" + name] = (np.vstack(vs), np.vstack(fs), np.vstack(us))
    m = trimesh.Trimesh(np.vstack(vs), np.vstack(fs), process=False)
    print(f"[model] {name:34s} {len(m.faces):6d} tris  {abs(m.volume) * 1e6:7.1f} cm3")


def fibres(ctrl, n, m):
    """Interpolate a list of fibre control polylines (each p x d) into an (n, m, d) grid."""
    ctrl = np.array([np.asarray(c, float) for c in ctrl])
    K, P, D = ctrl.shape
    s = np.linspace(0, 1, m)
    along = np.stack([PchipInterpolator(np.linspace(0, 1, P), c)(s) for c in ctrl])            # K, m, D
    if K == 1:
        return np.repeat(along, n, 0)
    return PchipInterpolator(np.linspace(0, 1, K), along)(np.linspace(0, 1, n))


def lens(n, p=3.0, floor=0.12):
    """Cross-section: full in the middle, rounded off at both edges."""
    k = np.linspace(-1, 1, n)
    return np.maximum(1 - np.abs(k) ** p, 0) ** 0.5 * (1 - floor) + floor


skin = part("x/skin")

# ------------------------------------------------------------------------------------------------ trunk sheets
# cylindrical frame about a vertical axis: theta 0 = front midline, 90 = left flank, 180 = back midline
YC = -0.10
TH, ZZ = np.radians(np.linspace(-6, 186, 257)), np.linspace(0.84, 1.42, 233)


def cyl(th, z, r):
    return np.stack([r * np.sin(th), YC - r * np.cos(th), z * np.ones_like(th)], -1)


def radius_map(mesh, blur=1.2, close=0, reject=None):
    """Outer radius of `mesh` over (theta, z), holes filled from their surroundings. close: bridge gaps (such as
    those between ribs) up to this many grid cells wide, the way a stretched sheet does."""
    T, Z = np.meshgrid(TH, ZZ, indexing="ij")
    d = np.stack([np.sin(T), -np.cos(T), np.zeros_like(T)], -1)
    h = cast(mesh, cyl(T, Z, np.full_like(T, 0.45)), -d).reshape(T.shape)
    R = 0.45 - h
    ok = np.isfinite(R) & (R > .055)            # < .055: went through a hole and hit the far wall
    if reject is not None:
        ok &= ~reject(np.degrees(T), Z, R)
    R[~ok] = np.nan
    w, a = ok.astype(float), np.where(ok, R, 0)
    fill = R.copy()
    for s in (2, 5, 12, 30, 80):
        ws = gaussian_filter(w, s, mode="nearest")
        est = gaussian_filter(a, s, mode="nearest") / np.maximum(ws, 1e-9)
        bad = ~np.isfinite(fill) & (ws > 0.02)
        fill[bad] = est[bad]
    fill = np.where(np.isfinite(fill), fill, np.nanmin(R))
    if close:
        fill = grey_closing(fill, size=(close, close), mode="nearest")
    f = RegularGridInterpolator((TH, ZZ), gaussian_filter(fill, blur, mode="nearest"), bounds_error=False, fill_value=None)
    return lambda th, z: f(np.stack([np.clip(th, TH[0], TH[-1]), np.clip(z, ZZ[0], ZZ[-1])], -1))


EO = part("m/external_oblique_left")
torso_skin = trimesh.Trimesh(skin.vertices, skin.faces[(np.abs(skin.triangles_center[:, 0]) < 0.185)], process=False)
# the arm hides the flank's skin: drop what belongs to it and fill in from around
R_skin = radius_map(torso_skin, 1, reject=lambda th, z, r: (r > .166) & (th > 70) & (th < 150) & (z > 1.06))
R_flat = radius_map(EO, 5)
R_back = radius_map(part("b/Rib", "b/Vertebra", "b/Sacrum", "b/Hip bone.l", "m/external_oblique_left", "m/serratus_anterior_left",
                         "m/longissimus_thoracis_left", "m/iliocostalis", "m/serratus_posterior_inferior_left", "m/spinalis_thoracis_left"), 3.0, 31)


def latissimus():
    deg = np.radians
    rows = [  # origin on the spine / iliac crest / ribs ............ to the back of the armpit (theta deg, z)
        [(179, 1.268), (166, 1.264), (152, 1.260), (139, 1.262), (125, 1.279), (112, 1.300)],
        [(179, 1.200), (163, 1.206), (145, 1.222), (128, 1.246), (114, 1.273), (105, 1.297)],
        [(179, 1.120), (161, 1.137), (140, 1.170), (121, 1.214), (108, 1.257), (101, 1.292)],
        [(179, 1.040), (160, 1.066), (136, 1.115), (115, 1.180), (103, 1.240), (97, 1.287)],
        [(176, 0.968), (157, 1.010), (131, 1.072), (109, 1.153), (98, 1.225), (94, 1.283)],
        [(150, 1.010), (136, 1.032), (118, 1.075), (102, 1.146), (94, 1.218), (91, 1.279)],
    ]
    n, m = 90, 170
    g = fibres(rows, n, m)
    th, z = deg(g[..., 0]), g[..., 1]
    k, s = np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, m), indexing="ij")
    base = R_back(th, z) + 0.0008
    # belly starts at the edge of the thoracolumbar fascia: near the spine at T7, far lateral over the loin
    start = np.interp(k, [0, .2, .4, .6, .8, 1], [.03, .10, .22, .34, .38, .22])
    belly = smooth(start - .05, start + .16, s)
    t = 0.0016 + belly * np.interp(k, [0, .15, .5, .85, 1], [.004, .0065, .009, .0125, .011])
    t *= lens(n, 6, .25)[:, None]
    # the skin limit fades out toward the armpit, where the arm's own skin is in the way
    outer = np.minimum(base + t, R_skin(th, z) - SKIN_GAP - 0.001 + .03 * smooth(1.19, 1.27, z))
    outer = gaussian_filter(outer, 1.5, mode="nearest")
    outer = np.maximum(outer, base + 0.0012)
    po, pi = cyl(th, z, outer), cyl(th, z, base)
    # free span: from the back of the armpit under teres major to the humerus, turning half a turn on the way,
    # so the lowest fibres insert highest
    ins_top, ins_low = np.array([0.1610, -0.0835, 1.362]), np.array([0.1735, -0.0835, 1.318])
    f = np.linspace(0, 1, 60)[1:]
    E = np.concatenate([po, np.zeros((n, len(f), 3))], 1); I = np.concatenate([pi, np.zeros((n, len(f), 3))], 1)
    for i in range(n):
        kk = i / (n - 1)
        end = ins_low + (ins_top - ins_low) * kk
        c0, d0 = 0.5 * (po[i, -1] + pi[i, -1]), 0.5 * ((po[i, -1] + pi[i, -1]) - (po[i, -12] + pi[i, -12]))
        d0 = d0 / np.linalg.norm(d0)
        L = np.linalg.norm(end - c0)
        d1 = np.array([0.35, 0.25, 0.9]) / np.linalg.norm([0.35, 0.25, 0.9])
        u = f[:, None]
        h = (2 * u**3 - 3 * u**2 + 1) * c0 + (u**3 - 2 * u**2 + u) * d0 * L + (-2 * u**3 + 3 * u**2) * end + (u**3 - u**2) * d1 * L * .7
        nrm0 = (po[i, -1] - pi[i, -1]); t0 = np.linalg.norm(nrm0); nrm0 /= t0
        nrm1 = np.array([0.25, 0.95, 0.0]); nrm1 /= np.linalg.norm(nrm1)
        nn = (1 - u) * nrm0 + u * nrm1; nn /= np.linalg.norm(nn, axis=1, keepdims=True)
        th_ = t0 * (1 - .15 * f) * (1 - .72 * smooth(.35, 1, f)) + .0
        E[i, m:] = h + nn * th_[:, None] / 2; I[i, m:] = h - nn * th_[:, None] / 2
    for A in (E, I):                                    # fair the hand-over between the sheet and the free span
        for _ in range(25):
            A[1:-1, m - 14:-1] = .5 * A[1:-1, m - 14:-1] + .125 * (A[:-2, m - 14:-1] + A[2:, m - 14:-1] + A[1:-1, m - 15:-2] + A[1:-1, m - 13:])
    put("latissimus_dorsi_left", shell(E, I))
    fascia = np.concatenate([1 - belly, np.repeat(smooth(.55, .95, f)[None], n, 0)], 1)
    OUT["m/latissimus_dorsi_left"] += (np.r_[fascia.ravel(), fascia.ravel()],)      # tendon mask: fascia and end tendon


SEMI = PchipInterpolator([.868, .885, .90, .95, 1.0, 1.05, 1.10, 1.15, 1.20, 1.255], [.019, .025, .031, .049, .062, .072, .076, .078, .078, .074])
CUTS = (1.036, 1.100, 1.166)        # tendinous intersections, read off the grooves of the source's rectus sheath


def rectus():
    n, m = 70, 260
    z = np.linspace(.868, 1.250, m); k = np.linspace(0, 1, n)
    x0 = np.interp(z, [.868, 1.0, 1.06, 1.25], [.0025, .003, .0055, .0075])
    X = x0 + (SEMI(z) - x0) * k[:, None]; Z = np.repeat(z[None], n, 0)
    zig = lambda x, i: .0035 * np.sin(x * 190 + i * 2.1) + .05 * (x - .03) * (1 if i else .4)
    y = -1 + cast(EO, np.stack([np.maximum(X, .014), np.full_like(X, -1.), np.clip(Z, .885, 1.236)], -1), np.tile([0, 1., 0], (n * m, 1))).reshape(n, m)
    idx = np.arange(m)
    for i in range(n):
        ok = np.isfinite(y[i]); y[i] = np.interp(idx, idx[ok], y[i][ok])
    y = gaussian_filter(y, (2.5, 5), mode="nearest")
    ys = -1 + cast(skin, np.stack([X, np.full_like(X, -1.), Z], -1), np.tile([0, 1., 0], (n * m, 1))).reshape(n, m)
    ys = gaussian_filter(np.where(np.isfinite(ys) & (np.abs(ys - y) < .03), ys, y - .006), 5)
    # each belly swells between its intersections and rounds off at its edges
    edges = [np.full_like(X, .862)] + [c + zig(X, i) for i, c in enumerate(CUTS)] + [np.full_like(X, 1.262)]
    swell, groove = np.zeros_like(X), np.zeros_like(X)
    for a, b in zip(edges[:-1], edges[1:]):
        u = (Z - a) / (b - a); inside = (u >= 0) & (u <= 1)
        swell[inside] = (np.clip(1 - np.abs(2 * u - 1) ** 4, 0, 1) ** .5)[inside]
    for e in edges[1:-1]:
        groove = np.maximum(groove, np.exp(-((Z - e) / .0030) ** 2))
    side = lens(n, 7, .0)[:, None]
    lift = .0050 * swell * side - .0024 * groove - .0040 * (1 - side)
    lift *= .55 + .45 * smooth(.90, 1.0, Z)
    top_ = smooth(1.250, 1.222, Z + .010 * np.cos(X * 120))                       # the three slips to ribs 5-7 thin out
    outer = gaussian_filter(soft_max(y - lift * (.25 + .75 * top_), ys + SKIN_GAP * .8, .0018), 1)
    t = (.0085 * (.35 + .65 * side)) * np.interp(Z, [.868, .90, .95, 1.19, 1.25], [.5, .8, 1, .85, .35])
    P = lambda yy: np.stack([X, yy, Z], -1)
    v, f, uv = shell(P(outer), P(outer + t))
    put("rectus_abdominis_left", (v, f, uv))
    mask = np.maximum(groove, np.maximum(1 - top_, smooth(.905, .880, Z)))
    OUT["m/rectus_abdominis_left"] += (np.r_[mask.ravel(), mask.ravel()],)      # tendon mask
    # linea alba: the seam between the two recti
    kk = np.linspace(-1, 1, 15)
    zl = np.linspace(.874, 1.236, 160)
    w = np.interp(zl, z, x0) + .0035
    yy = np.interp(zl, z, outer[int(n * .12)]) + .0030
    XX = kk[:, None] * w; YY = yy + .0012 * kk[:, None] ** 2
    navel = np.exp(-((zl - 1.030) / .006) ** 2 - (XX / .006) ** 2)
    g = lambda dy: np.stack([XX, YY + .004 * navel + dy, np.repeat(zl[None], 15, 0)], -1)
    put("linea_alba", shell(g(0), g(.0035)))
    # pyramidalis: a small triangle on the lower rectus, tapering up into the linea alba
    n2, m2 = 24, 60
    s = np.linspace(0, 1, m2); zz = .870 + .072 * s; ww = .019 * (1 - s) ** .8 + .0012
    X2 = .0025 + ww * np.linspace(0, 1, n2)[:, None]; Z2 = np.repeat(zz[None], n2, 0)
    f2 = RegularGridInterpolator((z,), outer[int(n * .35)], bounds_error=False, fill_value=None)
    y2 = f2(Z2[..., None]) + .0003
    t2 = .0038 * lens(n2)[:, None] * np.interp(s, [0, .15, .7, 1], [.5, 1, .8, .25])
    put("pyramidalis_left", shell(np.stack([X2, y2 - t2, Z2], -1), np.stack([X2, y2 + .001, Z2], -1)))


def trim_external_oblique():
    """The source's external oblique includes its aponeurosis over the rectus; stop it at the linea semilunaris."""
    v, f = EO.vertices.copy(), EO.faces
    c = v[f].mean(1)
    lim = SEMI(np.clip(c[:, 2], .868, 1.255)) - .0035
    front = c[:, 1] < -.13
    keep = ~(front & (c[:, 0] < lim) & (c[:, 2] > .86))
    m = trimesh.Trimesh(v, f[keep], process=False); m.remove_unreferenced_vertices()
    big = max(m.split(only_watertight=False), key=lambda q: len(q.faces))
    OUT["m/external_oblique_left"] = (np.asarray(big.vertices), np.asarray(big.faces), np.zeros((len(big.vertices), 2)))
    print(f"[model] external oblique trimmed to {len(big.faces)} tris")


def flank_layers():
    deg = np.radians
    lateral = lambda th, z, d: np.minimum(R_flat(th, z), R_skin(th, z) - .0075) - d
    io = [  # origin: thoracolumbar fascia / iliac crest / inguinal ligament -> ribs 10-12, linea semilunaris, pubis
        [(134, 1.028), (131, 1.060), (127, 1.095), (122, 1.128)],
        [(122, 1.030), (113, 1.070), (104, 1.115), (95, 1.155)],
        [(106, 1.026), (93, 1.070), (78, 1.118), (62, 1.160)],
        [(90, 1.014), (75, 1.050), (57, 1.088), (42, 1.120)],
        [(76, .990), (62, 1.008), (48, 1.022), (37, 1.034)],
        [(64, .958), (50, .960), (37, .955), (24, .948)],
        [(54, .930), (40, .922), (26, .908), (14, .892)]]
    g = fibres(io, 110, 110); th, z = deg(g[..., 0]), g[..., 1]
    ro = lateral(th, z, .0065); t = .0058 * lens(110, 8, .3)[:, None] * np.interp(np.linspace(0, 1, 110), [0, .1, .75, .95, 1], [.4, 1, 1, .4, .25])
    put("internal_oblique_left", shell(cyl(th, z, ro), cyl(th, z, ro - t)))
    ta = [[(136, zz), (105, zz + a), (65, zz + b), (30, zz + c), (5, zz + c)] for zz, a, b, c in
          ((1.150, .012, .018, .020), (1.110, .004, .006, .008), (1.060, 0, 0, 0), (1.028, -.012, -.022, -.026), (1.022, -.045, -.075, -.090))]
    g = fibres(ta, 110, 130); th, z = deg(g[..., 0]), g[..., 1]
    ro = lateral(th, z, .0135); s = np.linspace(0, 1, 130)
    t = .0045 * lens(110, 8, .3)[:, None] * np.interp(s, [0, .1, .62, .75, 1], [.4, 1, 1, .35, .3])
    put("transversus_abdominis_left", shell(cyl(th, z, ro), cyl(th, z, ro - t)))


HIP = SRC["b/Hip bone.l/Hips#v"].astype(float)
ASIS = (lambda q: q[q[:, 1].argmin()])(HIP[(HIP[:, 0] > .09) & (HIP[:, 2] > .93)])
PUBIS = (lambda q: q[q[:, 2].argmax()])(HIP[(HIP[:, 0] > .012) & (HIP[:, 0] < .030) & (HIP[:, 1] < -.120) & (HIP[:, 2] < .92)])


def to_groin(v, tuck=0.0):
    """Bring the lower edge of the abdominal wall back to the line it is tied to: the front spine of the ilium, along the
    inguinal ligament, to the pubic crest."""
    v = v.copy(); k = np.clip((v[..., 0] - PUBIS[0]) / (ASIS[0] - PUBIS[0]), 0, 1)
    lz = PUBIS[2] + (ASIS[2] - PUBIS[2]) * k; ly = PUBIS[1] + (ASIS[1] - PUBIS[1]) * k - .0055 - .006 * np.sin(np.pi * k) + tuck
    edge = np.where(v[..., 1] < -.09, smooth(.060, .004, v[..., 2] - lz), 0) * smooth(ASIS[0] + .012, ASIS[0] - .004, v[..., 0])
    v[..., 1] += np.clip(ly - v[..., 1], 0, .045) * edge
    v[..., 2] -= .011 * smooth(.915, .872, v[..., 2]) * smooth(.034, .020, v[..., 0])           # down onto the crest
    return v


# -------------------------------------------------------------------------------------------------- lofted muscles
def loft(ctrl, width, thick, n=22, m=70, normal=None, power=2.4):
    """Closed tube along a curve. width/thick: values along it; normal: direction of the thin axis."""
    ctrl = np.asarray(ctrl, float); s = np.linspace(0, 1, m)
    q = np.r_[0, np.cumsum(np.linalg.norm(np.diff(ctrl, axis=0), axis=1))]; q /= q[-1]
    c = (CubicSpline(q, ctrl) if len(ctrl) > 2 else (lambda x: ctrl[0] + np.outer(x, ctrl[1] - ctrl[0])))(s)
    t = np.gradient(c, axis=0); t /= np.linalg.norm(t, axis=1, keepdims=True)
    nn = np.asarray(normal, float); nn = np.repeat(nn[None], m, 0) if nn.ndim == 1 else fibres([nn], 1, m)[0]
    nn = nn - (nn * t).sum(1, keepdims=True) * t; nn /= np.linalg.norm(nn, axis=1, keepdims=True)
    b = np.cross(t, nn)
    w = np.interp(s, np.linspace(0, 1, len(width)), width) / 2; h = np.interp(s, np.linspace(0, 1, len(thick)), thick) / 2
    k = np.linspace(-1, 1, n); e = np.maximum(1 - np.abs(k) ** power, 0) ** (1 / power)
    mid = c[None] + b[None] * (k[:, None] * w)[..., None]
    off = nn[None] * (e[:, None] * h + .0002)[..., None]
    return shell(mid + off, mid - off)


def spine_and_loin():
    put("quadratus_lumborum_left", loft([(.070, -.050, 1.016), (.060, -.056, 1.050), (.051, -.056, 1.090), (.047, -.049, 1.132)],
                                        [.040, .040, .036, .040], [.006, .014, .013, .006], normal=(0, 1, 0)))
    c, w, t = [], [], []
    tip = lambda k: SRC[k + "#v"][SRC[k + "#v"][:, 1].argmax()]
    c.append((.016, .000, .885)); w.append(.012); t.append(.008)
    c.append((.019, -.006, .940)); w.append(.024); t.append(.016)
    for name, rb in [(f"Vertebra L{i}", "Spine" if i > 3 else "Spine1") for i in (5, 4, 3, 2, 1)] + [(f"Vertebra T{i}", "Spine2") for i in (11, 9, 7, 5, 3, 1)] + [("Vertebra C6", "Neck"), ("Vertebra C4", "Neck"), ("Vertebra C3", "Neck")]:
        p = tip(f"b/{name}/{rb}"); lum = name[9] == "L"
        c.append((.0135 if lum else .0095, p[1] - (.017 if lum else .022), p[2] + .010)); w.append(.022 if lum else .012); t.append(.020 if lum else .011)
    w[-1] = .006; t[-1] = .006
    put("multifidus_left", loft(c, w, t, m=260, normal=(0, 1, 0)))


# -------------------------------------------------------------------------------------------------- head and face
HC = np.array([0, -.085, 1.600])
skull = part(*[k for k in KEYS if k.startswith("b/") and k.endswith("/Head") and "Tooth" not in k])
head_skin = trimesh.Trimesh(skin.vertices, skin.faces[skin.triangles_center[:, 2] > 1.44], process=False)


def F(x, z):
    """Direction (from the head centre) of the skin point seen at (x, z) from the front."""
    h = cast(head_skin, [[x, -1, z]], [[0, 1, 0]])[0]
    y = -1 + h if np.isfinite(h) and h < .92 else -.165
    d = np.array([x, y, z]) - HC
    return d / np.linalg.norm(d)


def SD(y, z):
    h = cast(head_skin, [[1, y, z]], [[-1, 0, 0]])[0]
    d = np.array([1 - h if np.isfinite(h) else .07, y, z]) - HC
    return d / np.linalg.norm(d)


def on_head(D, depth, base=None, over=.0004):
    """Points along directions D: `depth` under the skin, never inside the skull."""
    d = D / np.linalg.norm(D, axis=-1, keepdims=True); q = d.reshape(-1, 3); o = np.repeat(HC[None], len(q), 0)
    rs = .3 - cast(head_skin, o + q * .3, -q); rb = .3 - cast(skull, o + q * .3, -q)
    sh = d.shape[:-1]
    fill = lambda r: np.where(np.isfinite(r), r, np.nanmedian(r)).reshape(sh)
    rs, rb = fill(rs), np.where(np.isfinite(rb), rb, 0).reshape(sh)
    rs = np.minimum(rs, gaussian_filter(rs, 3) + .002)
    return d, soft_max(gaussian_filter(rs, 1.5) - depth, rb + over, .0016), rb


def face_patch(ctrl, thick, depth=.0022, n=26, m=60, sprof=(.45, 1, 1, .45), p=3.):
    g = fibres(ctrl, n, m)
    d, r, rb = on_head(g, depth, over=.0008)
    t = thick * lens(n, p, .1)[:, None] * np.interp(np.linspace(0, 1, m), np.linspace(0, 1, len(sprof)), sprof)
    drop = (thick - t) * .55
    top = np.maximum(r - drop, rb + .0004)
    return shell(HC + d * top[..., None], HC + d * (top - np.maximum(t, .0006))[..., None])


def strap(points, widths, thick, depth=.0022, **kw):
    P = np.array(points); m = 40; c = fibres([P], 1, m)[0]
    t = np.gradient(c, axis=0); b = np.cross(c, t); b /= np.linalg.norm(b, axis=1, keepdims=True)
    w = np.interp(np.linspace(0, 1, m), np.linspace(0, 1, len(widths)), widths)[:, None] / .1
    return face_patch([c - b * w / 2, c, c + b * w / 2], thick, depth, n=18, m=m, **kw)


def face():
    a = np.radians(np.linspace(0, 360, 90))
    ex, ez = .0335, 1.5900
    ring = lambda rx, rz: [F(max(ex + rx * np.cos(q) * (1.0 if np.cos(q) > 0 else .86), .0075), ez + rz * np.sin(q) - .05 * rx * np.cos(q)) for q in a]
    put("orbicularis_oculi_left", face_patch([ring(.0165, .0070), ring(.0200, .0120), ring(.0245, .0180), ring(.0285, .0235)], .0024, .0016, n=30, m=180, sprof=(1, 1), p=5))
    b = np.radians(np.linspace(-90, 90, 40))
    lip = lambda rx, zu, zl: [F(rx * max(np.cos(q), 0), 1.5315 + (zu if q > 0 else zl) * np.sin(q)) for q in b]
    put("orbicularis_oris_left", face_patch([lip(.0240, .0005, .0005), lip(.0275, .0075, .0068), lip(.0310, .0140, .0125), lip(.0340, .0180, .0160)], .0036, .0016, n=26, m=120, sprof=(1, 1), p=4))
    put("frontalis_left", face_patch([[F(x0, 1.609), F(x0 * 1.02, 1.625), F(x0 * .98, 1.645), F(x0 * .94, top)] for x0, top in ((.004, 1.6690), (.020, 1.6680), (.036, 1.6620), (.050, 1.6480))], .0026, .0018, n=50, m=60))
    ap = lambda lat, el: np.array([np.sin(lat), -np.cos(lat) * np.cos(el), np.cos(lat) * np.sin(el)])
    lat = np.radians((0.0, 16, 33, 47))
    put("epicranial_aponeurosis_left", face_patch([[ap(q, np.radians(e)) for e in np.linspace((40.5, 41, 47, 62)[i], (159, 159, 158, 146)[i], 9)] for i, q in enumerate(lat)], .0012, .0026, n=60, m=120, sprof=(.7, 1, 1, .7), p=12))
    put("occipitalis_left", face_patch([[ap(q, np.radians(e)) for e in (184, 172, 160, 150)] for q in np.radians((4, 14, 25, 36))], .0026, .0020, n=40, m=40))
    put("procerus_left", strap([F(.0035, 1.590), F(.0040, 1.600), F(.0050, 1.613)], (.005, .006, .009), .0020, .0016))
    put("nasalis_left", strap([F(.0165, 1.5500), F(.0135, 1.5590), F(.0070, 1.5660), F(.0010, 1.5690)], (.008, .009, .010, .009), .0022, .0006))
    put("levator_labii_superioris_left", strap([F(.0270, 1.5690), F(.0235, 1.5590), F(.0190, 1.5470)], (.017, .013, .009), .0026, .0026))
    put("zygomaticus_minor_left", strap([F(.0420, 1.5640), F(.0340, 1.5540), F(.0245, 1.5445)], (.005, .0055, .004), .0026, .0024))
    put("zygomaticus_major_left", strap([F(.0510, 1.5610), F(.0420, 1.5480), F(.0315, 1.5345)], (.007, .0085, .006), .0034, .0024))
    put("risorius_left", strap([SD(-.135, 1.523), F(.0450, 1.5250), F(.0320, 1.5305)], (.009, .007, .004), .0020, .0020))
    put("depressor_anguli_oris_left", strap([F(.0270, 1.4975), F(.0300, 1.5120), F(.0310, 1.5270)], (.020, .013, .006), .0028, .0020))
    put("depressor_labii_inferioris_left", strap([F(.0200, 1.4980), F(.0165, 1.5080), F(.0125, 1.5190)], (.015, .015, .013), .0026, .0030))
    put("mentalis_left", strap([F(.0060, 1.5110), F(.0075, 1.5040), F(.0070, 1.4950)], (.008, .012, .012), .0040, .0022))
    put("buccinator_left", face_patch([[F(.0480, z0), F(.0420, z0), F(.0300, 1.5315 + (z0 - 1.533) * .35)] for z0 in (1.518, 1.533, 1.549)], .0030, .0085, n=40, m=40))
    # masseter: zygomatic arch -> outer face of the mandibular ramus and angle
    top, bot = [(.0560, -.142, 1.5630), (.0640, -.124, 1.5705), (.0665, -.107, 1.5725)], [(.0400, -.128, 1.5070), (.0425, -.114, 1.5090), (.0435, -.1030, 1.5190)]
    g = fibres([[np.array(p), np.array(p) * .55 + np.array(q) * .45 + [.0025, 0, 0], np.array(q)] for p, q in zip(top, bot)], 34, 60)
    hit = 1 - cast(skull, np.stack([np.ones(g.shape[:2]), g[..., 1], g[..., 2]], -1), np.tile([-1., 0, 0], (34 * 60, 1))).reshape(34, 60)
    ski = 1 - cast(head_skin, np.stack([np.ones(g.shape[:2]), g[..., 1], g[..., 2]], -1), np.tile([-1., 0, 0], (34 * 60, 1))).reshape(34, 60)
    t = .0125 * lens(34, 3, .1)[:, None] * np.interp(np.linspace(0, 1, 60), [0, .12, .45, .85, 1], [.35, .7, 1, .7, .25])
    base = gaussian_filter(np.maximum(np.where(np.isfinite(hit), hit, 0), g[..., 0] - .006), 2)
    top_ = np.minimum(base + t, gaussian_filter(np.where(np.isfinite(ski), ski, .08), 2) - .004)
    S3 = lambda x: np.stack([x, g[..., 1], g[..., 2]], -1)
    put("masseter_left", shell(S3(np.maximum(top_, base + .001)), S3(base)))
    # temporalis: fan from the temporal line, under the zygomatic arch, to the coronoid process
    arc = [(-.150, 1.5950), (-.147, 1.6180), (-.132, 1.6390), (-.108, 1.6500), (-.080, 1.6460), (-.058, 1.6290), (-.048, 1.6080), (-.050, 1.5920)]
    n, m = 90, 70
    rows = [[(y, z), (.52 * y + .48 * -.126, .52 * z + .48 * 1.583), (.12 * y + .88 * -.128, .10 * z + .90 * 1.576), (-.132 + .10 * (y + .10), 1.5620)] for y, z in arc]
    g = fibres(rows, n, m)
    o = np.stack([np.full((n, m), 1.), g[..., 0], g[..., 1]], -1)
    noarch = trimesh.Trimesh(skull.vertices, skull.faces[~((skull.triangles_center[:, 2] < 1.583) & (skull.triangles_center[:, 0] > .054))], process=False)
    hx = 1 - cast(noarch, o, np.tile([-1., 0, 0], (n * m, 1))).reshape(n, m)
    sx = 1 - cast(head_skin, o, np.tile([-1., 0, 0], (n * m, 1))).reshape(n, m)
    hx = gaussian_filter(np.where(np.isfinite(hx) & (hx > .02), hx, .045), 2)
    s = np.linspace(0, 1, m); t = lens(n, 7, .15)[:, None] * np.interp(s, [0, .1, .45, .75, 1], [.0010, .0040, .0105, .0120, .0060])
    out = np.minimum(hx + t, np.where(np.isfinite(sx), sx, .09) - .0030)
    out = np.where(g[..., 1] < 1.583, np.minimum(out, .0555), out)
    out = np.maximum(gaussian_filter(out, 1.5), hx + .0008)
    put("temporalis_left", shell(np.stack([out, g[..., 0], g[..., 1]], -1), np.stack([hx - .0003, g[..., 0], g[..., 1]], -1)))


# ------------------------------------------------------------------------------------------------------------ foot
def foot():
    names = ["First", "Second", "Third", "Fourth", "Fifth"]
    mt = [SRC[f"b/{n} metatarsal bone.l/LeftFoot#v"].astype(float) for n in names]
    ends = []
    for v in mt:
        c = v.mean(0); ax = np.linalg.svd(v - c, full_matrices=False)[2][0]; ax = ax if ax[1] > 0 else -ax
        t = (v - c) @ ax; ends.append((v[t > np.quantile(t, .85)].mean(0), v[t < np.quantile(t, .15)].mean(0)))
    put("dorsal_interossei_foot_left", *[loft([(ends[i][0] + ends[i + 1][0]) / 2 + [0, -.006, .002], (ends[i][0] + ends[i + 1][0] + ends[i][1] + ends[i + 1][1]) / 4 + [0, 0, .003],
                                               (ends[i][1] * (1.3 if i else .5) + ends[i + 1][1] * (.7 if i else 1.5)) / 2 + [0, .002, .001]],
                                              [.004, .010 if i else .013, .009, .003], [.004, .011, .009, .003], normal=(0, .3, 1), m=50) for i in range(4)])
    foot_b = part(*[k for k in KEYS if k.startswith("b/") and k.endswith(("LeftFoot", "LeftToeBase"))])

    def dorsum(p, lift):
        h = 1 - cast(foot_b, [[p[0], p[1], 1.]], [[0, 0, -1.]])[0]
        return np.array([p[0], p[1], (h if np.isfinite(h) else .03) + lift])
    toes = [SRC[f"b/Proximal phalanx of toe {i} of foot.l/LeftToeBase#v"].mean(0) for i in (2, 3, 4)]
    start = np.array([.083, -.092])
    put("extensor_digitorum_brevis_left", *[loft([dorsum(start + [0, .004 * i], .004), dorsum(start * .62 + .38 * t[:2], .0055), dorsum(start * .3 + .7 * t[:2], .0035), dorsum(t[:2], .0015)],
                                                 [.008, .013, .006, .0026, .0026], [.004, .008, .004, .0018, .0014], normal=(0, .2, 1), m=60) for i, t in enumerate(toes)])


def loop_smooth():
    """Loop-subdivide the coarse source meshes, so their facets become curved surfaces before the remesh."""
    n = 0
    for k in KEYS:
        if not k.startswith("m/") or k.endswith("_right") or k in OUT or len(SRC[k + "#f"]) > 12000:
            continue
        m = trimesh.Trimesh(SRC[k + "#v"].astype(float), SRC[k + "#f"].astype(np.int64), process=False)
        vs, fs, c = [], [], 0
        for q in m.split(only_watertight=False):
            v, f = np.asarray(q.vertices), np.asarray(q.faces)
            it = 2 if len(q.faces) > 60 and np.median(q.edges_unique_length) > .0035 else 1
            if len(f) > 20:
                try:
                    v, f = trimesh.remesh.subdivide_loop(v, f, iterations=it)
                except ValueError:                      # non-manifold scrap: leave it as it is
                    pass
            vs.append(v); fs.append(f + c); c += len(v)
        OUT[k] = (np.vstack(vs), np.vstack(fs), np.zeros((c, 2))); n += 1
    print(f"[model] {n} source muscles subdivided")


def main():
    latissimus(); rectus(); trim_external_oblique(); flank_layers(); spine_and_loin(); face(); foot(); loop_smooth()
    for k, tuck in (("rectus_abdominis_left", 0), ("linea_alba", 0), ("pyramidalis_left", -.0010), ("external_oblique_left", -.0005),
                    ("internal_oblique_left", .0045), ("transversus_abdominis_left", .0085)):
        t = OUT["m/" + k]; OUT["m/" + k] = (to_groin(t[0], tuck),) + tuple(t[1:])
    print("[model] ASIS", ASIS.round(3), "pubis", PUBIS.round(3))
    save = {}
    for k, t in OUT.items():
        save[k + "#v"], save[k + "#f"], save[k + "#uv"] = t[0].astype(np.float32), t[1].astype(np.int32), t[2].astype(np.float32)
        if len(t) > 3:
            save[k + "#t"] = t[3].astype(np.float32)
    os.makedirs(os.path.join(ROOT, "build", "body"), exist_ok=True)
    np.savez_compressed(os.path.join(ROOT, "build", "body", "modelled.npz"), **save)


if __name__ == "__main__":
    main()
