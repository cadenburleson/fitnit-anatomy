"""Export the rig, the clips and the measured geometry (the meshes are added by scripts/pack.mjs).

    blender -b -P pipeline/export.py

Reads build/body/master.blend and body_<lod>.npz, writes build/body/export/:
    rig.glb           Human > Armature with one dummy triangle, so that it carries the skin (joints, inverse binds)
    clips/<id>.glb    armature + one clip each;  clips/_neutral.glb is the neutral stance (the default pose of the
                      shipped body, scripts/optimize.mjs --rest-pose; not shipped itself)
    geometry.json     per-node geometry in the neutral stance, glTF axes (for metadata.py)
    <lod>.json/.bin   the pieces as raw arrays, glTF axes
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import numpy as np

import common as C
from body_scene import Body

OUT = C.EXPORT
os.makedirs(os.path.join(OUT, "clips"), exist_ok=True)
YUP = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], np.float64).T        # row vectors: (x, y, z) -> (x, z, -y)
UV_SPAN = 32.0                                                          # fibre UVs are stored as uv / 32 + 0.5, see materials.js


def gltf(path, objs, animations):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.hide_set(False); o.select_set(True)
    kw = dict(filepath=path, export_format="GLB", use_selection=True, export_apply=True, export_yup=True, export_extras=True, export_skins=True,
              export_influence_nb=4, export_all_influences=False, export_def_bones=False, export_rest_position_armature=True,
              export_animations=animations, export_animation_mode="NLA_TRACKS", export_force_sampling=True, export_frame_step=1,
              export_optimize_animation_size=True, export_optimize_animation_keep_anim_armature=True, export_anim_slide_to_zero=True,
              export_bake_animation=False, export_nla_strips=True, export_materials="NONE", export_normals=True, export_tangents=False,
              export_texcoords=False, export_morph=False, export_cameras=False, export_lights=False, export_attributes=False)
    valid = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
    bpy.ops.export_scene.gltf(**{k: v for k, v in kw.items() if k in valid})


def pieces(lod):
    d = np.load(C.p(f"body_{lod}.npz")); lines = json.load(open(C.p("lines.json")))["muscles"]
    P = d["piece"]; start = np.r_[0, np.cumsum(np.bincount(P))]; fp = P[d["F"][:, 0]]; fs = np.r_[0, np.cumsum(np.bincount(fp))]; F = d["F"].astype(np.int64)
    rgb = np.clip(d["rgb"], 0, 1); buf, man, off = [], [], 0

    def put(a):
        nonlocal off
        b = a.tobytes(); r = [off, a.size]; buf.append(b); off += len(b); return r
    for i, name in enumerate(str(x) for x in d["names"]):
        a, b = start[i], start[i + 1]; tri = (F[fs[i]:fs[i + 1]] - a).astype(np.uint32)
        uv = np.clip(d["uv"][a:b] / UV_SPAN + .5, 0, 1)
        e = dict(name=name, kind=str(d["kinds"][i]), layer=str(d["layers"][i]), group=str(d["groups"][i]), side=str(d["sides"][i]), verts=int(b - a),
                 POSITION=put((d["V"][a:b] @ YUP).astype(np.float32)), NORMAL=put((d["N"][a:b] @ YUP).astype(np.float32)), TEXCOORD_0=put(uv.astype(np.float32)),
                 COLOR_0=put(np.c_[rgb[a:b], d["belly"][a:b]].astype(np.float32)), JOINTS_0=put(d["idx"][a:b].astype(np.uint8).copy()), indices=None, WEIGHTS_0=None)
        if off % 4:
            buf.append(b"\0" * (4 - off % 4)); off += 4 - off % 4
        e["WEIGHTS_0"] = put(d["w"][a:b].astype(np.float32)); e["indices"] = put(tri)
        if name in lines:
            l = lines[name]; e["thickness"] = l["thickness"]; e["line"] = [dict(p=(np.array(q["p"]) @ YUP).tolist(), b=q["b"], w=q["w"]) for q in l["line"]]
        man.append(e)
    open(os.path.join(OUT, f"{lod}.bin"), "wb").write(b"".join(buf))
    json.dump(dict(bones=[str(b) for b in d["bones"]], pieces=man), open(os.path.join(OUT, f"{lod}.json"), "w"))
    print(f"[export] {lod}: {len(man)} pieces, {off / 1e6:.1f} MB raw")


def geometry(arm):
    """Measured in the neutral stance."""
    b = Body("high"); v = b.skin(arm, 0) @ YUP; out = {}
    for i, name in enumerate(b.names):
        if b.kind[i] == "skeleton":
            continue
        m = b.piece == i; q = v[m]; c = q.mean(0); ax = np.linalg.svd(q - c, full_matrices=False)[2][0]
        ax = -ax if abs(ax[1]) > .5 and ax[1] > 0 else ax; t = (q - c) @ ax; r = lambda a: [round(float(x), 4) for x in a]
        used = np.unique(b.idx[m][b.w[m] > .02])
        out[name] = dict(centroid=r(c), min=r(q.min(0)), max=r(q.max(0)), axis=r(ax), length=round(float(np.ptp(t)), 4), bones=sorted(b.bones[j] for j in used))
    json.dump(out, open(os.path.join(OUT, "geometry.json"), "w")); bpy.data.objects.remove(b.ob)


def main():
    t0 = time.time(); bpy.ops.wm.open_mainfile(filepath=C.p("master.blend")); arm, human = bpy.data.objects["Armature"], bpy.data.objects["Human"]
    bpy.context.view_layer.update(); geometry(arm)
    for lod in ("high", "mobile"):
        pieces(lod)
    # ---- the skin: a dummy triangle weighted to every joint
    me = bpy.data.meshes.new("dummy"); me.from_pydata([(0, 0, 0), (.01, 0, 0), (0, .01, 0)], [], [(0, 1, 2)]); ob = bpy.data.objects.new("dummy", me); bpy.context.scene.collection.objects.link(ob)
    for b in arm.data.bones:
        ob.vertex_groups.new(name=b.name).add([0, 1, 2], 1.0, "REPLACE")
    ob.modifiers.new("a", "ARMATURE").object = arm; ob.parent = arm; arm.data.pose_position = "REST"
    gltf(os.path.join(OUT, "rig.glb"), [human, arm, ob], False); bpy.data.objects.remove(ob); arm.data.pose_position = "POSE"
    # ---- clips, plus the neutral stance as a clip of one pose
    ad = arm.animation_data; tracks = [(t.name, t.strips[0].action) for t in ad.nla_tracks]; neutral = bpy.data.actions.new("_neutral"); ad.action = neutral
    for f in (0, 1):
        for pb in arm.pose.bones:
            pb.keyframe_insert("rotation_quaternion", frame=f, group=pb.name)
            if pb.name == "Hips":
                pb.keyframe_insert("location", frame=f, group=pb.name)
    ad.action = None; tracks.append(("_neutral", neutral))
    for name, act in tracks:
        for t in list(ad.nla_tracks):
            ad.nla_tracks.remove(t)
        t = ad.nla_tracks.new(); t.name = name; t.strips.new(name, 0, act).name = name
        gltf(os.path.join(OUT, "clips", f"{name}.glb"), [human, arm], True)
    print(f"[export] rig, {len(tracks)} clips and geometry ({time.time() - t0:.0f}s)")


main()
