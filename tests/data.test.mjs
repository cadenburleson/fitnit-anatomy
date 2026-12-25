// Metadata and exercise-mapping integrity. Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { json, REQUIRED_CLIPS, REQUIRED_POSES } from './helpers.mjs';
import { MuscleDatabase, ExerciseDatabase, validateExercises, ROLES } from '../viewer/core/data.js';

const musclesJson = json('data/muscles.json');
const exercisesJson = json('data/exercises.json');
const clips = json('data/clips.json');
const db = new MuscleDatabase(musclesJson);
const ex = new ExerciseDatabase(exercisesJson, db, clips);

test('muscle ids are unique, stable snake_case, and sides follow the _left/_right convention', () => {
  const ids = musclesJson.muscles.map((m) => m.id);
  assert.equal(new Set(ids).size, ids.length);
  for (const m of musclesJson.muscles) {
    assert.match(m.id, /^[a-z][a-z0-9_]*$/, m.id);
    assert.ok(!/_(left|right)$/.test(m.id), `${m.id}: base ids carry no side`);
    assert.deepEqual(m.sides, m.paired ? ['left', 'right'] : ['center']);
    assert.deepEqual(db.nodeIds(m.id), m.paired ? [`${m.id}_left`, `${m.id}_right`] : [m.id]);
  }
});

test('every muscle has complete, displayable metadata', () => {
  const groups = new Set(musclesJson.groups.map((g) => g.id));
  for (const m of musclesJson.muscles) {
    for (const k of ['name', 'commonName', 'description', 'origin', 'insertion']) assert.ok(m[k] && m[k].length > 2, `${m.id}.${k}`);
    assert.ok(m.actions.length >= 1, `${m.id}.actions`);
    assert.ok(groups.has(m.group), `${m.id}.group`);
    assert.ok(['superficial', 'deep'].includes(m.layer), `${m.id}.layer`);
    assert.ok(['muscle', 'connective'].includes(m.kind), `${m.id}.kind`);
    assert.ok(m.region === null || musclesJson.regions.includes(m.region), `${m.id}.region`);
    assert.ok(m.description.length <= 260, `${m.id}: description too long`);
  }
});

test('the subdivisions the brief names are modelled as separate muscles', () => {
  for (const id of [
    'deltoid_anterior', 'deltoid_lateral', 'deltoid_posterior',
    'pectoralis_major_clavicular', 'pectoralis_major_sternocostal',
    'trapezius_upper', 'trapezius_middle', 'trapezius_lower',
    'triceps_brachii_long_head', 'triceps_brachii_lateral_head', 'triceps_brachii_medial_head',
    'rectus_femoris', 'vastus_lateralis', 'vastus_medialis', 'vastus_intermedius',
    'biceps_femoris_long_head', 'biceps_femoris_short_head', 'semitendinosus', 'semimembranosus',
    'gastrocnemius_medial_head', 'gastrocnemius_lateral_head',
    'gluteus_maximus', 'gluteus_medius', 'gluteus_minimus',
  ]) assert.ok(db.byId.has(id), id);
  for (const g of ['head', 'neck', 'chest', 'back', 'shoulders', 'arms', 'forearms', 'core', 'hips', 'glutes', 'thighs', 'lower_legs']) {
    assert.ok(db.inGroup(g).length > 0, `group ${g} is empty`);
  }
});

test('left and right sides roughly mirror each other in the rest pose', () => {
  // The generated surface is not exactly symmetric, and the split labels each side on its own: within 3 cm.
  for (const m of musclesJson.muscles.filter((x) => x.paired && x.mesh)) {
    const { left, right } = m.geometry;
    assert.ok(left.centroid[0] > 0 && right.centroid[0] < 0, `${m.id}: left must be at +X, right at -X`);
    const mirrored = [-right.centroid[0], right.centroid[1], right.centroid[2]];
    left.centroid.forEach((v, i) => assert.ok(Math.abs(v - mirrored[i]) < 0.03, `${m.id}.centroid[${i}] ${v} vs ${mirrored[i]}`));
  }
});

test('trapezius parts are ordered top to bottom', () => {
  const y = (id) => db.get(id).geometry.left.centroid[1];
  assert.ok(y('trapezius_upper') > y('trapezius_middle'), 'upper above middle');
  assert.ok(y('trapezius_middle') > y('trapezius_lower'), 'middle above lower');
});

test('exercise mappings reference real muscles, one role each', () => {
  assert.deepEqual(validateExercises(exercisesJson, db), []);
  assert.ok(exercisesJson.disclaimer.toLowerCase().includes('not measured'), 'disclaimer must say roles are not measured activation');
});

test('required exercises exist, are animated, and classify muscles into all three roles', () => {
  for (const id of REQUIRED_CLIPS) {
    const e = ex.get(id);
    assert.ok(e, `missing exercise ${id}`);
    assert.equal(e.clip, id);
    const roles = ex.roles(id);
    for (const r of ROLES) assert.ok(roles[r].length > 0, `${id} has no ${r} muscles`);
    assert.ok(ex.highlights(id).size >= 8, `${id}: too few highlighted meshes`);
  }
});

test('every referenced clip is registered, with phases that cover the loop', () => {
  const byId = new Map(clips.map((c) => [c.id, c]));
  for (const id of REQUIRED_POSES) assert.ok(byId.has(id), `missing pose clip ${id}`);
  for (const e of exercisesJson.exercises.filter((x) => x.clip)) {
    const c = byId.get(e.clip);
    assert.ok(c, `${e.id}: clip ${e.clip} is not in clips.json`);
    assert.ok(c.duration > 1 && c.loop);
    const types = new Set(c.phases.map((p) => p.type));
    if (e.id === 'plank') assert.ok(types.has('isometric'));
    else assert.ok(types.has('concentric') && types.has('eccentric'), `${e.id}: needs concentric and eccentric phases`);
    let t = 0;
    for (const p of c.phases) { assert.ok(Math.abs(p.start - t) < 1e-3, `${e.id}: phase gap at ${t}`); t = p.end; }
    assert.ok(Math.abs(t - 1) < 1e-3, `${e.id}: phases end at ${t}`);
    assert.ok(c.bounds && c.bounds.radius > 0.5, `${e.id}: missing camera bounds`);
  }
});

test('variations move muscles between roles without duplicating them', () => {
  for (const e of exercisesJson.exercises) {
    for (const v of e.variations || []) {
      const roles = ex.roles(e.id, v.id);
      const all = ROLES.flatMap((r) => roles[r]);
      assert.equal(new Set(all).size, all.length, `${e.id}/${v.id}`);
      for (const id of (v.promote && v.promote.primary) || []) assert.ok(roles.primary.includes(id), `${e.id}/${v.id}: ${id} not promoted`);
      for (const id of v.remove || []) assert.ok(!all.includes(id), `${e.id}/${v.id}: ${id} not removed`);
    }
  }
});

test('search and region lookups work', () => {
  assert.equal(db.search('glute')[0].group, 'glutes');
  assert.ok(db.search('biceps').some((m) => m.id === 'biceps_brachii_long_head'));
  assert.ok(db.search('lats')[0].id === 'latissimus_dorsi');
  assert.deepEqual(db.search('zzzz'), []);
  const map = ex.highlightsFromRegions(['chest'], ['triceps']);
  assert.equal(map.get('pectoralis_major_sternocostal_left'), 'primary');
  assert.equal(map.get('triceps_brachii_long_head_right'), 'secondary');
  assert.ok(!map.has('pectoralis_minor_left'), 'deep muscles are excluded by default');
  for (const slug of ['abs', 'adductors', 'biceps', 'calves', 'chest', 'deltoids', 'forearm', 'gluteal', 'hamstring', 'lower-back', 'neck', 'obliques', 'quadriceps', 'tibialis', 'trapezius', 'triceps', 'upper-back']) {
    assert.ok(db.inRegion(slug).length > 0, `Fitnit region "${slug}" maps to no muscle`);
  }
});

test('muscles link back to the exercises that train them', () => {
  assert.ok(db.get('gluteus_maximus').exercises.primary.includes('squat'));
  assert.ok(ex.forMuscle('biceps_brachii_long_head_left').primary.some((e) => e.id === 'biceps_curl'));
});

test('the CC BY 4.0 attribution ships with the data', () => {
  const [a, b] = musclesJson.attribution;
  assert.equal(a.license, 'CC BY 4.0');
  assert.match(a.text, /Caden Burleson/);
  assert.equal(b.text, 'BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International');
});

test('muscles without a mesh say where they are drawn', () => {
  const missing = musclesJson.muscles.filter((m) => m.mesh === false);
  assert.ok(missing.length > 0);
  for (const m of missing) {
    const p = db.placement(m.id);
    if (m.standIn) {
      assert.ok(db.get(m.standIn).mesh, `${m.id}: stand-in ${m.standIn} has no mesh itself`);
      assert.ok(['under', 'beside'].includes(m.standInRelation), `${m.id}: relation ${m.standInRelation}`);
      assert.equal(p.drawn, 'cover');
      assert.equal(p.cover, m.standIn);
    } else {
      assert.equal(p.drawn, 'none');
    }
    assert.ok(db.label(m.id).length > m.name.length, `${m.id}: label has no placement note`);
  }
  assert.deepEqual(missing.map((m) => m.id).sort(), ['spinalis_capitis', 'spinalis_cervicis'], 'every other muscle is modelled');
  assert.match(db.label('spinalis_cervicis_left'), /^Spinalis cervicis · left \(next to Semispinalis.*not modelled separately\)$/);
  assert.equal(db.label('spinalis_cervicis_left', { placement: false }), 'Spinalis cervicis · left');
  assert.equal(db.placement('rhomboid_major').drawn, 'mesh');
  assert.equal(db.label('rhomboid_major_left'), 'Rhomboid major · left');
});
