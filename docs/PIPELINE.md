# How the model is built

`./build.sh` turns `source/own/` into `dist/` and `data/muscles.json`, `data/clips.json`. Intermediate files go
to `build/body/` (not committed). The full run takes about 3 minutes on a desktop; `./build.sh N` starts at
stage N and reuses the earlier outputs.

```
./build.sh                      # everything
./build.sh 7                    # new labels in source/own/labels: labels + export only (about 1 minute)
npm run build:data              # only data/*.json and their copies in dist/ (no Blender)
npm test
npm run check:browser           # headless Chrome screenshots -> build/shots/
blender -b -P pipeline/rom.py   # skin-weight range-of-motion renders -> build/body/rom/
```

| Stage | Script | Output in `build/body/` |
|---|---|---|
| 1 prep | `prep.py` (Blender) | `body.npz`: the surface turned to face -Y, 1.75 m tall, soles on z = 0; `transform.json` |
| 2 LODs | `lods.py` (Blender) | `lod_high.npz` (480k tris), `lod_mobile.npz` (185k), baked ambient occlusion per vertex |
| 3 joints | `landmarks.py` | `landmarks.json`, `landmarks.png`: joint centres from cross-sections of the surface |
| 4 skin | `skin.py` | `weights_*.npz`: computed skin weights (method in the docstring), transferred to the LODs |
| 5 rig | `rig.py` (Blender) | `rigged.blend`: a 54-bone humanoid rig with twist chains, bound in the mesh's A-pose |
| 6 clips | `animate.py` + `clips.py` (Blender) | `master.blend`, `clips.json`: the 12 clips solved on this skeleton |
| 7 labels | `labels.py` | `labels_*.npz`: muscle labels from `source/own/labels` on the LOD faces, tendon feathering |
| 8 export | `export.py`, `metadata.py`, `scripts/optimize.mjs`, `scripts/assemble.mjs` | `export/`, then `dist/` and `data/` |

`common.py` holds the paths, `muscles.py` reads the muscle table (`data/src/muscle-ids.tsv`), `preview.py`
draws debug views without Blender.

## What the model is

- **One surface layer, no skeleton mesh.** `muscles.json` carries
  `"asset": {"layers": ["superficial"], "skeleton": false}`; the engine (`explorer.capabilities`) then ignores
  layer filters and the web explorer hides the layer switch.
- **Muscles without a mesh.** Deep muscles and anything the split could not separate have `"mesh": false`.
  Where a visible muscle is a fair proxy, `"standIn"` names it and `"standInRelation"` says whether it covers
  the muscle (`under`) or is the nearest visible surface (`beside`). The table is `COVER` in
  `pipeline/metadata.py`. The viewer draws these in the deep style (stripes) and labels them; see the table
  below. `build/body/missing.json` lists every exercise muscle without a mesh after a build.
- **Non-muscle surface** (hands, groin, bone and tendon plates the split left as `other`) is one node
  `body_surface`, `fitnit_kind: "surface"`: drawn and dimmed like the muscles, never selectable.
- **Connective tissue** (scalp aponeurosis, iliotibial tract, calcaneal tendon) is selectable and has a muted
  tendon tone that fades in from the muscle colour over 2 cm at its borders (`labels.py` `FEATHER`,
  `export.py` `TENDON`).
- **Bind pose vs rest pose.** The mesh is bound in its own A-pose. `optimize.mjs` writes the neutral stance
  (arms hanging, palms forward) into the joint nodes, so the model stands naturally when no clip plays.
  Geometry in `muscles.json` is measured in that stance.
- **Clips are code.** `clips.py` defines each clip as a pose function of the rep progress plus a timing curve, and
  a two-bone IK solver keeps planted feet and hands in place. `animate.py` adapts them to this body: the bind
  pose, the neutral stance, and reach. Prone clips pitch slightly lower so the hands reach the floor, the
  pull-up bar comes down a few millimetres, and where a bar position is out of reach (bench press, deadlift)
  the arm straightens instead (`build/body/retarget.json`).
- **Hands are rigid** on the Hand bone (finger bones exist but carry no weight), pending a better hand mesh.

## The runtime files

| File | Size | Triangles |
|---|---|---|
| `dist/site/anatomy/body.high.glb` (meshopt) | 3.8 MB | 480k |
| `dist/site/anatomy/body.mobile.glb` (meshopt) | 2.1 MB | 185k |
| `dist/app/anatomy/body.mobile.glb` (quantized, no WebAssembly needed) | 4.6 MB | 185k |
| `*/clips/<id>.glb` | 21-71 KB each | - |

All meshes share one skin, so the runtime uses one skeleton and one bone texture. Every muscle node carries
`extras` (`fitnit_id`, `fitnit_group`, `fitnit_layer`, `fitnit_side`, `fitnit_kind`) and sits under
`Human > Muscles > group_<group>`.

## The muscle labels

`source/own/labels/` is the output of `pipeline/split/split_v2.py all` on `source/own/body_v2.glb`: seeds per
muscle placed by eye on gridded views (`seeds_v2.py`), groove-weighted region growing, then a graph cut. One
step uses P3-SAM on a GPU (set `P3SAM_PY`, `P3SAM_DEMO`, `P3SAM_WEIGHTS`); if it fails the split carries on
without it. Scratch files go to `build/split/`. After a new split, run `./build.sh 7`.
`source/own/labels/report.md` has the per-muscle statistics and the split's known problems.

## Exercise muscles without a mesh

33 muscles named in `data/exercises.json` have no mesh on this body. The relation is anatomy from general
references, not measured, and is part of what needs expert review.

| Drawn on (deep style) | Under it | Next to it |
|---|---|---|
| adductor_longus | | pectineus |
| biceps_brachii_short_head | coracobrachialis | |
| biceps_femoris_long_head | biceps_femoris_short_head | |
| external_oblique | internal_oblique, transversus_abdominis | |
| flexor_carpi_radialis | flexor_digitorum_superficialis, flexor_pollicis_longus | |
| flexor_carpi_ulnaris | flexor_digitorum_profundus | |
| gastrocnemius_lateral_head | plantaris | |
| gastrocnemius_medial_head | popliteus | |
| gluteus_medius | gluteus_minimus | |
| longissimus_thoracis | multifidus, quadratus_lumborum | iliocostalis_lumborum, iliocostalis_thoracis, spinalis_thoracis |
| pectoralis_major_sternocostal | pectoralis_minor | |
| rectus_femoris | vastus_intermedius | |
| scalenus_medius | | scalenus_anterior |
| soleus | flexor_digitorum_longus, flexor_hallucis_longus, tibialis_posterior | |
| sternohyoid | longus_capitis, longus_colli | |
| teres_major | subscapularis | |
| trapezius_middle | rhomboid_major, rhomboid_minor | |
| trapezius_upper | supraspinatus | |
| triceps_brachii_long_head | triceps_brachii_medial_head | |
| (not drawn) | psoas_major, iliacus, abductor_hallucis, flexor_digitorum_brevis | |

Choices worth knowing:

- **Psoas major and iliacus are not drawn.** They lie inside the abdomen and pelvis and reach the surface only
  for a few centimetres in the femoral triangle, which the split does not label. They used to be drawn on
  sartorius, which crosses that spot but is a different muscle with a different action; showing nothing and
  naming them in the list is less misleading.
- **The longus colli and capitis** lie on the front of the cervical spine behind the larynx and trachea, so they
  are drawn under the sternohyoid (the front strap muscle) rather than the sternocleidomastoid.
- **The erector spinae** shows on this mesh as one column labelled longissimus thoracis, so iliocostalis and
  spinalis are "next to" it; multifidus and quadratus lumborum lie under it.
- If an exercise's own primary muscle is the cover, primary styling wins and no stripes are drawn on it; the list
  (`describeHighlights()`) still names the deep muscle.
