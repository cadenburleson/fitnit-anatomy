// The engine (viewer/core/MuscleExplorer.js) on the real body, headless: a stand-in renderer replaces WebGL,
// so camera framing and per-muscle styling can be checked in Node.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import * as THREE from 'three';
import { json, file, APP } from './helpers.mjs';
import { MuscleExplorer } from '../viewer/core/index.js';

globalThis.requestAnimationFrame ??= () => 0;
globalThis.cancelAnimationFrame ??= () => {};

const renderer = () => ({
  outputColorSpace: '', toneMapping: 0, toneMappingExposure: 1,
  setClearColor() {}, getClearColor: (c) => c, getClearAlpha: () => 0, setPixelRatio() {}, setSize() {}, render() {},
  setRenderTarget() {}, getRenderTarget: () => null, clear() {}, readRenderTargetPixels() {}, dispose() {},
});

async function explorer() {
  const ex = new MuscleExplorer({
    canvas: {}, renderer: renderer(), environment: false,
    data: { muscles: json('data/muscles.json'), exercises: json('data/exercises.json'), clips: json('data/clips.json') },
    assets: { lod: 'mobile', resolve: (f) => f, loadBuffer: async (f) => { const b = fs.readFileSync(file(`${APP}/${f}`)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength); } },
  });
  ex.setSize(720, 1280, 1);
  await ex.load();
  ex.stop();
  return ex;
}

const settle = (ex) => { for (let i = 0; i < 60; i++) ex.rig.update(1 / 30); };
const framing = (ex) => { const b = ex._clipBounds || ex._restBounds; return { target: b.center, distance: ex._fit(b.radius) }; };
const close = (a, b, tol, what) => assert.ok(Math.abs(a - b) < tol, `${what}: ${a.toFixed(3)} vs ${b.toFixed(3)}`);
const hatch = (ex, node) => ex._meshes.get(node).material.userData.u.uHatch.value.w;
const tint = (ex, node) => ex._meshes.get(node).material.userData.u.uTint.value;

test('setCameraPreset after a close-up returns to the full-body framing', async () => {
  const ex = await explorer();
  settle(ex);
  const home = framing(ex);
  close(ex.rig.distance, home.distance, 1e-3, 'home distance');
  ex.focusOn('biceps_brachii_long_head_left');
  settle(ex);
  assert.ok(ex.rig.distance < home.distance * 0.6, `focusOn should zoom in (distance ${ex.rig.distance.toFixed(2)})`);
  ex.setCameraPreset('front');
  settle(ex);
  close(ex.rig.distance, home.distance, 1e-3, 'distance after preset');
  assert.ok(ex.rig.target.distanceTo(home.target) < 1e-3, 'target after preset');
  close(THREE.MathUtils.euclideanModulo(ex.rig.azimuth + Math.PI, 2 * Math.PI) - Math.PI, 0, 1e-3, 'front azimuth');
  ex.dispose();
});

test('switching exercise after a close-up, then picking a preset mid-transition, frames the exercise', async () => {
  const ex = await explorer();
  ex.focusOn('soleus_left');
  settle(ex);
  await ex.setExercise('deadlift');
  ex.rig.update(0.1);                  // the exercise framing is still animating...
  ex.setCameraPreset('left');          // ...when a preset interrupts it
  settle(ex);
  const want = framing(ex);
  assert.ok(ex._clipBounds, 'deadlift has clip bounds');
  close(ex.rig.distance, want.distance, 1e-3, 'distance');
  assert.ok(ex.rig.target.distanceTo(want.target) < 1e-3, 'target');
  // and without a preset, the exercise's own framing
  ex.focusOn('gluteus_maximus_left');
  settle(ex);
  await ex.setExercise('squat');
  settle(ex);
  close(ex.rig.distance, framing(ex).distance, 1e-3, 'squat distance');
  ex.dispose();
});

test('a deep muscle lights its cover in the deep style; the cover\'s own primary role wins', async () => {
  const ex = await explorer();
  await ex.setExercise('pull_up', { play: false });
  // rhomboids (secondary, no mesh) under the middle trapezius (secondary itself): secondary tint plus hatching
  assert.ok(hatch(ex, 'trapezius_middle_left') > 0, 'middle trapezius hatched for the rhomboids');
  assert.ok(tint(ex, 'trapezius_middle_left').w > 0, 'and still tinted for its own role');
  assert.equal(hatch(ex, 'latissimus_dorsi_left'), 0, 'a primary muscle with its own mesh is not hatched');
  const rh = ex.describeHighlights().find((h) => h.id === 'rhomboid_major_left');
  assert.equal(rh.drawn, 'cover');
  assert.equal(rh.cover, 'trapezius_middle');
  assert.equal(rh.relation, 'under');
  assert.deepEqual(rh.on, ['trapezius_middle_left']);
  assert.match(rh.label, /\(deep, under Trapezius/);

  ex.highlightMuscles({ rhomboid_major: 'secondary', trapezius_middle: 'primary' });
  assert.equal(hatch(ex, 'trapezius_middle_left'), 0, 'primary styling wins over the deep style');

  ex.highlightMuscles({ rhomboid_major: 'primary' });
  assert.ok(hatch(ex, 'trapezius_middle_right') > 0);
  assert.equal(tint(ex, 'trapezius_middle_right').w, 0, 'cover without a role of its own: hatching only');
  assert.ok(ex._meshes.get('trapezius_middle_right').material.userData.u.uDim.value < 0.9, 'dimmed less than bystanders');

  ex.highlightMuscles({ psoas_major: 'primary' });
  assert.equal(ex.describeHighlights()[0].drawn, 'none');
  for (const [id] of ex._meshes) assert.equal(hatch(ex, id) + tint(ex, id).w, 0, `${id} lit for psoas`);
  ex.dispose();
});

test('selecting a deep muscle marks its cover with selection hatching', async () => {
  const ex = await explorer();
  ex.selectMuscle('rhomboid_major_left');
  assert.ok(hatch(ex, 'trapezius_middle_left') > 0);
  assert.equal(hatch(ex, 'trapezius_middle_right'), 0, 'one side only');
  assert.equal(tint(ex, 'trapezius_middle_left').w, 0, 'the cover itself is not shown as selected');
  ex.selectMuscle('trapezius_middle_left');
  assert.equal(hatch(ex, 'trapezius_middle_left'), 0);
  assert.ok(tint(ex, 'trapezius_middle_left').w > 0);
  ex.dispose();
});

test('focusOn frames the muscle where the current pose has put it', async () => {
  const ex = await explorer();
  await ex.setExercise('pull_up', { play: false });
  await ex.playAnimation('pull_up', { fade: 0 });
  ex.pause();
  ex.seek(0.42);                       // hanging from the bar: the back is far above its rest position
  ex.focusOn('trapezius_middle_left');
  settle(ex);
  const box = ex._posedBox(['trapezius_middle_left']);
  assert.ok(box.containsPoint(ex.rig.target) || box.distanceToPoint(ex.rig.target) < 0.03, `target ${ex.rig.target.toArray().map((v) => v.toFixed(2))} is not at the posed muscle`);
  const rest = ex.muscleDb.get('trapezius_middle').geometry.left.centroid;
  assert.ok(Math.abs(ex.rig.target.y - rest[1]) > 0.1, 'the pull-up moves the muscle, so rest-pose framing would miss it');
  ex.dispose();
});
