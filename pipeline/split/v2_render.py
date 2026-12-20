"""Colour-coded renders of the labelled work mesh (per-face colours), canonical frame.

    blender -b -P pipeline/split/v2_render.py -- <in.npz with v, f, col> <out_dir> [view ...]
"""
import os
import sys

import bpy
import numpy as np
from mathutils import Vector, Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v2_viewdefs import RENDER_VIEWS as VIEWS, HALF_X

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
only = set(argv[2:])
os.makedirs(out, exist_ok=True)

z = np.load(src)
V, F, col = z["v"].astype(np.float64), z["f"].astype(np.int64), z["col"].astype(np.float64)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def make_object(name, keep):
    FL = F[keep]
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.ravel())
    me.loops.add(FL.size)
    me.loops.foreach_set("vertex_index", FL.ravel())
    me.polygons.add(len(FL))
    me.polygons.foreach_set("loop_start", np.arange(0, FL.size, 3))
    me.polygons.foreach_set("loop_total", np.full(len(FL), 3))
    me.update()
    me.polygons.foreach_set("use_smooth", np.ones(len(FL), bool))
    ca = me.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
    ca.data.foreach_set("color", np.concatenate([np.repeat(col[keep], 3, axis=0), np.ones((FL.size, 1))], 1).ravel())
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    return ob


cx = V[F].mean(1)[:, 0]
OBJ = {None: make_object("body", np.ones(len(F), bool))}
for k, x in HALF_X.items():
    if k in VIEWS and (not only or k in only):
        OBJ[k] = make_object(k, (cx > x[0]) & (cx < x[1]))
scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.color_type = "STUDIO", "VERTEX"
sh.show_cavity, sh.cavity_type = True, "BOTH"
sh.cavity_ridge_factor, sh.cavity_valley_factor = 0.6, 1.4
scene.display.render_aa = "8"
w = bpy.data.worlds.new("w")
w.color = (0.03, 0.03, 0.03)
scene.world = w
scene.render.resolution_x = scene.render.resolution_y = 1200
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
    up = d.cross(right).normalized()
    for k, o in OBJ.items():
        o.hide_render = k != (name if name in HALF_X else None)
    cd.ortho_scale = size
    R = Matrix((right, up, d)).transposed()
    cam.matrix_world = Matrix.Translation(Vector(centre) + d * dist) @ R.to_4x4()
    scene.render.filepath = os.path.join(out, f"{name}.png")
    bpy.ops.render.render(write_still=True)
print("[render] done", out)
