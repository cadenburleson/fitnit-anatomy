"""Stage 8: cut the skinned LOD surfaces into per-muscle meshes and export the runtime GLBs.

    blender -b -P pipeline/export.py

Reads build/body/master.blend (+ lod_*, weights_*, labels_* .npz), writes build/body/export/:
    body.<lod>.glb    Human > Armature (54 bones) ; Human > Muscles > group_<group> > <node id> ; Human > body_surface
    clips/<id>.glb    armature + one clip each;  clips/_neutral.glb is the neutral stance (used by
                      scripts/optimize.mjs --rest-pose to set the default pose of the body files; not shipped)
    geometry.json     per-node geometry in the neutral stance, glTF axes (for the metadata stage)

What viewer/core expects: one skinned mesh node per muscle and side named by its node id, extras fitnit_id / fitnit_group / fitnit_layer / fitnit_side / fitnit_kind, one
shared skin, COLOR_0 baked albedo x ambient occlusion, max four influences. The non-muscle rest of the surface (hands, groin,
unlabelled skin) is one node with fitnit_kind "surface"; there is no skeleton mesh and no deep layer.
Connective labels (scalp aponeurosis, iliotibial tract, calcaneal tendon) get a muted tendon tone that fades
in from the muscle colour at their borders (labels.py `tendon`), so ragged label edges read as soft
transitions and the tendons do not glare when the viewer dims everything else. Normals come from the whole surface before it is cut, so the seams between muscles do not show.
"""
import os
import sys
import json
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bpy
import numpy as np
from mathutils import Vector

import common as C

OUT = C.EXPORT
os.makedirs(os.path.join(OUT, "clips"), exist_ok=True)
MIN_TRIS = 24        # a muscle with fewer triangles than this in a LOD is left in the surface node of that LOD


def srgb_to_linear(c):
    return tuple(((x / 12.92) if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c)


BELLY = np.array(srgb_to_linear((0.56, 0.15, 0.13)))
TENDON = np.array(srgb_to_linear((0.62, 0.44, 0.38)))   # muted, warm: reads as tendon without glaring next to muscle
SURF = np.array(srgb_to_linear((0.60, 0.25, 0.22)))


def gltf(path, objs, animations):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.hide_set(False)
        o.select_set(True)
    kw = dict(
        filepath=path, export_format="GLB", use_selection=True, export_apply=True, export_yup=True,
        export_extras=True, export_skins=True, export_influence_nb=4, export_all_influences=False,
        export_def_bones=False, export_rest_position_armature=True,
        export_animations=animations, export_animation_mode="NLA_TRACKS", export_force_sampling=True,
        export_frame_step=1, export_optimize_animation_size=True, export_optimize_animation_keep_anim_armature=True,
        export_anim_slide_to_zero=True, export_bake_animation=False, export_nla_strips=True,
        export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_active_vertex_color_when_no_material=True,
        export_materials="EXPORT", export_normals=True, export_tangents=False, export_texcoords=False,
        export_morph=False, export_cameras=False, export_lights=False, export_attributes=False,
    )
    valid = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
    bpy.ops.export_scene.gltf(**{k: v for k, v in kw.items() if k in valid})
    print(f"[export] {os.path.relpath(path, C.ROOT)}  {os.path.getsize(path) / 1e6:.2f} MB")


def vertex_normals(V, F):
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])     # area weighted
    N = np.zeros_like(V)
    for k in range(3):
        np.add.at(N, F[:, k], fn)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)


def material():
    m = bpy.data.materials.get("muscle") or bpy.data.materials.new("muscle")
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (1, 1, 1, 1)
    bsdf.inputs["Roughness"].default_value = 0.52
    bsdf.inputs["Metallic"].default_value = 0.0
    return m


def write_groups(ob, bones, idx, w):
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


def make_piece(name, V, F, N, rgb, idx, w, bones, arm, parent, mat, props):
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
    me.normals_split_custom_set_from_vertices([tuple(n) for n in N])
    col = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    col.data.foreach_set("color", np.c_[rgb, np.ones(len(rgb))].astype(np.float32).ravel())
    me.color_attributes.active_color = col
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    write_groups(ob, bones, idx, w)
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    ob.parent = parent
    for k, v in props.items():
        ob[k] = v
    return ob


def empty(name, parent=None, **props):
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    e.parent = parent
    for k, v in props.items():
        e[k] = v
    return e


def geometry_of(objs):
    """Per-node geometry in the neutral stance (evaluated, armature applied), glTF axes."""
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for o in objs:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        ev.to_mesh_clear()
        co = co.reshape(-1, 3) @ np.array(o.matrix_world)[:3, :3].T + np.array(o.matrix_world)[:3, 3]
        c = co.mean(0)
        ax = np.linalg.svd(co - c, full_matrices=False)[2][0]
        if abs(ax[2]) > 0.5 and ax[2] > 0:
            ax = -ax
        t = (co - c) @ ax
        yup = lambda v: [round(float(v[0]), 4), round(float(v[2]), 4), round(float(-v[1]), 4)]
        mn, mx = yup(co.min(0)), yup(co.max(0))
        out[o["fitnit_id"]] = dict(centroid=yup(c), min=[min(a, b) for a, b in zip(mn, mx)], max=[max(a, b) for a, b in zip(mn, mx)],
                                   axis=yup(ax), length=round(float(t.max() - t.min()), 4), tris=len(o.data.polygons),
                                   bones=sorted(g.name for g in o.vertex_groups))
    return out


def main():
    t0 = time.time()
    bpy.ops.wm.open_mainfile(filepath=C.p("master.blend"))
    arm = bpy.data.objects["Armature"]
    human = bpy.data.objects["Human"]
    for name in ("body_high", "body_mobile"):
        o = bpy.data.objects.get(name)
        if o:
            bpy.data.objects.remove(o)
    mat = material()
    mroot = empty("Muscles", human)
    stats = {}
    geometry = {}
    for lod in ("high", "mobile"):
        d = np.load(C.p(f"lod_{lod}.npz"))
        wd = np.load(C.p(f"weights_{lod}.npz"))
        ld = np.load(C.p(f"labels_{lod}.npz"))
        V, F, ao = d["V"], d["F"], d["ao"]
        bones = [str(b) for b in wd["bones"]]
        idx, w = wd["idx"].astype(np.int64), wd["w"]
        nodes, kinds, groups = [str(x) for x in ld["node"]], [str(x) for x in ld["kind"]], [str(x) for x in ld["group"]]
        fn = ld["face_node"].copy()
        tendon = ld["tendon"] if "tendon" in ld.files else np.ones(len(V), np.float32)
        counts = np.bincount(fn, minlength=len(nodes))
        small = [i for i in range(1, len(nodes)) if 0 < counts[i] < MIN_TRIS]
        for i in small:
            fn[fn == i] = 0
        N = vertex_normals(V, F)
        shade = 0.35 + 0.65 * np.clip(ao, 0, 1)
        gobj = {}
        pieces = []
        for i, node in enumerate(nodes):
            fm = fn == i
            if not fm.any():
                continue
            Fi = F[fm]
            used, inv = np.unique(Fi, return_inverse=True)
            Fi = inv.reshape(-1, 3)
            kind = kinds[i]
            if kind == "connective":
                t = tendon[used, None]
                alb = BELLY[None, :] * (1 - t) + TENDON[None, :] * t
            else:
                alb = (SURF if kind == "surface" else BELLY)[None, :]
            rgb = alb * shade[used, None]
            if kind == "surface":
                parent = human
                props = dict(fitnit_id=node, fitnit_kind="surface", fitnit_group="surface", fitnit_layer="superficial", fitnit_side="center")
            else:
                g = groups[i]
                if g not in gobj:
                    gobj[g] = empty(f"group_{g}_{lod}", mroot, fitnit_kind="group", fitnit_group=g)
                parent = gobj[g]
                side = "left" if node.endswith("_left") else ("right" if node.endswith("_right") else "center")
                props = dict(fitnit_id=node, fitnit_kind=kind, fitnit_group=g, fitnit_layer="superficial", fitnit_side=side)
            ob = make_piece(f"{node}__{lod}", V[used], Fi, N[used], rgb, idx[used], w[used], bones, arm, parent, mat, props)
            pieces.append(ob)
        print(f"[export] {lod}: {len(pieces)} meshes, {len(F)} tris"
              + (f"; {len(small)} tiny label(s) folded into the surface: {[nodes[i] for i in small]}" if small else "") + f" ({time.time() - t0:.0f}s)")
        stats[lod] = dict(meshes=len(pieces), tris=int(len(F)), folded=[nodes[i] for i in small])
        if lod == "high":
            geometry = geometry_of([o for o in pieces if o["fitnit_kind"] != "surface"])
        # glTF node names: the object names carry a __<lod> suffix so both LODs can live in one scene; the
        # exported node must be named by its id, so rename for the export and restore afterwards
        for o in pieces:
            o.name = o["fitnit_id"]
            o.data.name = o["fitnit_id"]
        for g, e in gobj.items():
            e.name = f"group_{g}"
        arm.data.pose_position = "REST"
        gltf(os.path.join(OUT, f"body.{lod}.glb"), [human, arm, mroot] + list(gobj.values()) + pieces, animations=False)
        arm.data.pose_position = "POSE"
        for o in pieces:                 # remove this LOD before building the next
            bpy.data.objects.remove(o)
        for e in gobj.values():
            bpy.data.objects.remove(e)
    with open(os.path.join(OUT, "geometry.json"), "w") as f:
        json.dump(geometry, f)
    with open(os.path.join(OUT, "stats.json"), "w") as f:
        json.dump(stats, f, indent=1)

    # ---- clips: armature only, one per NLA track, plus the neutral stance as a one-frame clip
    ad = arm.animation_data
    tracks = [(t.name, t.strips[0].action) for t in ad.nla_tracks]
    neutral = bpy.data.actions.new("_neutral")
    ad.action = neutral
    for f in (0, 1):
        for pb in arm.pose.bones:
            pb.keyframe_insert("rotation_quaternion", frame=f, group=pb.name)
            if pb.name == "Hips":
                pb.keyframe_insert("location", frame=f, group=pb.name)
    ad.action = None
    tracks.append(("_neutral", neutral))
    arm.data.pose_position = "POSE"
    for name, act in tracks:
        for t in list(ad.nla_tracks):
            ad.nla_tracks.remove(t)
        t = ad.nla_tracks.new()
        t.name = name
        t.strips.new(name, 0, act).name = name
        gltf(os.path.join(OUT, "clips", f"{name}.glb"), [human, arm], animations=True)
    print(f"[export] done: {len(tracks)} clips ({time.time() - t0:.0f}s)")


main()
