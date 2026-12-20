"""Shared paths, frames and mesh helpers for the v2 muscle split (pipeline/split/split_v2.py)."""
import os
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
GLB = os.path.join(ROOT, "source/own/body_v2.glb")
OUT = os.environ.get("SPLIT_OUT", os.path.join(ROOT, "source/own/labels"))   # what the body build reads
BUILD = os.path.join(ROOT, "build/split")                                      # renders and stats (not committed)
RENDERS = os.path.join(BUILD, "renders")
SCRATCH = os.environ.get("FITNIT_SCRATCH", os.path.join(BUILD, "scratch"))
BLENDER = os.environ.get("BLENDER", os.path.expanduser("~/tools/blender/blender-5.2.0-linux-x64/blender"))
P3SAM_PY = os.environ.get("P3SAM_PY", "python3")   # a Python with P3-SAM
TARGET_FACES = 250_000

# Blender import of body_v2.glb: Z up, the figure faces +X, the model's left is +Y.
# "Canonical" frame used for views and seeds (same as pipeline/gen/prep.py): +X = model's left, -Y = front, +Z up.
# It is a rotation about Z, so labels never depend on it.
def to_canon(P):
    P = np.asarray(P, np.float64)
    return np.stack([P[..., 1], -P[..., 0], P[..., 2]], -1)


def from_canon(P):
    P = np.asarray(P, np.float64)
    return np.stack([-P[..., 1], P[..., 0], P[..., 2]], -1)


def edges_of(F):
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    E.sort(1)
    return np.unique(E, axis=0)


def vertex_normals(V, F):
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    N = np.zeros_like(V)
    for k in range(3):
        np.add.at(N, F[:, k], fn)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)


def smooth_operator(n, E):
    import scipy.sparse as sp
    A = sp.coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n)).tocsr()
    deg = np.asarray(A.sum(1)).ravel()
    return sp.diags(1.0 / np.maximum(deg, 1)) @ A


def laplacian_smooth(V, M, iters, lam=0.6):
    P = V.copy()
    for _ in range(iters):
        P = P + lam * (M @ P - P)
    return P


def label_colour(i, name):
    """Stable, distinct-ish colour per label; neighbours in the list differ in hue."""
    import colorsys
    if name in ("other", "unlabeled_groin"):
        return (0.30, 0.30, 0.32)
    if name.startswith("hand"):
        return (0.55, 0.52, 0.48)
    h = (i * 0.61803398875) % 1.0
    s = 0.55 + 0.35 * ((i * 7) % 3) / 2
    v = 0.70 + 0.25 * ((i * 5) % 2)
    return colorsys.hsv_to_rgb(h, s, v)
