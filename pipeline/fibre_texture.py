"""Tileable muscle-fibre detail: assets/textures/fibre_{albedo,normal}.png. Needs numpy, Pillow.

U runs across the fibres (one tile = 40 mm), V along them (120 mm). Built in frequency space, so it tiles exactly:
fascicles about 1.5-4 mm wide that split and merge along their length, with fine fibres inside them.
"""
import os
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = 1024
TILE = (0.040, 0.120)
rng = np.random.default_rng(7)
kx = np.fft.fftfreq(N, 1 / N)[None, :]; ky = np.fft.fftfreq(N, 1 / N)[:, None]


def band(lo, hi, along):
    """Noise with `lo`..`hi` cycles across the tile and at most ~`along` cycles along it."""
    a = np.exp(-(np.log(np.maximum(np.abs(kx), .5) / np.sqrt(lo * hi)) / np.log(hi / lo) * 1.7) ** 2) * np.exp(-(ky / along) ** 2) * (np.abs(kx) > .5)
    n = np.fft.ifft2(a * np.exp(2j * np.pi * rng.random((N, N)))).real
    return n / n.std()


fasc = band(9, 22, 2.2); fine = band(45, 110, 5); micro = band(140, 300, 12); blot = band(1, 5, 2)
ridge = 1 - np.clip(np.abs(fasc), 0, 1.6) / 1.6                       # dark, narrow seams where neighbouring fascicles meet
seam = np.clip((ridge - .80) / .20, 0, 1) ** 1.5
height = np.tanh(np.abs(fasc) * 1.1) * 1.0 + fine * .13 + micro * .05
val = .90 - .30 * seam + .045 * fine + .025 * micro + .045 * np.tanh(blot)
alb = np.stack([val * 1.02, val * (1 - .05 * seam) - .010 * np.tanh(blot), val * (1 - .03 * seam) - .012 * np.tanh(blot)], -1)
scale = .00022                                                         # metres of relief per unit of height
dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * scale / (2 * TILE[0] / N)
dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * scale / (2 * TILE[1] / N)
nrm = np.stack([-dx, -dy, np.ones_like(dx)], -1); nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
nrm[..., 1] *= -1 if False else 1                                      # row 0 = V 0 once flipped below (OpenGL convention)
os.makedirs(os.path.join(ROOT, "assets", "textures"), exist_ok=True)
to8 = lambda a: (np.clip(a, 0, 1) * 255 + .5).astype(np.uint8)
Image.fromarray(to8(alb)[::-1]).save(os.path.join(ROOT, "assets", "textures", "fibre_albedo.png"))
Image.fromarray(to8(nrm * .5 + .5)[::-1]).save(os.path.join(ROOT, "assets", "textures", "fibre_normal.png"))
print("[texture] wrote", N, "px tiles; mean albedo", alb.mean((0, 1)).round(3), "max slope", np.abs(dx).max().round(2))
