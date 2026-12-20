"""Experimental: reconstruct a 3D figure from generated reference views with fal.ai image-to-3D models.

    python3 pipeline/gen/fal3d.py <views-dir> <out-dir> [hunyuan|tripo ...]

<views-dir> holds front.png, back.png, left.png, right.png (any missing side view is skipped).
Each model's GLB, preview and raw JSON response are written to <out-dir>/<model>.*

This is how source/own/body_v2.glb was made (Tripo H3.1 through fal.ai, a paid account; the output belongs to
the account holder). It is kept for the record and is not part of the build. It needs a small local helper
module `falclient` (download, fal_key, run_queued), found through FALCLIENT_DIR, which is not in this repo.
"""
import base64
import io
import json
import pathlib
import sys

import os  # noqa: E402
sys.path.insert(0, os.environ.get("FALCLIENT_DIR", "."))
from falclient import download, fal_key, run_queued  # noqa: E402
from PIL import Image  # noqa: E402

MODELS = {
    # Hunyuan3D v3: front + optional back/left/right. $0.225 geometry-only + $0.15 multi-view.
    "hunyuan": ("fal-ai/hunyuan3d-v3/image-to-3d", lambda v: {
        "input_image_url": v["front"],
        **{f"{k}_image_url": v[k] for k in ("back", "left", "right") if k in v},
        "generate_type": "Geometry",
        "face_count": 800000,
    }),
    # Tripo H3.1: [front, left, back, right]. $0.20 untextured + $0.20 detailed geometry.
    "tripo": ("tripo3d/h3.1/multiview-to-3d", lambda v: {
        "image_urls": [v[k] for k in ("front", "left", "back", "right") if k in v],
        "texture": False,
        "pbr": False,
        "geometry_quality": "detailed",
        "face_limit": 800000,
    }),
}


def data_uri(path, max_side=1024):
    im = Image.open(path).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def find_url(obj, keys=("model_glb", "model_mesh")):
    for k in keys:
        if isinstance(obj.get(k), dict) and obj[k].get("url"):
            return obj[k]["url"]
    urls = obj.get("model_urls") or {}
    for k in ("glb", "fbx", "obj"):
        if isinstance(urls.get(k), dict) and urls[k].get("url"):
            return urls[k]["url"]
    raise SystemExit(f"no model url in response: {json.dumps(obj)[:400]}")


def main():
    views_dir, out_dir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    which = sys.argv[3:] or list(MODELS)
    out_dir.mkdir(parents=True, exist_ok=True)
    views = {k: data_uri(views_dir / f"{k}.png") for k in ("front", "back", "left", "right") if (views_dir / f"{k}.png").exists()}
    if "front" not in views:
        raise SystemExit("front.png is required")
    key = fal_key()
    for name in which:
        model, build = MODELS[name]
        print(f"[fal] {name}: {model} with views {sorted(views)}", flush=True)
        result = run_queued(model, build(views), key)
        (out_dir / f"{name}.json").write_text(json.dumps(result, indent=1))
        url = find_url(result)
        ext = ".fbx" if url.split("?")[0].endswith(".fbx") else ".glb"
        download(url, out_dir / f"{name}{ext}")
        for k in ("thumbnail", "rendered_image"):
            if isinstance(result.get(k), dict) and result[k].get("url"):
                download(result[k]["url"], out_dir / f"{name}_preview.png")
        print(f"[fal] {name}: saved {out_dir / (name + ext)}", flush=True)


if __name__ == "__main__":
    main()
