# v2 muscle split: report

Split of the AI-generated écorché `source/own/body_v2.glb` into named surface muscles. Built only from
the mesh, hand-placed seeds and public-domain anatomy plates (Gray's, Albinus). No third-party 3D model
data was used.

## Reproduce

```sh
python3 pipeline/split/split_v2.py all      # needs numpy, scipy, trimesh, fast_simplification, PyMaxflow, Pillow
```

This takes about 5 minutes. P3-SAM needs about 4 GB on one GPU; if it fails, the run carries on without it.
Scratch files go to `build/split/scratch` (override with `FITNIT_SCRATCH`; `P3SAM_PY` names a Python with
P3-SAM installed, `BLENDER` the Blender binary). The steps can also be
run one at a time; see the docstring of `pipeline/split/split_v2.py`. `split_v2.py qa` draws the
seeds over label-coloured copies of the seed views, for editing `seeds_v2.py`.

## Outputs (source/own/labels)

- `work.ply`: the labelled mesh, 249,868 faces, in the coordinates of a plain Blender import of body_v2.glb (Z up, figure faces +X, the model's left is +Y, about 0.98 tall). It is the merged import, decimated with fast_simplification.
- `face_labels.npy`: int32, one label index per face of work.ply.
- `labels.json`: `{"labels": [{"index", "id", "side"}]}`. Muscle ids come from data/src/muscle-ids.tsv, with `side` `l`/`r`. `hand_l`/`hand_r`, `unlabeled_groin` and `other` are `mid`, except the hands, which are l/r. `other` holds bone and tendon surface (clavicles, knees, tibia, ankle bands), the feet and face features.
- `build/split/renders/` (not committed): colour-coded renders (front, back, left, right, close-ups of torso, head, arm and leg). `renders/annotated/` has the same images with every visible patch named.
- `build/split/stats.json` (not committed): per-label faces, area, patch and crumb counts, plus the summary numbers below.

## Method

A seam-cut segmentation (groove-weighted region growing, then a graph cut) applied to muscles:

1. **Grooves.** For each vertex, the depth below a heavily smoothed copy of the surface, minus a local average.
   The sculpted fibre striations are smoothed out first, and the field is averaged with its mirror image.
2. **Region prior.** 1-5 seed pixels per muscle (left side, mirrored) on gridded orthographic views
   (`seeds_v2.py`), placed against the Gray's/Albinus and Wikimedia public-domain plates. A multi-source
   Dijkstra over the faces, with a steep cost for stepping through a groove, grows every seed at once.
3. **Graph cut.** Potts alpha-expansion. The unary is the squared distance from the label's grown region
   (4 mm scale), and seed faces are hard. The pairwise term is the cut length, cheap in grooves, on concave
   creases and on P3-SAM segment borders, and expensive across smooth surface.
4. **Clean-up.** Saw-tooth triangles are absorbed. A patch of a label that is not its largest piece joins
   its longest-border neighbour, unless it carries a seed.

## Summary

- Labels: 140 (muscles counted per side, plus hands, groin and other).
- Faces with a label other than `other`/hands: 184,912 of 249,868.
- Cut length 24.1 m (model units). 64% of it lies in a detected groove. The rest is mostly the no-groove splits listed under known problems.
- Crumbs (extra patches under 4 cm² of a label): 0.
- Left/right agreement: 87% of surface area has the mirrored label at its mirror point.

## Labelled muscles

Faces and areas are per side, as left / right. Area is in cm² of the 0.98-unit model. `ex` is how many
exercises in data/exercises.json use the muscle.

| id | faces L / R | area L / R (cm²) | patches L / R | ex |
|---|---|---|---|---|
| frontalis | 830 / 758 | 14.34 / 16.18 | 1 / 1 | 0 |
| occipitalis | 1196 / 1214 | 22.07 / 27.4 | 1 / 1 | 0 |
| epicranial_aponeurosis | 1741 / 1267 | 35.95 / 34.79 | 1 / 2 | 0 |
| temporalis | 2055 / 1174 | 38.86 / 38.92 | 1 / 1 | 0 |
| masseter | 864 / 607 | 18.58 / 19.42 | 1 / 1 | 0 |
| orbicularis_oculi | 894 / 669 | 16.54 / 13.43 | 1 / 1 | 0 |
| orbicularis_oris | 431 / 192 | 7.95 / 3.51 | 1 / 1 | 0 |
| zygomaticus_major | 1273 / 1475 | 22.88 / 27.64 | 1 / 1 | 0 |
| sternocleidomastoid | 2076 / 1613 | 45.74 / 50.57 | 1 / 1 | 1 |
| sternohyoid | 284 / 507 | 5.99 / 10.12 | 1 / 1 | 0 |
| digastric | 882 / 594 | 15.63 / 10.3 | 1 / 1 | 0 |
| scalenus_medius | 270 / 171 | 5.29 / 5.33 | 1 / 1 | 0 |
| levator_scapulae | 500 / 355 | 10.87 / 12.47 | 1 / 1 | 5 |
| splenius_capitis | 612 / 364 | 11.7 / 11.42 | 1 / 1 | 0 |
| pectoralis_major_clavicular | 1482 / 1001 | 31.65 / 30.75 | 1 / 1 | 7 |
| pectoralis_major_sternocostal | 1939 / 1340 | 43.63 / 40.87 | 1 / 1 | 5 |
| pectoralis_major_abdominal | 888 / 448 | 20.88 / 17.3 | 1 / 1 | 4 |
| serratus_anterior | 1999 / 1234 | 40.68 / 38.35 | 1 / 1 | 6 |
| trapezius_upper | 3254 / 2346 | 73.55 / 75.05 | 1 / 1 | 10 |
| trapezius_middle | 1479 / 1098 | 37.38 / 35.3 | 1 / 1 | 15 |
| trapezius_lower | 777 / 631 | 19.77 / 16.58 | 1 / 1 | 12 |
| latissimus_dorsi | 3421 / 2120 | 98.14 / 101.85 | 1 / 1 | 11 |
| teres_major | 867 / 416 | 23.29 / 20.85 | 1 / 1 | 6 |
| teres_minor | 763 / 392 | 17.2 / 18.2 | 1 / 1 | 6 |
| infraspinatus | 1103 / 633 | 27.5 / 27.52 | 1 / 1 | 12 |
| longissimus_thoracis | 1027 / 1226 | 33.43 / 43.37 | 1 / 1 | 18 |
| deltoid_anterior | 1155 / 718 | 28.82 / 27.09 | 1 / 1 | 12 |
| deltoid_lateral | 1843 / 999 | 47.13 / 47.03 | 1 / 1 | 7 |
| deltoid_posterior | 1698 / 960 | 41.6 / 42.16 | 1 / 1 | 7 |
| biceps_brachii_long_head | 1097 / 698 | 25.07 / 25.83 | 1 / 1 | 8 |
| biceps_brachii_short_head | 2552 / 1587 | 60.74 / 58.53 | 1 / 1 | 9 |
| brachialis | 701 / 389 | 16.12 / 15.39 | 1 / 1 | 8 |
| triceps_brachii_long_head | 804 / 621 | 22.9 / 24.62 | 1 / 1 | 8 |
| triceps_brachii_lateral_head | 1754 / 954 | 39.87 / 39.26 | 1 / 1 | 6 |
| anconeus | 390 / 253 | 10.2 / 10.56 | 1 / 1 | 5 |
| brachioradialis | 2910 / 1767 | 66.18 / 64.13 | 1 / 1 | 7 |
| extensor_carpi_radialis_longus | 370 / 203 | 9.0 / 8.15 | 1 / 1 | 3 |
| extensor_carpi_radialis_brevis | 549 / 385 | 12.99 / 16.67 | 1 / 1 | 3 |
| extensor_digitorum | 1150 / 638 | 29.99 / 28.28 | 1 / 1 | 0 |
| extensor_carpi_ulnaris | 602 / 443 | 17.36 / 18.0 | 1 / 1 | 0 |
| flexor_carpi_radialis | 433 / 321 | 9.04 / 9.38 | 1 / 1 | 5 |
| flexor_carpi_ulnaris | 858 / 613 | 22.28 / 23.73 | 2 / 2 | 3 |
| palmaris_longus | 650 / 436 | 14.51 / 15.17 | 1 / 1 | 0 |
| pronator_teres | 1073 / 637 | 22.49 / 19.94 | 1 / 1 | 0 |
| rectus_abdominis | 3224 / 2970 | 70.06 / 71.87 | 1 / 1 | 20 |
| external_oblique | 5038 / 3124 | 108.73 / 114.19 | 1 / 1 | 19 |
| tensor_fasciae_latae | 2358 / 1368 | 48.5 / 48.26 | 1 / 1 | 2 |
| iliotibial_tract | 2955 / 1565 | 70.63 / 71.66 | 1 / 1 | 0 |
| gluteus_maximus | 4404 / 3005 | 126.5 / 125.94 | 1 / 1 | 14 |
| gluteus_medius | 1858 / 908 | 46.26 / 42.63 | 1 / 1 | 7 |
| rectus_femoris | 1789 / 1184 | 48.32 / 49.88 | 1 / 1 | 10 |
| vastus_lateralis | 2477 / 1493 | 50.5 / 50.83 | 1 / 1 | 10 |
| vastus_medialis | 1641 / 1047 | 40.33 / 40.34 | 1 / 1 | 10 |
| sartorius | 3681 / 2619 | 82.49 / 82.45 | 1 / 1 | 2 |
| gracilis | 1755 / 1705 | 38.81 / 39.03 | 1 / 1 | 1 |
| adductor_longus | 1127 / 987 | 23.48 / 28.29 | 1 / 1 | 1 |
| adductor_magnus | 1004 / 1210 | 24.45 / 23.3 | 1 / 1 | 8 |
| biceps_femoris_long_head | 3859 / 2117 | 96.85 / 90.86 | 1 / 1 | 11 |
| semitendinosus | 1353 / 767 | 39.25 / 40.26 | 1 / 1 | 11 |
| semimembranosus | 2637 / 1950 | 72.08 / 71.41 | 1 / 1 | 11 |
| gastrocnemius_medial_head | 3573 / 2304 | 97.3 / 99.18 | 1 / 1 | 7 |
| gastrocnemius_lateral_head | 1765 / 929 | 50.13 / 48.54 | 1 / 1 | 7 |
| soleus | 2455 / 1451 | 65.62 / 63.31 | 2 / 2 | 5 |
| calcaneal_tendon | 670 / 435 | 22.12 / 23.07 | 1 / 1 | 0 |
| tibialis_anterior | 1343 / 832 | 32.04 / 31.76 | 1 / 1 | 3 |
| extensor_digitorum_longus | 2367 / 1484 | 60.78 / 62.17 | 1 / 1 | 1 |
| fibularis_longus | 1118 / 740 | 27.71 / 31.1 | 1 / 1 | 1 |
| fibularis_brevis | 756 / 380 | 20.44 / 17.58 | 1 / 1 | 1 |

Non-muscle labels:

- `hand_l`: 14,267 faces, 274.64 cm², 1 patch(es)
- `hand_r`: 9,087 faces, 274.45 cm², 1 patch(es)
- `unlabeled_groin`: 3,168 faces, 71.79 cm², 1 patch(es)
- `other`: 41,602 faces, 1045.13 cm², 7 patch(es)

## Not labelled

Superficial in muscle-ids.tsv but not placed on this mesh:

- `zygomaticus_minor` (ex 0): merged into the `zygomaticus_major` cheek region
- `levator_labii_superioris` (ex 0): merged into the `zygomaticus_major` cheek region
- `nasalis` (ex 0): face labelled coarsely: nose is `other`
- `procerus` (ex 0): face labelled coarsely: between the brows is `frontalis`/`other`
- `risorius` (ex 0): merged into the `zygomaticus_major`/`masseter` regions
- `depressor_anguli_oris` (ex 0): chin/lower lip left as `orbicularis_oris`/`other`
- `depressor_labii_inferioris` (ex 0): chin/lower lip left as `orbicularis_oris`/`other`
- `mentalis` (ex 0): chin is `other`
- `omohyoid` (ex 0): thin strap not separable; inside the `sternohyoid`/`scalenus_medius` regions
- `mylohyoid` (ex 0): under-jaw surface labelled `digastric`
- `extensor_digiti_minimi` (ex 0): no visible groove between it and `extensor_digitorum`
- `flexor_digitorum_superficialis` (ex 19): its visible strip (distal, between palmaris and FCU) is tendon-striated on this model; seeds there stay walled in, so that area is in `palmaris_longus`/`flexor_carpi_ulnaris`
- `abductor_pollicis_longus` (ex 0): thumb muscles by the wrist are not separable from `extensor_carpi_radialis_brevis`/`extensor_digitorum`
- `extensor_pollicis_brevis` (ex 0): as abductor_pollicis_longus
- `abductor_pollicis_brevis` (ex 0): hand (replaced later)
- `flexor_pollicis_brevis` (ex 0): hand (replaced later)
- `abductor_digiti_minimi_hand` (ex 0): hand (replaced later)
- `flexor_digiti_minimi_hand` (ex 0): hand (replaced later)
- `lumbricals_hand` (ex 0): hand (replaced later)
- `dorsal_interossei_hand` (ex 0): hand (replaced later)
- `pyramidalis` (ex 0): under the groin plate
- `pectineus` (ex 1): on this model the femoral triangle is covered by the groin plate (`unlabeled_groin`)
- `extensor_hallucis_longus` (ex 0): only its tendon shows; it is inside the `extensor_digitorum_longus`/ankle regions
- `fibularis_tertius` (ex 0): not separable from `extensor_digitorum_longus`
- `abductor_hallucis` (ex 1): feet are one `other` region
- `flexor_digitorum_brevis` (ex 1): feet are one `other` region
- `abductor_digiti_minimi_foot` (ex 0): feet are one `other` region
- `extensor_digitorum_brevis` (ex 0): feet are one `other` region
- `extensor_hallucis_brevis` (ex 0): feet are one `other` region
- `dorsal_interossei_foot` (ex 0): feet are one `other` region
- `linea_alba` (ex 0): not a separate label: left and right `rectus_abdominis` meet in the midline groove

Deep in muscle-ids.tsv, so not visible on a surface model and not labelled (ex = exercise uses):

`buccinator` (0), `sternothyroid` (0), `scalenus_anterior` (1), `scalenus_posterior` (0), `splenius_cervicis` (0), `longus_colli` (1), `longus_capitis` (1), `pectoralis_minor` (1), `subclavius` (0), `external_intercostals` (0), `internal_intercostals` (0), `rhomboid_major` (13), `rhomboid_minor` (7), `supraspinatus` (8), `subscapularis` (6), `iliocostalis_lumborum` (16), `iliocostalis_thoracis` (1), `longissimus_cervicis` (0), `longissimus_capitis` (0), `spinalis_thoracis` (1), `spinalis_cervicis` (0), `spinalis_capitis` (0), `semispinalis` (0), `multifidus` (11), `serratus_posterior_superior` (0), `serratus_posterior_inferior` (0), `coracobrachialis` (2), `triceps_brachii_medial_head` (6), `flexor_digitorum_profundus` (12), `flexor_pollicis_longus` (2), `pronator_quadratus` (0), `supinator` (0), `extensor_pollicis_longus` (0), `extensor_indicis` (0), `opponens_pollicis` (0), `adductor_pollicis` (0), `opponens_digiti_minimi_hand` (0), `palmar_interossei` (0), `internal_oblique` (8), `transversus_abdominis` (17), `quadratus_lumborum` (4), `psoas_major` (3), `iliacus` (3), `piriformis` (0), `gemellus_superior` (0), `gemellus_inferior` (0), `obturator_internus` (0), `obturator_externus` (0), `quadratus_femoris` (0), `gluteus_minimus` (6), `vastus_intermedius` (9), `adductor_brevis` (0), `biceps_femoris_short_head` (1), `plantaris` (1), `tibialis_posterior` (1), `flexor_digitorum_longus` (1), `flexor_hallucis_longus` (1), `popliteus` (1), `quadratus_plantae` (0), `flexor_hallucis_brevis` (0), `adductor_hallucis` (0), `flexor_digiti_minimi_foot` (0), `plantar_interossei` (0), `lumbricals_foot` (0), `diaphragm` (0)

## Known problems

- **Splits with no groove are drawn by the seeds alone.** Pec clavicular/sternocostal/abdominal, the three deltoid
  heads, the three trapezius parts and the two biceps heads have no visible groove between them on this model. Their
  borders run where the seed regions meet, then straightened by the cut. They are plausible but not anatomical
  landmarks. Check them against the plates before relying on exact percentages.
- **Forearm is the weakest region.** The sculpt's forearm grooves are shallow and partly fibre striation. Brachioradialis
  is large (about the radial third of the front). The flexor group (pronator teres, FCR, palmaris, FDS, FCU) and the
  extensor group (ECRL, ECRB, extensor digitorum, ECU, anconeus) are in the right order around the arm, but their
  borders are approximate. FDS is one small seed between palmaris and FCU.
- **Medial upper arm and inner thigh are hard to see in the A-pose.** Triceps long head vs biceps short head on the
  inner arm, and gracilis vs the adductors on the inner thigh, were seeded from half-body views and may be off by a
  centimetre or two.
- **Lower back.** Below the trapezius apex the model shows the thoracolumbar fascia over the erector spinae bulge.
  The diamond is labelled `longissimus_thoracis`, because so many exercises reference it. `iliocostalis_lumborum` is
  not separated from it, and anatomically the surface there is fascia.
- **Face is coarse.** Only the larger facial muscles are labelled. Nose, ears, zygomatic arch, eyelid/eye, chin and lips
  partly go to `other`.
- **Borders follow triangle edges**, so at full zoom they are slightly saw-toothed (about 1 mm triangles). There is
  no sub-triangle re-cut.
- **Left/right symmetry** is enforced through mirrored seeds and a mirrored groove field, but the decimated
  triangulation differs per side. About 87% of the surface area has the mirrored label at its mirror point;
  most of the difference is a few-millimetre shift of borders.
- **Multi-patch labels** (listed in the table) are intended: soleus shows on both sides of the Achilles. Any
  other split comes from a seed on the far side of a groove that the clean-up kept because it held a seed.
- **P3-SAM** only found 13 segments on the whole figure (limbs and trunk). Its borders are a weak cue here, so
  almost every cut is driven by the groove field.

