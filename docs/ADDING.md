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

Every muscle id lives in `data/src/muscle-ids.tsv` (tab separated: `id`, `display_name`, `common_name`, `group`, `layer`,
`kind`, `paired`, `region`, `bones`) with its texts in `data/src/muscle-info.json`. `region` is one of Fitnit's 17 slugs or
empty. `bones` lists the rig bones the muscle may follow, as the codes in `CODES` of `pipeline/skin.py` (`H` hips, `UL` thigh,
`L` shin, `SH` shoulder girdle, `A` upper arm, ...).

**Without a mesh of its own:** add the row and the texts, name a proxy in `COVER` in `pipeline/metadata.py`
(`"new_id": ("other_muscle_id", "under")`, `"beside"`, or `(None, None)` for text only), then `npm run build:data && npm test`.

**With its own mesh:** if BodyParts3D has the part, map it in `pipeline/bp3d_map.py` and re-run `pipeline/source_bp3d.py` on the
download; otherwise model it in `pipeline/model_missing.py` (a grid of fibre curves from origin to insertion; the existing
muscles there are good templates). Then `./build.sh && npm test`, and look at it with `npm run demo`.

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
2. `./build.sh 7` (clips and export; under a minute).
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
