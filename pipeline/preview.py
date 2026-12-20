"""Debug views without Blender: orthographic z-buffered triangle raster of a mesh, with optional per-vertex
colours, markers and line segments. Used to check landmarks, weights and labels by eye.

    from preview import render, sheet
    img = render(V, F, view="front", colors=None, markers=[(xyz, (r,g,b))], segs=[(a, b, (r,g,b))])
"""
import numpy as np
from PIL import Image, ImageDraw

DIRS = {"front": (0, -1, 0), "back": (0, 1, 0), "left": (1, 0, 0), "right": (-1, 0, 0),
        "q": (0.6, -0.8, 0.15), "qb": (0.6, 0.8, 0.15), "top": (0, -0.01, 1), "qt": (0.5, -0.6, 0.6)}


def _basis(view):
    d = np.array(DIRS[view] if isinstance(view, str) else view, float)
    d /= np.linalg.norm(d)
    up = np.array([0, 0, 1.0]) if abs(d[2]) < 0.95 else np.array([0, 1.0, 0])
    v = -d                       # camera sits at +d and looks along v
    r = np.cross(v, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, v)
    return d, r, u / np.linalg.norm(u)


def render(V, F, view="front", res=700, center=None, scale=None, colors=None, markers=(), segs=(), bg=(14, 14, 16)):
    V = np.asarray(V, float)
    d, r, u = _basis(view)
    if center is None:
        center = 0.5 * (V.min(0) + V.max(0))
    if scale is None:
        scale = 1.05 * max(np.ptp(V @ r), np.ptp(V @ u))
    px = res / scale
    sx = (V - center) @ r * px + res / 2
    sy = res / 2 - (V - center) @ u * px
    sz = (V - center) @ d                                  # larger = closer to camera
    tri = F
    fn = np.cross(V[tri[:, 1]] - V[tri[:, 0]], V[tri[:, 2]] - V[tri[:, 0]])
    fn /= np.linalg.norm(fn, axis=1, keepdims=True) + 1e-12
    light = np.array([0.3, 0.5, 0.8])
    light = light[0] * r + light[1] * u + light[2] * d
    light /= np.linalg.norm(light)
    shade = 0.25 + 0.75 * np.clip(fn @ light, 0, 1)
    vis = fn @ d > 0
    # rasterise triangle centroids + vertices as splats (dense meshes: good enough for checking)
    img = np.zeros((res, res, 3), float)
    img[:] = bg
    zbuf = np.full((res, res), -1e9)
    if colors is None:
        col = np.tile(np.array([[205, 150, 140]], float), (len(tri), 1))
    else:
        c = np.asarray(colors, float)
        col = c[tri].mean(1) if len(c) == len(V) else c
        if col.max() <= 1.0:
            col = col * 255
    col = col * shade[:, None]
    ids = np.nonzero(vis)[0]
    for w in (np.array([1 / 3, 1 / 3, 1 / 3]), np.array([0.6, 0.2, 0.2]), np.array([0.2, 0.6, 0.2]), np.array([0.2, 0.2, 0.6])):
        x = (sx[tri[ids]] * w).sum(1)
        y = (sy[tri[ids]] * w).sum(1)
        z = (sz[tri[ids]] * w).sum(1)
        xi, yi = np.round(x).astype(int), np.round(y).astype(int)
        ok = (xi >= 0) & (xi < res) & (yi >= 0) & (yi < res)
        xi, yi, z, k = xi[ok], yi[ok], z[ok], ids[ok]
        order = np.argsort(z)          # far first, near overwrite
        xi, yi, z, k = xi[order], yi[order], z[order], k[order]
        better = z > zbuf[yi, xi]
        zbuf[yi[better], xi[better]] = z[better]
        img[yi[better], xi[better]] = col[k[better]]
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(im)
    proj = lambda p: ((np.asarray(p) - center) @ r * px + res / 2, res / 2 - (np.asarray(p) - center) @ u * px)
    for a, b, c in segs:
        dr.line([proj(a), proj(b)], fill=tuple(c), width=2)
    for p, c in markers:
        x, y = proj(p)
        dr.ellipse([x - 3, y - 3, x + 3, y + 3], fill=tuple(c))
    return im


def sheet(images, cols, path, labels=None):
    w, h = images[0].size
    rows = (len(images) + cols - 1) // cols
    out = Image.new("RGB", (cols * w, rows * h), (0, 0, 0))
    dr = ImageDraw.Draw(out)
    for i, im in enumerate(images):
        out.paste(im, ((i % cols) * w, (i // cols) * h))
        if labels:
            dr.text(((i % cols) * w + 6, (i // cols) * h + 4), labels[i], fill=(120, 255, 160))
    out.save(path)
    return path


if __name__ == "__main__":
    # python3 pipeline/preview.py --sheets <dir>: tile the renders listed in <dir>/files.txt into sheet_<n>.png
    # (rom.py calls this, because Blender's Python has no Pillow)
    import os
    import sys
    d = sys.argv[sys.argv.index("--sheets") + 1]
    files = [l for l in open(os.path.join(d, "files.txt")).read().split("\n") if l]
    for i in range(0, len(files), 12):
        chunk = files[i:i + 12]
        ims = []
        for fp in chunk:
            im = Image.open(fp).convert("RGB")
            im.thumbnail((400, 400))
            ims.append(im)
        sheet(ims, 4, os.path.join(d, f"sheet_{i // 12}.png"), [os.path.basename(f)[:-4] for f in chunk])
    print(f"[sheets] {len(files)} renders -> {d}")
