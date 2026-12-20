# Fitnit Anatomy

A rigged, animated 3D model of the human muscular system for fitness apps, with the data and the viewer to use
it: which muscles an exercise works, by role, shown on a body that performs the exercise. It runs in the browser
(three.js) and in React Native (expo-gl), from the same engine.

- **Model.** An écorché (skinless) body, 1.75 m, generated with an image-to-3D model and then split into 68
  named surface muscles per side (136 selectable meshes), rigged with 54 bones and skinned. 480k triangles
  (web, high) or 185k (mobile).
- **Animation.** 12 clips: idle, T-pose, A-pose, squat, push-up, plank, biceps curl, pull-up, bench press,
  deadlift, shoulder press, lunge. Planted feet and hands hold still within 3 mm.
- **Data.** 164 muscles (names, plain-language names, descriptions, origin, insertion, actions, groups, Fitnit
  region slugs) and 35 exercises with 55 variations, each muscle tagged primary, secondary or stabilizer.
- **Viewer.** Highlights by role, selection, search, isolation, camera presets, playback with phase-aware pulse,
  GPU picking. Web components for pages; a React Native view for apps.

![Squat, deadlift and pull-up in the viewer](docs/img/viewer.png)

The anatomy and the exercise mappings have **not been reviewed by an anatomist or a coach**. Read the
[known issues](#known-issues) before you rely on them.

## Quick start

Needs Node 22 or newer.

```sh
npm install
npm test          # 39 tests: data, the built GLBs, every clip, the engine (about 3 s)
npm run demo      # http://127.0.0.1:5183/  (embed.html: compact viewer, check.html: bare engine)
```

The built model is committed in `dist/`, so none of this needs Blender.

```
source/own/            the generated mesh (body_v2.glb) and its muscle labels
pipeline/              Blender + Python stages that build the model from source/own (build.sh runs them)
pipeline/split/        how the labels were made (needs a GPU for one optional step)
data/exercises.json    exercise -> muscles by role                         (hand-edited)
data/src/              muscle table and texts                              (hand-edited)
data/muscles.json, data/clips.json                                         (generated)
dist/site/anatomy/     what a website serves at /anatomy/   (meshopt GLBs, clips, data)
dist/app/anatomy/      what a React Native app bundles      (quantized GLB, clips, data)
viewer/core/           the engine: three.js, no DOM, runs in browsers and React Native
viewer/web/            <fn-muscle-explorer> and <fn-muscle-viewer> (Lit)
viewer/native/         MuscleExplorerView (expo-gl)
tests/, demo/, scripts/
```

## Building the model

Needs Blender 5.2 (found on the PATH, in /Applications, or set `BLENDER=`), Python 3 with numpy and scipy
(Pillow for the optional debug renders), and Node 22.

| Command | What it does |
|---|---|
| `./build.sh` | Everything from `source/own/` to `dist/` and `data/` (about 3 minutes) |
| `./build.sh 7` | From the muscle labels on (after re-running the split) |
| `npm run build:data` | Only `data/muscles.json`, `data/clips.json` and their copies in `dist/` (seconds; no Blender) |
| `npm test` | Checks data, `dist/` and the engine |
| `npm run check:browser` | Headless Chrome: loads `dist/` in the real engine, plays clips, saves screenshots to `build/shots/` |
| `blender -b -P pipeline/rom.py` | Range-of-motion renders for judging skin weights, in `build/body/rom/` |
| `npm run sync` | Copy engine and `dist/` into the Fitnit web and iOS repos (`../fitnit`, `../fitnitios`) |

`docs/PIPELINE.md` explains each stage, `docs/ADDING.md` how to add exercises, muscles and clips.

## Using the viewer on the web

Serve `dist/site/anatomy/` at `/anatomy/` (or anywhere, with `base-url`). The components import `three`,
`lit` and three's meshopt decoder as bare modules, so use a bundler (Vite, esbuild, webpack).

```html
<script type="module">
  import './viewer/web/fn-muscle-viewer.js';
  import './viewer/web/fn-muscle-explorer.js';
</script>

<fn-muscle-viewer exercise="squat"></fn-muscle-viewer>                       <!-- compact, animated -->
<fn-muscle-viewer muscles="gluteus_maximus,rectus_femoris"></fn-muscle-viewer> <!-- any muscles, as primary -->
<fn-muscle-viewer regions-primary="chest,triceps" regions-secondary="deltoids"></fn-muscle-viewer>
<fn-muscle-explorer></fn-muscle-explorer>                                    <!-- full page; reads ?exercise= and ?muscle= -->
```

Or drive the engine yourself:

```js
import { MuscleExplorer } from './viewer/core/index.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';

const get = (f) => fetch(`/anatomy/data/${f}`).then((r) => r.json());
const [muscles, exercises, clips] = await Promise.all(['muscles.json', 'exercises.json', 'clips.json'].map(get));
const explorer = new MuscleExplorer({ canvas, data: { muscles, exercises, clips },
  assets: { baseUrl: '/anatomy/', lod: 'high', meshoptDecoder: MeshoptDecoder } });
explorer.setSize(canvas.clientWidth, canvas.clientHeight, devicePixelRatio);
await explorer.load();

await explorer.setExercise('squat', { variation: 'squat_front' });  // highlights + camera + clip
explorer.selectMuscle('biceps_brachii_long_head_left', { focus: true });  // node id = one side, base id = both
explorer.setCameraPreset('three_quarter');   // front, back, left, right, three_quarter, three_quarter_back
explorer.pause(); explorer.seek(0.4); explorer.setSpeed(0.25); explorer.resume(); explorer.resetPose();
explorer.isolate(['latissimus_dorsi'], { mode: 'fade' }); explorer.clearIsolation();
const id = explorer.pick(x, y);              // GPU pick at CSS pixels
explorer.on('select', ({ id }) => {});       // also: ready, progress, error, hover, exercise, highlights, playback, frame
explorer.dispose();
```

Types are in `viewer/core/index.d.ts`. `MuscleDatabase` and `ExerciseDatabase` (`viewer/core/data.js`) have no
three.js dependency and work on their own for search, labels and role lookups.

## Using the viewer in React Native

`viewer/native/MuscleExplorerView.tsx` wraps the same engine in an `expo-gl` view with one-finger orbit, pinch
zoom, two-finger pan, tap to select and double tap to zoom. It needs `three`, `expo-gl`, `expo-asset`,
`expo-file-system` and `react-native-gesture-handler`. Bundle `dist/app/anatomy/` (add `glb` to Metro's
`assetExts`) and pass the files by their relative path:

```tsx
const FILES = { 'body.mobile.glb': require('./anatomy/body.mobile.glb'), 'clips/squat.glb': require('./anatomy/clips/squat.glb') /* ... */ };
const DATA = { muscles: require('./anatomy/data/muscles.json'), exercises: require('./anatomy/data/exercises.json'), clips: require('./anatomy/data/clips.json') };

<MuscleExplorerView files={FILES} data={DATA} exercise="squat" insets={{ bottom: 240 }}
  onSelect={(id) => setSelected(id)} onHighlights={(map, items) => setList(items)} />
```

The native files are quantized but not meshopt-compressed, because Hermes has no WebAssembly.
`scripts/sync.mjs` shows how the Fitnit app generates the `require` table.

## Highlighting muscles for your own workouts, images and videos

Any set of muscles can be shown, not only the 35 mapped exercises. Ids are in `data/muscles.json` (base id =
both sides, `_left` / `_right` = one side).

```js
explorer.highlightMuscles({ gluteus_maximus: 'primary', biceps_femoris_long_head: 'secondary', multifidus: 'stabilizer' });
explorer.highlightMuscles(['pectoralis_major_sternocostal', 'triceps_brachii_long_head'], 'primary');
explorer.highlightMuscles(explorer.exerciseDb.highlightsFromRegions(['chest'], ['triceps']));  // Fitnit region slugs
await explorer.playAnimation('deadlift');    // any clip in clips/, or none for the standing pose
```

Some muscles have no mesh of their own on this body (deep ones like the rhomboids, psoas or vastus
intermedius). The viewer draws them as violet stripes on the muscle that covers them and labels them "deep,
under ...". `explorer.describeHighlights()` (also the `items` of the `highlights` event) says for each muscle
whether it has its own mesh, is drawn on a cover, or is not drawn at all, with a ready-made label. Show that
list next to the model so a striped trapezius is not read as "trapezius".

For a still image, pose and frame the model, render, and read the canvas in the same task:

```js
await explorer.playAnimation('squat'); explorer.pause(); explorer.seek(0.45);
explorer.setCameraPreset('left', { duration: 0 });
explorer.update(0);                          // renders this frame now
const png = canvas.toDataURL('image/png');
```

For a video, record the canvas with the browser's `canvas.captureStream(30)` and `MediaRecorder` while a clip
plays; `explorer.setSpeed()` and `explorer.setAutoRotate()` help. Credit the model as below.

## Licence

- Code (pipeline, viewer, scripts, tests, demo): MIT, see `LICENSE`.
- The model, labels, clips and data: CC BY 4.0, see `LICENSE-ASSETS.md`. Credit it as
  "Fitnit Anatomy by Caden Burleson (https://github.com/cadenburleson/fitnit-anatomy), licensed under CC BY 4.0". The same line is in `data/muscles.json`
  (`attribution`).

## Known issues

- **Nobody has reviewed the anatomy or the exercise mappings.** Muscle borders, names, descriptions and the
  primary/secondary/stabilizer roles were written from general knowledge and textbooks without expert review.
  Do not present them as medical or coaching advice. `docs/STATUS.md` lists what most needs a specialist.
- **Armpit tears at about 90° of abduction**: the surface between chest, arm and back stretches and splits when the
  arm is raised to the side.
- **Shoulder lump at about 170°** (arm overhead): the deltoid bunches into a bump instead of wrapping the joint.
- **Biceps long head is too narrow**, and **teres major sits too far toward the spine**: both are borders of the
  automatic split.
- **Hands are a placeholder.** They are rigid on the hand bone, the fingers do not move and grips do not close.
- **Groin** is a plain cover region, not muscle.
- **33 exercise muscles have no mesh.** 29 are drawn striped on a covering or neighbouring muscle; psoas major,
  iliacus, abductor hallucis and flexor digitorum brevis are named but not drawn. The choices are listed in
  `docs/STATUS.md`.
- **Some borders are guesses**: the heads of pectoralis major, deltoid, trapezius and biceps have no visible groove
  on this mesh; the forearm muscles are approximate; the lower back labelled longissimus is mostly fascia.
  See `source/own/labels/report.md`.
- **No equipment.** There are no bars, benches or dumbbells, and on the bench press and deadlift the arms
  straighten where the original clip expected a longer reach.
- **Muscles do not bulge** when they contract, and the clips are hand-built, not motion capture.
- **Not run on a phone yet.** The React Native view is type-checked and bundled but has never been run on a
  device, and frame rate and memory on phones are unmeasured.

## History

Earlier versions of this repo used the Z-Anatomy model (CC BY-SA 4.0). It has been replaced by the generated
body described above, and nothing derived from it remains in the files.
