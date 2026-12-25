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

test('deep muscles at work load on demand and show through the surface', async () => {
  const ex = await explorer();
  assert.equal(ex.state.deepLoaded, false, 'the deep file is not fetched up front');
  assert.ok(!ex._meshes.has('rhomboid_major_left'));
  await ex.setExercise('pull_up', { play: false });
  await ex._deepPromise;
  await new Promise((r) => setTimeout(r));
  assert.equal(ex.state.layer, 'superficial', 'the surface stays on display');
  const rh = ex._meshes.get('rhomboid_major_left');
  assert.ok(rh.visible && rh.material.transparent, 'rhomboids glow through the trapezius');
  assert.equal(rh.material.depthFunc, THREE.GreaterDepth, 'drawn only where something covers them');
  assert.ok(rh.renderOrder > ex._meshes.get('trapezius_middle_left').renderOrder, 'and after it');
  assert.ok(tint(ex, 'rhomboid_major_left').w > 0);
  assert.equal(ex._meshes.get('multifidus_left')?.visible, [...ex.state.highlights.keys()].includes('multifidus_left'), 'idle deep muscles stay hidden');
  assert.equal(ex.describeHighlights().find((h) => h.id === 'rhomboid_major_left').drawn, 'mesh');

  await ex.setBodyLayer('deep');
  assert.equal(rh.material.depthFunc, THREE.LessEqualDepth, 'drawn normally on the deep layer');
  assert.equal(ex._meshes.get('trapezius_middle_left').visible, false);
  assert.ok(ex.skeletonMesh.visible);
  ex.dispose();
});

test('selecting a deep muscle opens the deep layer', async () => {
  const ex = await explorer();
  ex.selectMuscle('psoas_major_left');
  assert.equal(ex.state.layer, 'all');
  await ex._deepPromise;
  await new Promise((r) => setTimeout(r));
  ex._restyle();
  assert.ok(ex._meshes.get('psoas_major_left').visible);
  assert.ok(tint(ex, 'psoas_major_left').w > 0);
  assert.equal(tint(ex, 'psoas_major_right').w, 0, 'one side only');
  ex.dispose();
});

test('a muscle without a mesh is hatched on its stand-in; the stand-in\'s own primary role wins', async () => {
  const ex = await explorer();
  ex.highlightMuscles({ spinalis_cervicis: 'primary' });
  await ex._deepPromise;
  await new Promise((r) => setTimeout(r));
  assert.ok(hatch(ex, 'semispinalis_left') > 0);
  assert.equal(tint(ex, 'semispinalis_left').w, 0, 'hatching only');
  assert.equal(ex.describeHighlights()[0].drawn, 'cover');
  ex.highlightMuscles({ spinalis_cervicis: 'secondary', semispinalis: 'primary' });
  assert.equal(hatch(ex, 'semispinalis_left'), 0);
  ex.dispose();
});

test('bellies swell as they shorten and thin out as they lengthen', async () => {
  const ex = await explorer();
  const bulge = (n) => { ex.model.updateMatrixWorld(true); ex._bulge(); const m = ex._meshes.get(n); return m.material.userData.u.uBulge.value * m.userData.bulge.scale * 1000; };   // mm
  assert.ok(Math.abs(bulge('biceps_brachii_long_head_left')) < 0.05, 'no bulge at rest');
  await ex.playAnimation('biceps_curl', { fade: 0 });
  ex.pause();
  ex.seek(0.4);
  assert.ok(bulge('biceps_brachii_long_head_left') > 1, `biceps bulge ${bulge('biceps_brachii_long_head_left').toFixed(2)} mm at the top of a curl`);
  assert.ok(bulge('triceps_brachii_lateral_head_left') < 0, 'triceps lengthens');
  ex.dispose();
});

test('scrubbing right after a clip change shows that clip, not a blend', async () => {
  const pose = (ex) => ex._bones.get('LeftUpLeg').quaternion.clone();
  const a = await explorer();
  await a.playAnimation('squat', { fade: 0 });
  a.pause();
  a.seek(0.45);
  const b = await explorer();
  await b.playAnimation('pull_up');
  b.update(0.1);
  await b.playAnimation('squat');
  b.pause();
  b.seek(0.45);
  assert.ok(pose(a).angleTo(pose(b)) < 1e-3, `off by ${pose(a).angleTo(pose(b)).toFixed(3)} rad`);
  a.dispose();
  b.dispose();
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
