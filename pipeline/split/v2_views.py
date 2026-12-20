"""Render measured orthographic views of the canonical work mesh for placing seeds.

    blender -b -P pipeline/split/v2_views.py -- <canon.npz> <out_dir> [name ...]

Canonical frame: +X = model's left, -Y = front, +Z up, height 0.98 (feet at z=-0.49). Each view is a square
`px` render of `size` units; view_<name>.json holds the pixel -> canonical-world mapping used by seeds_v2.py.
"""
import sys
import json
import math

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from v2_viewdefs import VIEWS, PX, HALF_X

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
only = set(argv[2:])

z = np.load(src)
V, F = z["v"].astype(np.float64), z["f"].astype(np.int64)
COL = z["col"].astype(np.float64) if "col" in z.files else None      # optional per-face colours (QA renders)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def make_object(name, Fk):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.ravel())
    me.loops.add(Fk.size)
    me.loops.foreach_set("vertex_index", Fk.ravel())
    me.polygons.add(len(Fk))
    me.polygons.foreach_set("loop_start", np.arange(0, Fk.size, 3))
    me.polygons.foreach_set("loop_total", np.full(len(Fk), 3))
    me.update()
    me.polygons.foreach_set("use_smooth", np.ones(len(Fk), bool))
    if COL is not None:
        ca = me.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
        ca.data.foreach_set("color", np.concatenate([np.repeat(COL[keep_of[name]], 3, axis=0),
                                                     np.ones((Fk.size, 1))], 1).ravel())
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    return ob


cx = V[F].mean(1)[:, 0]
keep_of = {"body": np.ones(len(F), bool)}
OBJ = {None: make_object("body", F)}
for k, x in HALF_X.items():
    if k in VIEWS and (not only or k in only):
        keep_of[k] = (cx > x[0]) & (cx < x[1])
        OBJ[k] = make_object(k, F[keep_of[k]])
scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.color_type, sh.single_color = "STUDIO", "SINGLE", (0.62, 0.40, 0.36)
if COL is not None:
    sh.color_type = "VERTEX"
sh.show_cavity, sh.cavity_type = True, "BOTH"
sh.cavity_ridge_factor, sh.cavity_valley_factor = 1.0, 2.0
scene.display.render_aa = "8"
w = bpy.data.worlds.new("w")
w.color = (0.03, 0.03, 0.03)
scene.world = w
scene.render.resolution_x = scene.render.resolution_y = PX
cd = bpy.data.cameras.new("cam")
cd.type = "ORTHO"
cd.clip_start, cd.clip_end = 0.001, 20.0
cam = bpy.data.objects.new("cam", cd)
scene.collection.objects.link(cam)
scene.camera = cam
for name, (centre, size, d, right, dist) in VIEWS.items():
    if only and name not in only:
        continue
    d = Vector(d).normalized()
    right = Vector(right)
    right = (right - d * right.dot(d)).normalized()
    up = d.cross(right).normalized()            # camera basis: x = right, y = up, z = d (it looks along -d)
    for k, o in OBJ.items():
        o.hide_render = k != (name if name in HALF_X else None)
    cd.ortho_scale = size
    cam.location = Vector(centre) + d * dist
    from mathutils import Matrix
    R = Matrix((right, up, d)).transposed()
    cam.matrix_world = Matrix.Translation(cam.location) @ R.to_4x4()
    scene.render.filepath = f"{out}/view_{name}.png"
    bpy.ops.render.render(write_still=True)
    json.dump(dict(centre=list(centre), right=list(right), up=list(up), ray=list(-d), size=size, px=PX, dist=dist),
              open(f"{out}/view_{name}.json", "w"))
print("[views] rendered", len(only) if only else len(VIEWS))
