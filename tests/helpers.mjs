import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const json = (p) => JSON.parse(fs.readFileSync(path.join(ROOT, p), 'utf8'));
export const file = (p) => path.join(ROOT, p);
export const exists = (p) => fs.existsSync(path.join(ROOT, p));
export const size = (p) => fs.statSync(path.join(ROOT, p)).size;

/** The nine exercises the product brief requires to be animated. */
export const REQUIRED_CLIPS = ['push_up', 'squat', 'biceps_curl', 'pull_up', 'bench_press', 'plank', 'deadlift', 'shoulder_press', 'lunge'];
export const REQUIRED_POSES = ['idle', 't_pose', 'a_pose'];

/** The two shipped bundles: web (meshopt, high + mobile) and React Native (quantized, mobile only). */
export const SITE = 'dist/site/anatomy';
export const APP = 'dist/app/anatomy';

/** The humanoid joint set every body file and clip uses. */
export const BONES = ['Hips', 'Spine', 'Spine1', 'Spine2', 'Neck', 'Head',
  ...['Left', 'Right'].flatMap((s) => ['Shoulder', 'Arm', 'ArmRoll', 'ArmRoll1', 'ArmRoll2', 'ArmRoll3', 'ForeArm', 'ForeArmRoll1', 'ForeArmRoll2', 'ForeArmRoll3', 'ForeArmRoll4', 'ForeArmRoll5', 'ForeArmRoll', 'Hand', 'Fingers1', 'Fingers2', 'Fingers3', 'Thumb1', 'Thumb2', 'Thumb3', 'UpLeg', 'Leg', 'Foot', 'ToeBase'].map((b) => s + b))];

/** Parse a GLB from the repo with three.js, as the apps do. */
export async function loadGLB(rel, meshopt = false) {
  const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js');
  const loader = new GLTFLoader();
  if (meshopt) {
    const { MeshoptDecoder } = await import('three/examples/jsm/libs/meshopt_decoder.module.js');
    await MeshoptDecoder.ready;
    loader.setMeshoptDecoder(MeshoptDecoder);
  }
  const buf = fs.readFileSync(file(rel));
  return loader.parseAsync(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength), '');
}
