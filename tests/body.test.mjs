// The built body in dist/: structure of the shipped GLBs, metadata against the meshes, and every clip played on it.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import * as THREE from 'three';
import { json, file, size, loadGLB, SITE, APP, BONES, REQUIRED_CLIPS, REQUIRED_POSES } from './helpers.mjs';
import { summarize } from '../scripts/inspect.mjs';
import { MuscleDatabase, ExerciseDatabase } from '../viewer/core/data.js';

// file, meshopt-compressed, triangle range, size budget in bytes
const FILES = [
  [`${SITE}/body.high.glb`, true, [450_000, 620_000], 5.5e6],
  [`${SITE}/body.mobile.glb`, true, [160_000, 240_000], 3e6],
  [`${APP}/body.mobile.glb`, false, [160_000, 240_000], 5.5e6],
  [`${SITE}/deep.high.glb`, true, [180_000, 280_000], 3e6],
  [`${SITE}/deep.mobile.glb`, true, [60_000, 110_000], 1.8e6],
  [`${APP}/deep.mobile.glb`, false, [60_000, 110_000], 2.8e6],
];
const data = { muscles: json('data/muscles.json'), exercises: json('data/exercises.json'), clips: json('data/clips.json') };
const db = new MuscleDatabase(data.muscles);
const bonesOf = (root) => { const m = new Map(); root.traverse((n) => { if (n.isBone) m.set(n.name, n); }); return m; };
const world = (b) => b.getWorldPosition(new THREE.Vector3());

for (const [rel, meshopt, [lo, hi], budget] of FILES) {
  const deep = rel.includes('/deep.');
  test(`${rel}: muscle nodes, hierarchy, one skin, budgets`, async () => {
    const s = await summarize(file(rel));
    const ids = Object.keys(s.perMesh);
    assert.equal(ids.includes('skeleton'), !deep, 'the skeleton ships with the base model only');
    assert.ok(ids.length > 60, `only ${ids.length} meshes`);
    for (const [id, m] of Object.entries(s.perMesh)) {
      assert.ok(m.skinned, `${id} is not skinned`);
      assert.equal(m.prims, 1, `${id}: one primitive = one draw call`);
      assert.equal(m.extras.fitnit_id, id);
      if (id === 'skeleton') { assert.equal(m.extras.fitnit_kind, 'skeleton'); continue; }
      assert.ok(db.has(id) && db.nodeIds(db.baseOf(id)).includes(id), `${id} is not a muscle node id`);
      const meta = db.get(id);
      assert.equal(m.extras.fitnit_group, meta.group);
      assert.equal(m.extras.fitnit_kind, meta.kind);
      assert.equal(meta.layer, deep ? 'deep' : 'superficial', `${id}: in the wrong file`);
      assert.equal(m.extras.fitnit_line?.length, 5, `${id}: centre line for the bulge`);
      assert.equal(s.parents[id], `group_${meta.group}`, `${id}: parent group`);
      assert.equal(s.parents[`group_${meta.group}`], 'Muscles');
    }
    assert.equal(s.parents.Muscles, 'Human');
    assert.equal(s.parents.Armature, 'Human');
    assert.equal(s.skins.length, 1, 'one shared skin');
    assert.deepEqual([...s.skins[0].joints].sort(), [...BONES].sort(), 'humanoid joint set');
    for (const a of ['POSITION', 'NORMAL', 'COLOR_0', 'TEXCOORD_0', 'JOINTS_0', 'WEIGHTS_0']) assert.ok(s.attrs.includes(a), `missing ${a}`);
    assert.ok(!s.attrs.includes('JOINTS_1'), 'max 4 influences');
    assert.equal(s.anims.length, 0, 'clips ship separately');
    assert.ok(s.tris >= lo && s.tris <= hi, `${s.tris} triangles outside [${lo}, ${hi}]`);
    assert.equal(s.extensions.includes('EXT_meshopt_compression'), meshopt, 'web is meshopt-compressed; native must not need WebAssembly');
    assert.ok(size(rel) <= budget, `${rel} is ${size(rel)} bytes, budget ${budget}`);
  });
}

test('web model loads in three.js: every mesh is skinned on one shared skeleton', async () => {
  const gltf = await loadGLB(`${SITE}/body.mobile.glb`, true);
  const meshes = [];
  gltf.scene.traverse((n) => { if (n.isSkinnedMesh) meshes.push(n); });
  assert.equal(new Set(meshes.map((m) => m.skeleton)).size, 1, 'all meshes share one Skeleton (one bone texture)');
  for (const m of meshes) {
    const g = m.geometry;
    assert.ok(g.attributes.color && g.attributes.skinIndex && g.attributes.skinWeight, `${m.name}: colour and skin attributes`);
    assert.ok(Number.isFinite(g.attributes.position.getX(0)));
  }
});

test('metadata matches the meshes: mesh flags, stand-ins visible, every exercise shows a primary muscle', async () => {
  const m = data.muscles;
  assert.deepEqual(m.asset.layers, ['superficial', 'deep']);
  assert.equal(m.asset.skeleton, true);
  const files = await Promise.all(['body', 'deep'].map((f) => summarize(file(`${APP}/${f}.mobile.glb`))));
  const nodes = new Set(files.flatMap((s) => Object.keys(s.perMesh)));
  for (const x of m.muscles) {
    const have = db.nodeIds(x.id).filter((n) => nodes.has(n));
    assert.equal(x.mesh, have.length > 0, `${x.id}: mesh flag ${x.mesh}, nodes ${have}`);
    if (x.standIn) assert.ok(db.nodeIds(x.standIn).some((n) => nodes.has(n)), `${x.id}: stand-in ${x.standIn} has no mesh`);
    if (x.mesh || x.standIn) assert.ok(x.geometry && Object.keys(x.geometry).length, `${x.id}: no geometry`);
  }
  const ex = new ExerciseDatabase(data.exercises, db, data.clips);
  const drawn = (id) => { const mm = db.get(id); return mm.mesh || !!mm.standIn; };
  for (const e of data.exercises.exercises) {
    assert.ok(ex.roles(e.id).primary.some(drawn), `${e.id}: no primary muscle is visible`);
  }
});

test('the shipped data equals data/', () => {
  for (const dir of [SITE, APP]) {
    for (const f of ['muscles.json', 'exercises.json', 'clips.json']) {
      assert.equal(JSON.stringify(json(`${dir}/data/${f}`)), JSON.stringify(json(`data/${f}`)), `${dir}/data/${f} is stale: run npm run build:data`);
    }
    assert.equal(fs.readFileSync(file(`${dir}/LICENSE.md`), 'utf8'), fs.readFileSync(file('LICENSE-ASSETS.md'), 'utf8'));
  }
});

test('the body stands in the neutral pose by default (arms down), bound in its A-pose', async () => {
  const body = await loadGLB(`${APP}/body.mobile.glb`);
  body.scene.updateMatrixWorld(true);
  const b = bonesOf(body.scene);
  const sh = world(b.get('LeftArm'));
  const wr = world(b.get('LeftHand'));
  assert.ok(sh.y - wr.y > 0.4, `wrist only ${(sh.y - wr.y).toFixed(2)} m below the shoulder`);
  assert.ok(Math.abs(wr.x - sh.x) < 0.12, `wrist ${(wr.x - sh.x).toFixed(2)} m out from the shoulder: not hanging`);
  let surf;
  body.scene.traverse((n) => { if (n.isSkinnedMesh && n.name === 'skeleton') surf = n; });
  const v = new THREE.Vector3();
  let maxX = 0;
  for (let i = 0; i < surf.geometry.attributes.position.count; i += 7) {
    surf.getVertexPosition(i, v);
    surf.localToWorld(v);
    maxX = Math.max(maxX, v.x);
  }
  assert.ok(maxX > 0.2 && maxX < 0.42, `the hands reach x = ${maxX.toFixed(2)}: hands are still out`);
});

test('clip files animate only bones of the skeleton, carry no geometry, and are the same in both bundles', async () => {
  for (const c of data.clips) {
    const rel = `${SITE}/clips/${c.id}.glb`;
    const s = await summarize(file(rel));
    assert.equal(s.meshNodes, 0, `${c.id}: clip must not contain meshes`);
    assert.equal(s.anims.length, 1, c.id);
    assert.ok(Math.abs(s.anims[0].duration - c.duration) < 0.05, `${c.id}: duration ${s.anims[0].duration} vs ${c.duration}`);
    for (const t of s.anims[0].targets) assert.ok(BONES.includes(t), `${c.id}: animates unknown node ${t}`);
    assert.ok(size(rel) < 120_000, `${c.id}: clip too large`);
    assert.ok(fs.readFileSync(file(rel)).equals(fs.readFileSync(file(`${APP}/clips/${c.id}.glb`))), `${c.id}: bundles differ`);
  }
  for (const id of [...REQUIRED_POSES, ...REQUIRED_CLIPS]) assert.ok(data.clips.some((c) => c.id === id), `${id} missing from clips.json`);
});

for (const meta of data.clips) {
  test(`clip ${meta.id}: plays on the skeleton, loops, keeps bone lengths, stays above the floor`, async () => {
    const body = await loadGLB(`${APP}/body.mobile.glb`);
    const clip = (await loadGLB(`${APP}/clips/${meta.id}.glb`)).animations[0];
    const bones = bonesOf(body.scene);
    for (const t of clip.tracks) assert.ok(bones.has(t.name.split('.')[0]), `track ${t.name}`);
    body.scene.updateMatrixWorld(true);
    const rest = new Map([...bones].map(([n, b]) => [n, world(b)]));
    const mixer = new THREE.AnimationMixer(body.scene);
    const action = mixer.clipAction(clip);
    action.play();
    const N = 24;
    const samples = [];
    for (let i = 0; i <= N; i++) {
      action.time = (clip.duration * i) / N * 0.99999;
      mixer.update(0);
      body.scene.updateMatrixWorld(true);
      samples.push(new Map([...bones].map(([n, b]) => [n, world(b)])));
    }
    const pairs = [['LeftArm', 'LeftForeArm'], ['LeftUpLeg', 'LeftLeg'], ['LeftLeg', 'LeftFoot'], ['RightUpLeg', 'RightLeg'], ['Spine2', 'Neck']];
    for (const s of samples) {
      for (const v of s.values()) assert.ok(Number.isFinite(v.x + v.y + v.z), 'non-finite bone position');
      for (const [p, c] of pairs) {
        const d = s.get(p).distanceTo(s.get(c)) - rest.get(p).distanceTo(rest.get(c));
        assert.ok(Math.abs(d) < 1e-3, `${p}->${c} stretched by ${(d * 1000).toFixed(2)} mm`);
      }
    }
    for (const [n, v] of samples[0]) assert.ok(v.distanceTo(samples[N].get(n)) < 4e-3, `${n} jumps at the loop point`);
    const travel = Math.max(...[...bones.keys()].map((n) => Math.max(...samples.map((s) => s.get(n).distanceTo(samples[0].get(n))))));
    if (meta.static) assert.ok(Math.max(...[...bones.keys()].map((n) => samples[0].get(n).distanceTo(rest.get(n)))) > 0.2, 'pose equals rest');
    else if (meta.id === 'idle' || meta.id === 'plank') assert.ok(travel > 0.0015 && travel < 0.05, `subtle motion expected, got ${travel}`);
    else assert.ok(travel > 0.2, `${meta.id} barely moves (${travel.toFixed(3)} m)`);
    const floor = Math.min(rest.get('LeftToeBase').y, rest.get('RightToeBase').y) - 0.03;
    for (const s of samples) for (const [n, v] of s) assert.ok(v.y > floor, `${n} is ${(floor - v.y).toFixed(3)} m under the floor`);
  });
}

test('planted feet and gripping hands do not slide', async () => {
  const fixed = {
    squat: ['LeftFoot', 'RightFoot'], deadlift: ['LeftFoot', 'RightFoot'], lunge: ['LeftFoot', 'RightFoot'],
    bench_press: ['LeftFoot', 'RightFoot'], push_up: ['LeftHand', 'RightHand', 'LeftToeBase', 'RightToeBase'],
    plank: ['LeftHand', 'RightHand', 'LeftToeBase', 'RightToeBase'], pull_up: ['LeftHand', 'RightHand'],
  };
  for (const [id, names] of Object.entries(fixed)) {
    const body = await loadGLB(`${APP}/body.mobile.glb`);
    const clip = (await loadGLB(`${APP}/clips/${id}.glb`)).animations[0];
    const bones = bonesOf(body.scene);
    const mixer = new THREE.AnimationMixer(body.scene);
    const action = mixer.clipAction(clip);
    action.play();
    const first = new Map();
    for (let i = 0; i <= 20; i++) {
      action.time = (clip.duration * i) / 20 * 0.99999;
      mixer.update(0);
      body.scene.updateMatrixWorld(true);
      for (const n of names) {
        const p = world(bones.get(n));
        if (!first.has(n)) first.set(n, p);
        else assert.ok(p.distanceTo(first.get(n)) < 3e-3, `${id}: ${n} slides ${(p.distanceTo(first.get(n)) * 1000).toFixed(1)} mm`);
      }
    }
  }
});

