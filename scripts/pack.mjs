// Join the skinned pieces to the exported rig: build/body/export/{rig.glb, <lod>.json, <lod>.bin} -> {body,deep}.<lod>.glb
//
//   body.<lod>.glb   Human > Armature (54 joints) > skeleton ; Human > Muscles > group_<group> > <node id>   (superficial)
//   deep.<lod>.glb   the same rig with the deep muscles; the viewer fetches it when a deep muscle is needed
//
// Node extras: fitnit_id, fitnit_kind, fitnit_group, fitnit_layer, fitnit_side, and for muscles fitnit_line + fitnit_thickness:
// five points along the middle of the muscle, each [joint, weight, x, y, z, ...] in the joints' own frames. Their
// length in the current pose, against the length at rest, tells the viewer how much the muscle bulges.
// COLOR_0 is the albedo with baked occlusion; its alpha is not opacity but the share of the bulge a vertex takes.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DIR = path.join(ROOT, 'build/body/export');
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);
const r4 = (x) => Math.round(x * 1e4) / 1e4;

function toJoint(m, [x, y, z]) {      // column-major 4x4 inverse bind matrix times a point
  return [0, 1, 2].map((i) => m[i] * x + m[4 + i] * y + m[8 + i] * z + m[12 + i]);
}

for (const lod of ['high', 'mobile']) {
  const man = JSON.parse(fs.readFileSync(path.join(DIR, `${lod}.json`)));
  const file = fs.readFileSync(path.join(DIR, `${lod}.bin`));
  const bin = file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
  for (const [out, layers] of [['body', ['superficial', 'skeleton']], ['deep', ['deep']]]) {
    const doc = await io.read(path.join(DIR, 'rig.glb'));
    const root = doc.getRoot();
    const buffer = root.listBuffers()[0];
    const nodes = new Map(root.listNodes().map((n) => [n.getName(), n]));
    const human = nodes.get('Human');
    const dummy = root.listNodes().find((n) => n.getMesh());
    const skin = dummy.getSkin();
    dummy.getMesh().dispose();
    dummy.dispose();
    const joints = skin.listJoints();
    const slot = man.bones.map((b) => joints.findIndex((j) => j.getName() === b));   // our bone order -> joint order
    if (slot.includes(-1)) throw new Error(`rig.glb lacks ${man.bones[slot.indexOf(-1)]}`);
    const ibm = joints.map((_, i) => skin.getInverseBindMatrices().getElement(i, []));
    const mat = doc.createMaterial('muscle').setRoughnessFactor(0.5).setMetallicFactor(0);
    const bone = doc.createMaterial('bone').setRoughnessFactor(0.6).setMetallicFactor(0);
    const muscles = doc.createNode('Muscles');
    human.addChild(muscles);
    const groups = new Map();
    let tris = 0;
    for (const p of man.pieces.filter((q) => layers.includes(q.layer))) {
      const acc = (key, type, A) => doc.createAccessor().setType(type).setBuffer(buffer).setArray(new A(bin, p[key][0], p[key][1]).slice());
      const j = new Uint8Array(bin, p.JOINTS_0[0], p.JOINTS_0[1]).slice();
      const w = new Float32Array(bin, p.WEIGHTS_0[0], p.WEIGHTS_0[1]).slice();
      for (let i = 0; i < j.length; i++) j[i] = w[i] > 0 ? slot[j[i]] : 0;
      const prim = doc.createPrimitive().setMaterial(p.kind === 'skeleton' ? bone : mat).setIndices(acc('indices', 'SCALAR', Uint32Array))
        .setAttribute('POSITION', acc('POSITION', 'VEC3', Float32Array)).setAttribute('NORMAL', acc('NORMAL', 'VEC3', Float32Array))
        .setAttribute('COLOR_0', acc('COLOR_0', 'VEC4', Float32Array))
        .setAttribute('JOINTS_0', doc.createAccessor().setType('VEC4').setBuffer(buffer).setArray(j))
        .setAttribute('WEIGHTS_0', doc.createAccessor().setType('VEC4').setBuffer(buffer).setArray(w));
      if (p.kind !== 'skeleton') prim.setAttribute('TEXCOORD_0', acc('TEXCOORD_0', 'VEC2', Float32Array));
      tris += p.indices[1] / 3;
      const extras = { fitnit_id: p.name, fitnit_kind: p.kind, fitnit_group: p.group, fitnit_layer: p.layer, fitnit_side: p.side };
      if (p.line) {
        extras.fitnit_thickness = p.thickness;
        extras.fitnit_line = p.line.map((q) => {
          const keep = q.b.map((b, i) => [slot[b], q.w[i]]).filter(([, x]) => x > 0.03);
          const sum = keep.reduce((s, [, x]) => s + x, 0);
          return keep.flatMap(([b, x]) => [b, r4(x / sum), ...toJoint(ibm[b], q.p).map(r4)]);
        });
      }
      const node = doc.createNode(p.name).setMesh(doc.createMesh(p.name).addPrimitive(prim)).setSkin(skin).setExtras(extras);
      if (p.kind === 'skeleton') { nodes.get('Armature').addChild(node); continue; }
      if (!groups.has(p.group)) {
        const g = doc.createNode(`group_${p.group}`).setExtras({ fitnit_kind: 'group', fitnit_group: p.group });
        muscles.addChild(g);
        groups.set(p.group, g);
      }
      groups.get(p.group).addChild(node);
    }
    await io.write(path.join(DIR, `${out}.${lod}.glb`), doc);
    console.log(`[pack] ${out}.${lod}.glb  ${tris} triangles`);
  }
}
