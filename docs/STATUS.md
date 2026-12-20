# Status: what is done, what is not, what needs an expert

Last full verification: 2026-12-20, on the body built from `source/own/`.

## Verified

| Area | Evidence |
|---|---|
| Built GLBs (web high + mobile, native mobile) | `npm test`: node ids match `muscles.json`, hierarchy, one shared skin with the 54-bone joint set, max 4 influences, triangle and size budgets, web meshopt vs native quantized |
| Rig and 12 clips | `npm test`: every clip loads, loops, keeps bone lengths, stays above the floor; planted feet and hands hold within 3 mm; the body stands in the neutral pose by default |
| Data | `npm test`: ids, sides, complete texts, groups, regions, 35 exercises and 55 variations with valid ids and one role each, every exercise shows a primary muscle, stand-ins have meshes, `dist/` data equals `data/` |
| Engine | `npm test` (headless, real body): camera presets and exercise switches reframe after a close-up, focus follows the pose, deep muscles get the deep style on their cover, primary styling wins on a cover |
| In the browser | `npm run check:browser`: Chrome loads `dist/` in the engine and the web explorer without page errors; screenshots of squat, pull-up with the rhomboids striped, a deadlift framed after a close-up, a still image read from the canvas |
| Fresh clone | `git clone` + `npm ci` + `./build.sh` + `npm test` pass without any file from outside the repo |

## Not verified

- **The React Native view has never been run.** `MuscleExplorerView` is type-checked and was bundled by
  `expo export` with the previous model, but no device or simulator has shown it. Expect GL context and
  asset-loading fixes on first launch.
- **No measurement on phone hardware.** Frame rate, load time and memory on real devices are unknown. The
  mobile file (185k triangles) is a budget, not a result.
- **The Fitnit web and iOS repos** have not been synced with this model (`npm run sync` was not run).

## Incomplete

- **Shoulder and armpit.** The surface tears in the armpit at about 90° of abduction and forms a lump at the
  shoulder at about 170°. Better weights around the axilla or corrective shapes are the next step
  (`blender -b -P pipeline/rom.py` shows both).
- **Hands** are a placeholder: rigid on the hand bone, no finger motion, grips do not close.
- **No equipment.** Bars, benches and dumbbells are not modelled. `clips.json` names the props each clip expects.
- **Muscles do not bulge**: they keep their shape and ride the bones.
- **Lighting**: baked ambient occlusion, a screen-space curvature term and a blob contact shadow; no shadow maps.
- **Library mapping.** `librarySlugs` is empty on all 35 exercises; other exercises highlight by region slug.

## Needs expert anatomical or biomechanical review

Nothing in this repo has been reviewed by an anatomist, a physiotherapist or a coach.

1. **Muscle borders on the mesh.** The split is automatic plus hand-placed seeds. Known weak spots: the heads of
   pectoralis major, deltoid, trapezius and biceps (no groove on the mesh), the forearm flexors and extensors,
   the inner arm and inner thigh, the lower back (labelled longissimus, really fascia over the erector spinae).
   The biceps long head is too narrow and teres major sits too far medial. `source/own/labels/report.md`.
2. **Stand-ins for muscles without a mesh** (`COVER` in `pipeline/metadata.py`, table in `docs/PIPELINE.md`):
   which visible muscle a deep muscle is drawn on, and whether it lies under it or beside it.
3. **Layer assignment.** Superficial vs deep in `data/src/muscle-ids.tsv` is a judgement call.
4. **Exercise roles.** The mapping follows standard kinesiology texts but was written from memory. The `sources`
   strings in `data/exercises.json` were not checked against the books and should not be shown as citations.
   Debatable calls: erectors as primary in the deadlift; elbow flexors secondary in pull-ups and rows;
   supraspinatus primary in lateral raises; rectus abdominis primary in hanging leg raises; gluteus maximus as
   the only primary in the hip thrust; sternocostal pec demoted on incline and close-grip presses; unilateral
   exercises mapped to both sides.
5. **Animations** are built from kinematic targets, not motion capture, and were checked by eye. A coach should
   review technique, especially deadlift setup and squat depth.
6. **Descriptions, origins, insertions and actions** in `data/src/muscle-info.json` were written from general
   anatomical knowledge without checking each entry against a reference text.
7. **Joint centres and skin weights** are measured from the surface (cross-sections and part distances), not
   from a skeleton.
8. **One body.** A single generated adult body; it does not represent variation in sex, size or proportion.

### Muscles flagged for review

`review: true` in `data/muscles.json`. Most of them have no mesh on this body but appear in lists and search.

| id | Note |
|---|---|
| `risorius` | Highly variable muscle: often thin, sometimes absent, and its fascial origin differs between individuals and sources. |
| `scalenus_medius` | Vertebral levels of origin differ between textbooks (Gray's: C2-C7, sometimes C1; Moore's lists fewer levels). Gray's version given. |
| `scalenus_posterior` | Vertebral levels of origin differ between textbooks (C4-C6 in Gray's, C5-C7 in others); the muscle is sometimes blended with scalenus medius or absent. |
| `pectoralis_major_abdominal` | Named as a separate part in Terminologia Anatomica, but it is small and variable and many texts fold it into the sternocostal head. |
| `internal_intercostals` | The exact breathing roles of the intercostal parts are still debated; actions follow the standard Moore's account (interosseous part expiratory, interchondral part inspiratory). |
| `spinalis_cervicis` | Inconstant muscle: often poorly developed or absent, and its attachment levels vary between individuals and textbooks. |
| `spinalis_capitis` | Rarely a distinct muscle; most texts describe it as inseparable from semispinalis capitis, so the attachments given are those of the blended muscle. |
| `serratus_posterior_superior` | Function is debated: the classic rib-elevating role in inhalation is not well supported, and Moore's suggests a mainly proprioceptive role. |
| `serratus_posterior_inferior` | Function is debated: the classic rib-depressing role in breathing is not well supported, and Moore's suggests a mainly proprioceptive role. |
| `palmaris_longus` | Anatomically variable: absent on one or both sides in roughly 15% of people (rate varies by population), with no meaningful loss of grip strength. |
| `flexor_pollicis_brevis` | The deep head is variable in size, attachments and nerve supply, and sources describe its origin differently; Gray's version given. |
| `palmar_interossei` | Counted as three muscles in Moore's and four in Gray's (which adds a small slip to the thumb); described here as three. |
| `pyramidalis` | Variable muscle, absent on one or both sides in roughly 20% of people; its functional significance is unclear, so only one action is listed. |
| `plantaris` | Variable muscle, absent in roughly 5-20% of limbs depending on the study; its tendon insertion also varies (separate on the calcaneus or fused with the Achilles tendon). |
| `fibularis_tertius` | Variable muscle: absent in a minority of people (commonly quoted around 5-10%) and often regarded as a detached part of extensor digitorum longus. |
