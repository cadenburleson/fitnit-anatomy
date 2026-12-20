# Source files of the body

Everything `./build.sh` needs. Nothing here is derived from a third-party anatomy model or scan.

| File | What it is |
|---|---|
| `body_v2.glb` | The écorché surface (one fused mesh, about 416k vertices, A-pose, untextured), exactly as generated. |
| `labels/work.ply` | The same surface merged and decimated to 249,868 triangles, in the frame of a plain Blender import of `body_v2.glb`. |
| `labels/face_labels.npy` | int32, one label index per triangle of `work.ply` (-1 = none). |
| `labels/labels.json` | `{"labels": [{"index", "id", "side"}]}`: muscle id from `data/src/muscle-ids.tsv`, side `l`/`r`/`mid`. |
| `labels/report.md` | How the labels were made, per-muscle statistics and the known problems of the split. |

## Where body_v2.glb comes from

1. Four reference views (front, back, left, right) of an écorché figure in an A-pose were generated as images
   for this project.
2. Tripo H3.1 (multiview-to-3D, untextured, detailed geometry) turned them into this mesh, run through a paid
   fal.ai account (`pipeline/gen/fal3d.py`). Under the providers' terms the output belongs to the account holder.

It is released with the rest of the assets under CC BY 4.0 (see `LICENSE-ASSETS.md`).

## The labels

`pipeline/split/split_v2.py all` writes `labels/` from `body_v2.glb`: hand-placed seeds per muscle, a groove-
weighted region growth and a graph cut (method and caveats in `labels/report.md`). One optional step uses
P3-SAM on a GPU; without it the split still runs, with slightly different borders. The labels are committed so
that a build does not need any of this: `./build.sh` reads them as they are.
