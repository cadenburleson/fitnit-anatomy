"""Normalise a generated GLB and render measured views for placing segmentation seeds.

    blender -b -P pipeline/gen/prep.py -- <model.glb> <out_dir> [--rotz DEG]

Writes <out_dir>/body.npz (verts, faces in metres: +X = the model's left, -Y = front, +Z = up, feet at z=0,
height 1.75 m, centred on the body's midline) and <out_dir>/view_<name>.png for front/back/left/right of the
torso, each 1200 px square covering 1.0 m, plus view_<name>.json with the mapping from pixels to world.
"""
import sys
import json
import math

import bpy
import bmesh
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index("--") + 1:]
path, out = argv[0], argv[1]
rotz = float(argv[argv.index("--rotz") + 1]) if "--rotz" in argv else -90.0

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=path)
meshes = [o for o in scene.objects if o.type == "MESH"]
bm = bmesh.new()
for o in meshes:
    m = bmesh.new()
    m.from_mesh(o.data)
    m.transform(o.matrix_world)
    tmp = bpy.data.meshes.new("tmp")
    m.to_mesh(tmp)
    bm.from_mesh(tmp)
    m.free()
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
bmesh.ops.triangulate(bm, faces=bm.faces)
bm.transform(Matrix.Rotation(math.radians(rotz), 4, "Z"))
co = np.array([v.co[:] for v in bm.verts])
lo, hi = co.min(0), co.max(0)
s = 1.75 / (hi[2] - lo[2])
co = (co - np.array([(lo[0] + hi[0]) / 2, 0, lo[2]])) * s
# centre front-to-back on the torso (median y of the chest band), not the bbox, which the feet skew
band = co[(co[:, 2] > 1.2) & (co[:, 2] < 1.4) & (np.abs(co[:, 0]) < 0.12)]
co[:, 1] -= np.median(band[:, 1]) if len(band) else 0
bm.verts.ensure_lookup_table()
for v, p in zip(bm.verts, co):
    v.co = p
faces = np.array([[v.index for v in f.verts] for f in bm.faces], dtype=np.int32)
np.savez_compressed(f"{out}/body.npz", verts=co.astype(np.float32), faces=faces)
print(f"[prep] {len(co)} verts, {len(faces)} tris, scale {s:.4f}, bbox {np.round(co.max(0) - co.min(0), 3)}")

me = bpy.data.meshes.new("body")
bm.to_mesh(me)
bm.free()
ob = bpy.data.objects.new("body", me)
scene.collection.objects.link(ob)
for o in meshes:
    bpy.data.objects.remove(o, do_unlink=True)
for p in me.polygons:
    p.use_smooth = True

scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.color_type, sh.single_color = "STUDIO", "SINGLE", (0.62, 0.36, 0.32)
sh.show_cavity, sh.cavity_type = True, "BOTH"
sh.cavity_ridge_factor, sh.cavity_valley_factor = 1.0, 2.0
scene.display.render_aa = "8"
w = bpy.data.worlds.new("w")
w.color = (0.03, 0.03, 0.03)
scene.world = w
scene.render.resolution_x = scene.render.resolution_y = 1200
cd = bpy.data.cameras.new("cam")
cd.type, cd.ortho_scale = "ORTHO", 1.0
cam = bpy.data.objects.new("cam", cd)
scene.collection.objects.link(cam)
scene.camera = cam
CZ = 1.2
VIEWS = {"front": ((0, -1, 0), (1, 0, 0)), "back": ((0, 1, 0), (-1, 0, 0)),
         "left": ((1, 0, 0), (0, 1, 0)), "right": ((-1, 0, 0), (0, -1, 0))}
for name, (d, right) in VIEWS.items():
    d = Vector(d)
    cam.location = Vector((0, 0, CZ)) + d * 5
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = f"{out}/view_{name}.png"
    bpy.ops.render.render(write_still=True)
    # pixel (u, v) -> world: centre + right * (u/1200 - 0.5) + up * (0.5 - v/1200); ray direction -d
    json.dump(dict(centre=[0, 0, CZ], right=list(right), up=[0, 0, 1], ray=[-x for x in d], size=1.0, px=1200),
              open(f"{out}/view_{name}.json", "w"))
print("[prep] views rendered")
