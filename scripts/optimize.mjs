// Turns the packed models (build/body/export/*.glb, scripts/pack.mjs) into the runtime assets in dist/.
//
//   dist/site/anatomy/   {body,deep}.{high,mobile}.glb: meshopt-compressed (EXT_meshopt_compression +
//                        KHR_mesh_quantization) for browsers
//   dist/app/anatomy/    {body,deep}.mobile.glb: quantized only (KHR_mesh_quantization). Hermes has no WebAssembly, so
//                        no meshopt/draco in the React Native bundle
//   */clips/             one small GLB per animation clip, shared by both targets
//
// node scripts/optimize.mjs [--src build/body/export] [--dist dist] [--rest-pose clips/_neutral.glb]
//
//   --rest-pose   a clip (relative to --src) whose first frame becomes the default pose of the body files. The
//                 body is bound in its A-pose but should stand in the neutral stance when no clip plays; clips
//                 whose name starts with "_" are inputs like this one and are not shipped.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { NodeIO, Logger } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { dedup, prune, quantize, meshopt, reorder, resample, weld } from '@gltf-transform/functions';
import { MeshoptEncoder, MeshoptDecoder } from 'meshoptimizer';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const arg = (name, fallback) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : fallback; };
const SRC = path.resolve(ROOT, arg('--src', 'build/body/export'));
const DIST = path.resolve(ROOT, arg('--dist', 'dist'));
const REST_POSE = arg('--rest-pose', 'clips/_neutral.glb');
// target -> output folder and the LODs it ships
const TARGETS = { web: { dir: 'site/anatomy', lods: ['high', 'mobile'] }, native: { dir: 'app/anatomy', lods: ['mobile'] } };

await MeshoptEncoder.ready;
await MeshoptDecoder.ready;
const io = new NodeIO().setLogger(new Logger(Logger.Verbosity.WARN)).registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({ 'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder });

// quantizationVolume 'scene': every mesh shares one position grid. With the default per-mesh grid each skinned
// mesh needs its own inverse bind matrices, i.e. its own skin - 188 skeletons and bone textures at runtime
// instead of one.
const QUANT = { quantizePosition: 14, quantizeNormal: 8, quantizeColor: 8, quantizeTexcoord: 16, quantizeWeight: 8, quantizeGeneric: 12, quantizationVolume: 'scene' };
const sizes = {};

function record(file) {
  sizes[path.relative(DIST, file)] = fs.statSync(file).size;
}

let restPose = null;   // node name -> {rotation, translation} from the first frame of --rest-pose
if (REST_POSE) {
  const doc = await io.read(path.join(SRC, REST_POSE));
  restPose = new Map();
  for (const anim of doc.getRoot().listAnimations()) {
    for (const ch of anim.listChannels()) {
      const node = ch.getTargetNode();
      const p = ch.getTargetPath();
      if (!node || (p !== 'rotation' && p !== 'translation')) continue;
      const out = ch.getSampler().getOutput();
      const v = out.getElement(0, []);
      if (!restPose.has(node.getName())) restPose.set(node.getName(), {});
      restPose.get(node.getName())[p] = v;
    }
  }
}

async function mesh(name) {
  for (const [target, t] of Object.entries(TARGETS)) {
    if (!t.lods.some((l) => name.endsWith(`.${l}.glb`))) continue;
    const doc = await io.read(path.join(SRC, name));
    if (restPose) {
      let n = 0;
      for (const node of doc.getRoot().listNodes()) {
        const r = restPose.get(node.getName());
        if (!r) continue;
        if (r.rotation) node.setRotation(r.rotation);
        if (r.translation) node.setTranslation(r.translation);
        n++;
      }
      if (n < 50) throw new Error(`${name}: rest pose matched only ${n} nodes`);
    }
    await doc.transform(dedup(), weld(), prune({ keepAttributes: true, keepLeaves: true, keepExtras: true }));
    if (target === 'web') {
      await doc.transform(reorder({ encoder: MeshoptEncoder, target: 'size' }), meshopt({ encoder: MeshoptEncoder, level: 'medium', ...QUANT }));
    } else {
      await doc.transform(reorder({ encoder: MeshoptEncoder, target: 'performance' }), quantize(QUANT));
    }
    await doc.transform(dedup());
    const skins = doc.getRoot().listSkins().length;
    if (skins !== 1) throw new Error(`${name} (${target}): expected one shared skin, found ${skins}`);
    const out = path.join(DIST, t.dir, name);
    fs.mkdirSync(path.dirname(out), { recursive: true });
    await io.write(out, doc);
    record(out);
  }
}

async function clip(name) {
  const doc = await io.read(path.join(SRC, 'clips', name));
  const root = doc.getRoot();
  // The exporter keys T/R/S on every bone. Only the root translates; nothing scales.
  for (const anim of root.listAnimations()) {
    for (const ch of anim.listChannels()) {
      const p = ch.getTargetPath();
      const node = ch.getTargetNode();
      if (p === 'scale' || (p === 'translation' && node && node.getName() !== 'Hips')) {
        const s = ch.getSampler();
        ch.dispose();
        if (s && s.listParents().filter((x) => x.propertyType === 'AnimationChannel').length === 0) s.dispose();
      }
    }
  }
  root.listSkins().forEach((s) => s.dispose());
  await doc.transform(resample({ tolerance: 1e-5 }), prune({ keepLeaves: true }), dedup());
  const bytes = await io.writeBinary(doc);
  for (const t of Object.values(TARGETS)) {
    const out = path.join(DIST, t.dir, 'clips', name);
    fs.mkdirSync(path.dirname(out), { recursive: true });
    fs.writeFileSync(out, bytes);
    record(out);
  }
}

for (const t of Object.values(TARGETS)) fs.rmSync(path.join(DIST, t.dir), { recursive: true, force: true });
for (const f of fs.readdirSync(SRC).filter((f) => /^(body|deep)\..*\.glb$/.test(f))) await mesh(f);
for (const f of fs.readdirSync(path.join(SRC, 'clips')).filter((f) => f.endsWith('.glb') && !f.startsWith('_'))) await clip(f);

fs.writeFileSync(path.join(DIST, 'sizes.json'), JSON.stringify(sizes, null, 1));
const kb = (n) => `${(n / 1024).toFixed(0).padStart(6)} KB`;
for (const [k, v] of Object.entries(sizes)) console.log(kb(v), k);
