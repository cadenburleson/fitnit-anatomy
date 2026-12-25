# How the model is built

`./build.sh` turns `source/bodyparts3d/` into `dist/` and `data/muscles.json`, `data/clips.json`. Intermediate files go
to `build/body/` (not committed). The full run takes a little over a minute on a recent desktop; `./build.sh N` starts
at stage N and reuses the earlier outputs.

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt      # once
./build.sh                      # everything
./build.sh 7                    # new or changed clips
npm run build:data              # only data/*.json and their copies in dist/ (no Blender, no Python packages)
npm test
npm run check:browser           # headless Chrome screenshots -> build/shots/
blender -b -P pipeline/rom.py   # range-of-motion renders for judging skin weights -> build/body/rom/ (--part i/N to split the work)
```

| Stage | Script | What it does |
|---|---|---|
| 1 model | `model_missing.py` | Models the muscles the source lacks as fibre grids laid on the real layers beneath them |
| 2 refine | `refine.sh`, `refine.py` (Blender) | Rebuilds every muscle as one closed, smooth surface (OpenVDB remesh, crevice closing, Taubin smoothing) |
| 3 fields | `fields.py` | Fibre direction and fibre coordinates, tendon and belly masks, athletic bulk |
| 4 joints | `landmarks.py` | Joint centres, measured on the bones |
| 5 skin | `skin.py` | Skin weights from the distance to the real bones, baked occlusion and colour, both LODs, muscle centre lines |
| 6 rig | `rig.py` (Blender) | The 54-bone humanoid armature with twist chains |
| 7 clips | `animate.py` + `clips.py` (Blender) | Solves the 12 clips on this skeleton -> `master.blend`, `clips.json` |
| 8 export | `export.py` (Blender), `scripts/pack.mjs`, `metadata.py`, `scripts/optimize.mjs`, `scripts/assemble.mjs` | GLBs, measured geometry, compression, `dist/` and `data/` |

Run by hand, results committed: `source_bp3d.py` packs the raw BodyParts3D download into `source/bodyparts3d/anatomy.npz`
(`bp3d_map.py` maps its parts to our muscle ids); `fibre_texture.py` draws `assets/textures/` for the Blender renders.
`common.py` holds the paths, `muscles.py` reads the muscle table, `body_scene.py` skins the body inside Blender.

## What the model is

- **Two muscle layers and a skeleton.** 162 of the 164 listed muscles have their own closed mesh. The two without one
  (`spinalis_cervicis`, `spinalis_capitis`) are inconstant muscles that blend with semispinalis; they are drawn striped
  on it (`COVER` in `metadata.py`).
- **Real joints.** Joint centres come from the bones (fitted heads, condyles, vertebrae), not from the outside surface.
- **Skin weights.** A muscle rides the bones it lies on: weights fall off with the distance to the bone geometry of the
  bones it attaches to (the `bones` column of `data/src/muscle-ids.tsv`). Forearm and upper-arm twist is spread over
  chains of roll bones.
- **Fibres.** TEXCOORD_0 follows the fibres (u across, v along, stored as `uv / 32 + 0.5`). The viewer computes a small
  detail texture at start-up (`viewer/core/fibre.js`), so there is no image to download.
- **Bulge.** Each muscle carries five points along its centre line (`fitnit_line`, in joint space) and COLOR_0 alpha holds
  each vertex's share of the bulge. When the line shortens, the belly swells to keep the muscle's volume.
- **Bind pose vs rest pose.** `optimize.mjs` writes the neutral stance (arms hanging, palms forward) into the joints, so
  the model stands naturally when no clip plays. Geometry in `muscles.json` is measured in that stance.
- **Clips are code.** `clips.py` defines each clip as a pose function of the rep progress plus a timing curve; a two-bone
  IK solver keeps planted feet and hands in place, and `animate.py` adapts them to this body's reach.

## The runtime files

| File | Size | Triangles |
|---|---|---|
| `dist/site/anatomy/body.high.glb` (meshopt): surface muscles + skeleton | 4.9 MB | 550k |
| `dist/site/anatomy/body.mobile.glb` (meshopt) | 2.5 MB | 198k |
| `dist/site/anatomy/deep.high.glb` / `deep.mobile.glb` (meshopt): deep muscles, fetched on demand | 2.4 / 1.3 MB | 230k / 80k |
| `dist/app/anatomy/body.mobile.glb` / `deep.mobile.glb` (quantized, no WebAssembly needed) | 4.7 / 2.3 MB | 198k / 80k |
| `*/clips/<id>.glb` | 21-71 KB each | - |

All meshes in a file share one skin; the viewer binds the deep file to the same skeleton. Every muscle node carries
`extras` (`fitnit_id`, `fitnit_group`, `fitnit_layer`, `fitnit_side`, `fitnit_kind`, `fitnit_line`, `fitnit_thickness`) and
sits under `Human > Muscles > group_<group>`.

## How deep muscles are shown

With the surface layer on display, a deep muscle that an exercise works glows through the muscles above it (drawn only where
something covers it, and faded out on the far side of the body). `setBodyLayer('deep')` or `'all'` shows the layer itself.
