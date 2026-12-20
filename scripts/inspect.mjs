// node scripts/inspect.mjs <file.glb>  — structural summary used while developing and by the tests
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { MeshoptDecoder } from 'meshoptimizer';

export async function summarize(path) {
  await MeshoptDecoder.ready;
  const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.decoder': MeshoptDecoder });
  const doc = await io.read(path);
  const root = doc.getRoot();
  const nodes = root.listNodes();
  const meshNodes = nodes.filter((n) => n.getMesh());
  let tris = 0, verts = 0;
  const attrs = new Set();
  const perMesh = {};
  for (const n of meshNodes) {
    let t = 0, v = 0;
    for (const p of n.getMesh().listPrimitives()) {
      t += (p.getIndices() ? p.getIndices().getCount() : p.getAttribute('POSITION').getCount()) / 3;
      v += p.getAttribute('POSITION').getCount();
      p.listSemantics().forEach((s) => attrs.add(s));
    }
    perMesh[n.getName()] = { tris: t, verts: v, prims: n.getMesh().listPrimitives().length, extras: n.getExtras(), skinned: !!n.getSkin() };
    tris += t; verts += v;
  }
  const skins = root.listSkins().map((s) => ({ name: s.getName(), joints: s.listJoints().map((j) => j.getName()) }));
  const anims = root.listAnimations().map((a) => {
    let dur = 0;
    a.listSamplers().forEach((s) => { const arr = s.getInput().getArray(); dur = Math.max(dur, arr[arr.length - 1]); });
    return { name: a.getName(), channels: a.listChannels().length, duration: +dur.toFixed(4),
      targets: [...new Set(a.listChannels().map((c) => c.getTargetNode()?.getName()))] };
  });
  const parentOf = (n) => { const p = n.getParentNode(); return p ? p.getName() : null; };
  return { path, nodes: nodes.length, meshNodes: meshNodes.length, tris, verts, attrs: [...attrs].sort(), skins, anims,
    perMesh, parents: Object.fromEntries(nodes.map((n) => [n.getName(), parentOf(n)])),
    materials: root.listMaterials().map((m) => m.getName()), extensions: root.listExtensionsUsed().map((e) => e.extensionName) };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const s = await summarize(process.argv[2]);
  const { perMesh, parents, ...rest } = s;
  rest.skins = rest.skins.map((k) => ({ name: k.name, joints: k.joints.length }));
  console.log(JSON.stringify(rest, null, 1));
  const names = Object.keys(perMesh);
  console.log('sample mesh nodes:', names.slice(0, 4).map((n) => [n, parents[n], perMesh[n]]));
  console.log('roots/hierarchy sample:', Object.entries(parents).filter(([n]) => /^(Human|Armature|Muscles|group_|skeleton|Hips$)/.test(n)).slice(0, 22));
}
