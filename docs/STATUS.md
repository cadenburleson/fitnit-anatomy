# Status: what is done, what is not, what needs an expert

Last full verification: 2026-12-24, on the BodyParts3D body.

## Verified

| Area | Evidence |
|---|---|
| Built GLBs (body and deep; web high + mobile, native mobile) | `npm test`: node ids match `muscles.json`, right layer in the right file, hierarchy, one shared skin with the 54-bone joint set, max 4 influences, triangle and size budgets, web meshopt vs native quantized |
| Rig and 12 clips | `npm test`: every clip loads, loops, keeps bone lengths, stays above the floor; planted feet and hands hold within 3 mm; the body stands in the neutral pose by default |
| Skin weights | `pipeline/rom.py`: 66 renders over about 35 poses, checked by eye |
| Data | `npm test`: ids, sides, complete texts, groups, regions, 35 exercises and 55 variations with valid ids and one role each, `dist/` data equals `data/` |
| Engine | `npm test` (headless, real body): camera framing, focus follows the pose, deep muscles load on demand and show through the surface, bellies swell when they shorten |
| In the browser | `npm run check:browser`: Chrome loads `dist/` in the engine and the web explorer without page errors |
| Renders | `pipeline/render.py`: stills of the exercises and an MP4 of the custom workout `examples/leg-day.json` |

## Not verified

- **The React Native view has never been run** on a device or simulator. Expect GL context and asset-loading fixes on
  first launch.
- **No measurement on phone hardware.** Frame rate, load time and memory on real devices are unknown.
- **The Fitnit web and iOS repos** have not been synced with this model (`npm run sync` was not run).

## Incomplete

- **Extreme shoulder and spine poses.** With the arm straight overhead the muscles behind the shoulder crease, and a strong
  trunk twist creases the lumbar fascia.
- **Animated exercises.** 9 of the 35 exercises have a clip; the others show their muscles on the standing body.
- **Equipment** (bar, dumbbells, bench, pull-up bar) appears in the Blender renders, not in the interactive viewer.
- **Lighting** in the viewer: baked occlusion, a curvature term and a blob contact shadow; no shadow maps.
- **Library mapping.** `librarySlugs` is empty on all 35 exercises; other exercises highlight by region slug.

## Needs expert anatomical or biomechanical review

Nothing in this repo has been reviewed by an anatomist, a physiotherapist or a coach.

1. **Muscle shapes.** Bones and most muscles follow BodyParts3D; surfaces were smoothed and bellies enlarged. These 27
   were modelled here from textbook attachments (`pipeline/model_missing.py`) and need the closest look: latissimus dorsi, rectus
   abdominis, pyramidalis, linea alba, internal oblique, transversus abdominis, quadratus lumborum, multifidus, dorsal
   interossei of the foot, extensor digitorum brevis, epicranial aponeurosis, frontalis, occipitalis, temporalis, masseter,
   buccinator, orbicularis oculi and oris, procerus, nasalis, mentalis, risorius, zygomaticus major and minor, levator labii
   superioris, depressor labii inferioris, depressor anguli oris. The external oblique was trimmed to fit.
2. **Tendon and belly areas** are derived from local thickness, and fibre directions from a field between origin and
   insertion; pennate muscles are simplified.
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
7. **One body.** An adult man with added muscle bulk; it does not represent variation in sex, size or proportion.

### Muscles flagged for review

`review: true` in `data/muscles.json`. 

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
