"""Stage 5: build the armature on the measured joint centres and bind the LOD surfaces to it.

    blender -b -P pipeline/rig.py

Reads landmarks.json, lod_<name>.npz and weights_<name>.npz from build/body/; writes rigged.blend
(Human > Armature, body_high, body_mobile; A-pose bind) and rig.json (bone heads/tails/matrices).

Bone names, hierarchy, roll conventions and twist chains are the ones the clip solver in pipeline/clips.py
expects (a humanoid rig with Mixamo-style bone names):
  spine bones roll their local Z to the front; arm, forearm and upper-arm twist bones roll Z to the back
  (the side the elbow points to); ForeArmRoll and Hand roll Z to the back of the hand, measured on this mesh;
  legs Z front, feet and toes Z up; finger rows hinge about the knuckle line.
The bind pose is the mesh's own A-pose. Which pose counts as "rest" for the clips is decided in animate.
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import numpy as np
from mathutils import Vector

import common as C

ARM_ROLLS, FORE_ROLLS = 4, 6
FRONT, BACK, UP = Vector((0, -1, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


def load_landmarks():
    with open(C.p("landmarks.json")) as f:
        L = json.load(f)
    return {k: (np.array(v) if isinstance(v, list) else v) for k, v in L.items()}


def build_armature(L):
    def mir(p):
        return np.array([-p[0], p[1], p[2]])

    dorsum = Vector(L["hand_normal"])
    bones = [
        ("Hips", L["pelvis"], L["l5s1"], None, FRONT),
        ("Spine", L["l5s1"], L["l3l4"], "Hips", FRONT),
        ("Spine1", L["l3l4"], L["t12l1"], "Spine", FRONT),
        ("Spine2", L["t12l1"], L["c7t1"], "Spine1", FRONT),
        ("Neck", L["c7t1"], L["c2c3"], "Spine2", FRONT),
        ("Head", L["c2c3"], L["head_top"], "Neck", FRONT),
    ]
    mid = L["elbow"] + (L["wrist"] - L["elbow"]) * 0.5
    for side, f in (("Left", lambda p: p), ("Right", mir)):
        dz = dorsum.copy()
        if side == "Right":
            dz.x = -dz.x
        bones += [
            (side + "Shoulder", f(L["sc"]), f(L["shoulder"]), "Spine2", BACK),
            (side + "Arm", f(L["shoulder"]), f(L["elbow"]), side + "Shoulder", BACK),
            (side + "ArmRoll", f(L["shoulder"]), f(L["shoulder"] + (L["elbow"] - L["shoulder"]) * 0.55), side + "Arm", BACK),
            *[(side + f"ArmRoll{k}", f(L["shoulder"]), f(L["shoulder"] + (L["elbow"] - L["shoulder"]) * (0.55 + 0.1 * k)), side + "Arm", BACK)
              for k in range(1, ARM_ROLLS)],
            (side + "ForeArm", f(L["elbow"]), f(mid), side + "Arm", BACK),
            *[(side + f"ForeArmRoll{k}", f(L["elbow"] + (L["wrist"] - L["elbow"]) * (0.1 + 0.05 * k)),
               f(L["elbow"] + (L["wrist"] - L["elbow"]) * (0.3 + 0.05 * k)), side + "ForeArm", ("twist", k / FORE_ROLLS)) for k in range(1, FORE_ROLLS)],
            (side + "ForeArmRoll", f(mid), f(L["wrist"]), side + "ForeArm", dz),
            (side + "Hand", f(L["wrist"]), f(L["mcp"]), side + "ForeArmRoll", dz),
            (side + "Fingers1", f(L["mcp_row"]), f(L["pip_row"]), side + "Hand", "knuckle"),
            (side + "Fingers2", f(L["pip_row"]), f(L["dip_row"]), side + "Fingers1", "knuckle"),
            (side + "Fingers3", f(L["dip_row"]), f(L["tip_row"]), side + "Fingers2", "knuckle"),
            (side + "Thumb1", f(L["cmc1"]), f(L["mcp1"]), side + "Hand", dz),
            (side + "Thumb2", f(L["mcp1"]), f(L["ip1"]), side + "Thumb1", dz),
            (side + "Thumb3", f(L["ip1"]), f(L["tip1"]), side + "Thumb2", dz),
            (side + "UpLeg", f(L["hip"]), f(L["knee"]), "Hips", FRONT),
            (side + "Leg", f(L["knee"]), f(L["ankle"]), side + "UpLeg", FRONT),
            (side + "Foot", f(L["ankle"]), f(L["toe"]), side + "Leg", UP),
            (side + "ToeBase", f(L["toe"]), f(L["toe_tip"]), side + "Foot", UP),
        ]
    arm_data = bpy.data.armatures.new("Armature")
    arm = bpy.data.objects.new("Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for name, head, tail, parent, roll in bones:
        eb = arm_data.edit_bones.new(name)
        eb.head, eb.tail = Vector(head), Vector(tail)
        if parent:
            eb.parent = arm_data.edit_bones[parent]
            eb.use_connect = (eb.parent.tail - eb.head).length < 1e-5
        if isinstance(roll, str):    # finger rows hinge about the knuckle line: local X = pinky -> index (as on the left)
            x = Vector(L["knuckle_axis"])
            if name.startswith("Right"):
                x.x = -x.x
                x = -x
            roll = x.cross(eb.tail - eb.head)
        elif isinstance(roll, tuple):  # forearm twist bones: rest roll blends from the elbow's to the hand's
            side = "Left" if name.startswith("Left") else "Right"
            a = arm_data.edit_bones[side + "ForeArm"].z_axis.copy()
            dz = Vector(L["hand_normal"])
            if side == "Right":
                dz.x = -dz.x
            roll = a.lerp(dz, roll[1]).normalized()
        eb.align_roll(roll)
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return arm


def build_mesh(name, V, F):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(F.size)
    me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", np.arange(0, F.size, 3, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(F), 3, dtype=np.int32))
    me.update(calc_edges=True)
    me.shade_smooth()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def write_weights(ob, bones, idx, w):
    """Vertex groups from top-4 (index, weight) arrays, batched by quantised weight (fast)."""
    q = np.round(w * 1000).astype(np.int32)
    for j, name in enumerate(bones):
        m = (idx == j) & (q > 0)
        if not m.any():
            continue
        vg = ob.vertex_groups.new(name=name)
        rows, cols = np.nonzero(m)
        vals = q[rows, cols]
        for v in np.unique(vals):
            vg.add(rows[vals == v].tolist(), float(v) / 1000.0, "REPLACE")


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    L = load_landmarks()
    arm = build_armature(L)
    human = bpy.data.objects.new("Human", None)
    bpy.context.scene.collection.objects.link(human)
    arm.parent = human
    objs = [human, arm]
    for lod in ("mobile", "high"):
        d = np.load(C.p(f"lod_{lod}.npz"))
        wd = np.load(C.p(f"weights_{lod}.npz"))
        ob = build_mesh("body_" + lod, d["V"], d["F"])
        bones = [str(b) for b in wd["bones"]]
        write_weights(ob, bones, wd["idx"], wd["w"])
        attr = ob.data.color_attributes.new("ao", "FLOAT_COLOR", "POINT")
        ao = d["ao"]
        attr.data.foreach_set("color", np.stack([ao, ao, ao, np.ones_like(ao)], 1).astype(np.float32).ravel())
        mod = ob.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
        ob.parent = arm
        ob["fitnit_lod"] = lod
        objs.append(ob)
        print(f"[rig] {ob.name}: {len(d['V'])} verts, {len(ob.vertex_groups)} groups")
    names = [b.name for b in arm.data.bones]
    rig = {"bones": [{"name": b.name, "parent": b.parent.name if b.parent else None,
                      "head": [round(x, 5) for x in b.head_local], "tail": [round(x, 5) for x in b.tail_local],
                      "matrix": [[round(x, 6) for x in row] for row in b.matrix_local]} for b in arm.data.bones]}
    with open(C.p("rig.json"), "w") as f:
        json.dump(rig, f, indent=1)
    path = C.p("rigged.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
    print(f"[rig] {len(names)} bones -> {path} ({os.path.getsize(path) / 1e6:.1f} MB)")


main()
