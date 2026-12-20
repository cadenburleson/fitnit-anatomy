# Adding muscles, exercises and animation clips

After any change run `npm test`. (Fitnit itself then runs `npm run sync` to copy the result into its web and iOS repos.)

## Change which muscles an exercise works (no rebuild)

Edit `data/exercises.json`. It is independent of rendering code.

```json
{ "id": "hip_thrust", "name": "Hip Thrust", "category": "hinge", "equipment": "barbell",
  "clip": null, "camera": "three_quarter", "librarySlugs": [],
  "summary": "Hip extension against a load across the pelvis.",
  "muscles": { "primary": ["gluteus_maximus"], "secondary": ["semitendinosus"], "stabilizer": ["rectus_abdominis"] },
  "variations": [{ "id": "hip_thrust_feet_forward", "name": "Feet forward", "note": "...",
                   "promote": { "primary": ["biceps_femoris_long_head"] }, "demote": {}, "remove": [] }] }
```

- Ids are base muscle ids (both sides). Append `_left` / `_right` for one side.
- A muscle appears in one role per exercise. `promote` / `demote` move it (the key is the destination role),
  `remove` drops it.
- Roles are qualitative. Do not add percentages or EMG claims; the `disclaimer` field is shown in the UI.
- Then run `npm run build:data` (refreshes the back-references in `muscles.json`) and `npm test`.
  `validateExercises()` in `viewer/core/data.js` reports unknown ids, duplicate roles and connective tissue
  listed as a working muscle.

## Edit a muscle's text (no rebuild)

Edit `data/src/muscle-info.json` (`description`, `origin`, `insertion`, `actions`, `review`, `review_note`),
then `npm run build:data`.

## Add a muscle

Every muscle id lives in `data/src/muscle-ids.tsv` (tab separated: `id`, `display_name`, `common_name`,
`group`, `layer`, `kind`, `paired`, `region`) with its texts in `data/src/muscle-info.json`. `region` is one of
Fitnit's 17 slugs or empty. A muscle does not need a mesh to be listed, searched and used in exercises.

**Without a mesh of its own** (most deep muscles):

1. Add the row to `muscle-ids.tsv` and the entry to `muscle-info.json`.
2. If a visible muscle is a fair proxy, add it to `COVER` in `pipeline/metadata.py`:
   `"new_id": ("covering_muscle_id", "under")` (or `"beside"`; `(None, None)` for text only). The viewer then
   draws it striped on that muscle and labels it "deep, under ...".
3. `npm run build:data && npm test`.

**With its own mesh** (a surface muscle the split did not separate):

1. Add the id as above.
2. Add seeds for it in `pipeline/split/seeds_v2.py`: one to five `(view, u, v)` pixels on the model's left side,
   on the gridded views that `python3 pipeline/split/split_v2.py views` writes to `build/split/scratch/views/`.
   The right side is mirrored.
3. `python3 pipeline/split/split_v2.py all` (about 5 minutes; P3-SAM is optional, see `docs/PIPELINE.md`), then
   check `build/split/renders/` and `split_v2.py qa`. The new labels land in `source/own/labels/`.
4. `./build.sh 7 && npm test`, and look at it with `npm run demo` or `npm run check:browser`.

## Add an animation clip

Clips are code in `pipeline/clips.py`, so they survive any rebuild of the model.

1. In `make_clips()`, write a pose function of the rep progress `s` (0 = start, 1 = end of the first phase):

```python
def hip_thrust(s):
    return {"root": {"pitch": -PI / 2, "pivot": V((0, 0, 0)), "at": V((0, -1.0, 0.45))},
            "hips": {"d": (0, 0, lerp(-0.12, 0.0, s)), "rot": (lerp(0.35, 0.0, s), 0, 0)},
            "legs": {"ankle": V((0.18, -0.55, ANK.z)), "pole": V((0.1, -0.3, 1)), "foot_abs": (0.0, 0.2), "toe_abs": True},
            "arms": {"wrist": HANG, "pole": V((0, 1, 0)), "pron": 1.2}}
clip("hip_thrust", "Hip thrust", hip_thrust,
     [(0, 0, None), (1.0, 1, "concentric"), (1.4, 1, "hold"), (2.4, 0, "eccentric"), (2.8, 0, "hold")])
```

   You describe contacts and intent: where ankles and wrists are, which way knees and elbows point, pelvis
   offset and pitch, spine flexion (`fk`), grip. The solver does the IK. Axes: +X = model's left, -Y = front,
   +Z = up, metres, radians. The timing curve is `(seconds, s, phase)` and must return to `s = 0`. Positions
   are relative to the rig's joints (`ANK`, `HANG`, ...) where possible, so they fit this body;
   `animate.py` adapts planted hands to its reach.
2. `./build.sh 6` (clips, labels and export; about 1.5 minutes).
3. Set `"clip": "hip_thrust"` on the exercise in `data/exercises.json`, then `npm run build:data`.
4. Add the id to the `fixed` table in `tests/body.test.mjs` if it has planted feet or hands. `npm test` checks
   that the clip loops, that no limb stretches and that nothing goes through the floor.
5. Look at it: `npm run demo`, open `/check.html` and run `explorer.playAnimation('hip_thrust')` in the console.

### Clips from other tools (Mixamo, motion capture, hand animation)

The viewer plays any GLB placed in `clips/` whose animation tracks target this skeleton's bone names, with no
model rebuild: `explorer.playAnimation('<file name without .glb>')`. Two requirements:

- The clip must be retargeted to this rig's rest pose. After a build, `build/body/master.blend` holds the
  armature; retarget in Blender against it and export the armature only.
- The roll bones (`ArmRoll`, `ArmRoll1-3`, `ForeArmRoll1-5`, `ForeArmRoll`) are driven: `animate.py` computes
  them from the upper arm's twist and the forearm's pronation. A clip that leaves them at rest still plays, but
  the arm will pinch wherever it twists.

Register timing and phases for the UI by adding an entry to `data/clips.json` (id, duration, phases, bounds).
