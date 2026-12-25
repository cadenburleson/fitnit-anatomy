# Fitnit Anatomy

A rigged, animated 3D model of the human muscular system for fitness apps, with the data and the viewer to use
it: which muscles an exercise works, by role, shown on a body that performs the exercise. It runs in the browser
(three.js) and in React Native (expo-gl), from the same engine.

- **Model.** Bones and muscles of a real adult body, 1.71 m: 162 muscles as separate meshes (322 with left and right) in a
  surface and a deep layer, over a full skeleton. Built on BodyParts3D, rebuilt as clean surfaces with fibre direction,
  tendons and an athletic build. Rigged with 54 bones, joints measured on the skeleton. Two sizes: 550k and 198k triangles,
  plus the deep layer on demand.
- **Animation.** 12 clips: idle, T-pose, A-pose, squat, push-up, plank, biceps curl, pull-up, bench press,
  deadlift, shoulder press, lunge. Planted feet and hands hold still within 3 mm, and muscles swell as they shorten.
- **Data.** 164 muscles (names, plain-language names, descriptions, origin, insertion, actions, groups, Fitnit
  region slugs) and 35 exercises with 55 variations, each muscle tagged primary, secondary or stabilizer.
- **Images and videos.** One command renders any exercise or custom workout, with bar, dumbbells or bench, as a still or an MP4.
- **Viewer.** Highlights by role, deep muscles glowing through the surface, selection, search, isolation, camera presets, playback with phase-aware pulse,
  GPU picking. Web components for pages; a React Native view for apps.

![Squat, pull-up and deadlift: primary muscles green, secondary amber, stabilizers blue](docs/img/renders.jpg)

The anatomy and the exercise mappings have **not been reviewed by an anatomist or a coach**. Read the
[known issues](#known-issues) before you rely on them.

## Quick start

Needs Node 22 or newer.

```sh
npm install
npm test          # 45 tests: data, the built GLBs, every clip, the engine (about 3 s)
npm run demo      # http://127.0.0.1:5183/  (embed.html: compact viewer, check.html: bare engine)
```

The built model is committed in `dist/`, so none of this needs Blender.

```
source/bodyparts3d/    the bone and muscle shapes the model is built on (BodyParts3D, CC BY 4.0)
pipeline/              Blender + Python stages that build the model (build.sh runs them); render.py makes images and videos
examples/              a custom workout for render.py
data/exercises.json    exercise -> muscles by role                         (hand-edited)
data/src/              muscle table and texts                              (hand-edited)
data/muscles.json, data/clips.json                                         (generated)
dist/site/anatomy/     what a website serves at /anatomy/   (meshopt GLBs, clips, data)
dist/app/anatomy/      what a React Native app bundles      (quantized GLBs, clips, data)
viewer/core/           the engine: three.js, no DOM, runs in browsers and React Native
viewer/web/            <fn-muscle-explorer> and <fn-muscle-viewer> (Lit)
viewer/native/         MuscleExplorerView (expo-gl)
tests/, demo/, scripts/
```

## Building the model

Needs Blender 5.2 (found on the PATH, in /Applications, or set `BLENDER=`), Python 3.11+ and Node 22.
`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` installs the Python packages; `build.sh` finds them there.

| Command | What it does |
|---|---|
| `./build.sh` | Everything from `source/bodyparts3d/` to `dist/` and `data/` (one to three minutes) |
| `./build.sh 7` | From the animation clips on |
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
explorer.setBodyLayer('deep');               // 'superficial' | 'deep' | 'all'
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
const FILES = { 'body.mobile.glb': require('./anatomy/body.mobile.glb'), 'deep.mobile.glb': require('./anatomy/deep.mobile.glb'), 'clips/squat.glb': require('./anatomy/clips/squat.glb') /* ... */ };
const DATA = { muscles: require('./anatomy/data/muscles.json'), exercises: require('./anatomy/data/exercises.json'), clips: require('./anatomy/data/clips.json') };

<MuscleExplorerView files={FILES} data={DATA} exercise="squat" insets={{ bottom: 240 }}
  onSelect={(id) => setSelected(id)} onHighlights={(map, items) => setList(items)} />
```

The native files are quantized but not meshopt-compressed, because Hermes has no WebAssembly.
`scripts/sync.mjs` shows how the Fitnit app generates the `require` table.

## Images and videos of workouts

`pipeline/render.py` needs Blender and one `./build.sh`:

```sh
blender -b -P pipeline/render.py -- squat                                      # still -> build/renders/squat.png
blender -b -P pipeline/render.py -- deadlift --out deadlift.mp4 --turn 60       # one rep, camera swinging round
blender -b -P pipeline/render.py -- examples/leg-day.json --out leg-day.mp4     # your own workout
```

A custom workout is a small JSON file: a clip for the movement, the muscles by role, and optionally a view and equipment.

```json
{ "name": "Leg day finisher", "clip": "lunge", "view": "front-left", "equipment": "dumbbell",
  "muscles": { "primary": ["gluteus_maximus"], "secondary": ["adductor_magnus"], "stabilizer": ["gluteus_medius"] } }
```

The options (view, size, moment, transparent background, layers, engine) are listed at the top of the script. The 540 px test
video of 84 frames took 40 seconds on a Mac laptop.

## Highlighting muscles in the viewer

Any set of muscles can be shown, not only the 35 mapped exercises. Ids are in `data/muscles.json` (base id =
both sides, `_left` / `_right` = one side).

```js
explorer.highlightMuscles({ gluteus_maximus: 'primary', biceps_femoris_long_head: 'secondary', multifidus: 'stabilizer' });
explorer.highlightMuscles(['pectoralis_major_sternocostal', 'triceps_brachii_long_head'], 'primary');
explorer.highlightMuscles(explorer.exerciseDb.highlightsFromRegions(['chest'], ['triceps']));  // Fitnit region slugs
await explorer.playAnimation('deadlift');    // any clip in clips/, or none for the standing pose
```

Deep muscles at work (rhomboids, psoas, vastus intermedius ...) glow through the muscles above them; the deep file loads the
first time one is needed. `explorer.describeHighlights()` (also the `items` of the `highlights` event) lists every
highlighted muscle with a ready-made label.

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
- The model, clips and data: CC BY 4.0, see `LICENSE-ASSETS.md`. The model is built on BodyParts3D, so credit both:
  "Fitnit Anatomy by Caden Burleson (https://github.com/cadenburleson/fitnit-anatomy), licensed under CC BY 4.0" and
  "BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International". Both lines are in
  `data/muscles.json` (`attribution`).

## Known issues

- **Nobody has reviewed the anatomy or the exercise mappings.** Muscle borders, names, descriptions and the
  primary/secondary/stabilizer roles were written from general knowledge and textbooks without expert review.
  Do not present them as medical or coaching advice. `docs/STATUS.md` lists what most needs a specialist.
- **27 muscles were modelled here, not measured**, because the source has no usable shape for them: among them the
  latissimus dorsi, rectus abdominis, the inner abdominal wall and the face. `docs/STATUS.md` lists them.
- **Extreme poses crease**: behind the shoulder with the arm straight overhead, and the lower back in a strong twist.
- **9 of the 35 exercises are animated**; the others show their muscles on the standing body.
- **Equipment** appears in rendered images and videos, not in the interactive viewer.
- **The clips are hand-built**, not motion capture.
- **Not run on a phone yet.** The React Native view is type-checked and bundled but has never been run on a
  device, and frame rate and memory on phones are unmeasured.

## History

Earlier versions used the Z-Anatomy model (CC BY-SA 4.0), then a single AI-generated surface split into muscles. Both have
been replaced; nothing derived from either remains in the current files.
