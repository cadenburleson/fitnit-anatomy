"""Overlay a labelled 50 px grid on view_<name>.png -> grid_<name>.png.  python3 pipeline/gen/grid.py <dir> [names]"""
import sys
import glob
import os
from PIL import Image, ImageDraw

d = sys.argv[1]
names = sys.argv[2:] or [os.path.basename(p)[5:-4] for p in glob.glob(f"{d}/view_*.png")]
for name in names:
    im = Image.open(f"{d}/view_{name}.png").convert("RGB")
    dr = ImageDraw.Draw(im)
    for k in range(0, 1201, 50):
        col = (90, 200, 255) if k % 100 == 0 else (55, 85, 105)
        dr.line([(k, 0), (k, 1200)], fill=col, width=1)
        dr.line([(0, k), (1200, k)], fill=col, width=1)
        if k % 100 == 0:
            dr.text((k + 2, 2), str(k), fill=(255, 255, 0))
            dr.text((2, k + 2), str(k), fill=(255, 255, 0))
    im.save(f"{d}/grid_{name}.png")
print("grids:", " ".join(sorted(names)))
