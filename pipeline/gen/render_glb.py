"""Render a generated GLB from four sides (untextured, cavity shading) to judge its geometry.

    blender -b -P pipeline/gen/render_glb.py -- <model.glb> <out_prefix> [--zoom x,y,z,scale]

The model is scaled to 1.75 m, stood on the floor and centred. Prints mesh stats.
"""
import sys
import math

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
path, prefix = argv[0], argv[1]
zoom = argv[argv.index("--zoom") + 1] if "--zoom" in argv else None
res = int(argv[argv.index("--res") + 1]) if "--res" in argv else 900

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
if path.endswith(".fbx"):
    bpy.ops.import_scene.fbx(filepath=path)
else:
    bpy.ops.import_scene.gltf(filepath=path)
meshes = [o for o in scene.objects if o.type == "MESH"]
bpy.context.view_layer.update()
pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
size = hi - lo
height_axis = max(range(3), key=lambda i: size[i])
s = 1.75 / size[height_axis]
root = bpy.data.objects.new("root", None)
scene.collection.objects.link(root)
for o in scene.objects:
    if o.parent is None and o is not root:
        o.parent = root
root.scale = (s, s, s)
root.location = -Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z)) * s
bpy.context.view_layer.update()
verts = sum(len(o.data.vertices) for o in meshes)
tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in meshes)
print(f"[glb] {path}: {len(meshes)} mesh objects, {verts} verts, {tris} tris, bbox {tuple(round(x, 3) for x in size)}, up axis {'XYZ'[height_axis]}")

scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light = "STUDIO"
sh.color_type = "SINGLE"
sh.single_color = (0.62, 0.32, 0.28)
sh.show_cavity = True
sh.cavity_type = "BOTH"
sh.cavity_ridge_factor = 1.2
sh.cavity_valley_factor = 1.6
scene.display.render_aa = "8"
w = bpy.data.worlds.new("w")
w.color = (0.02, 0.02, 0.02)
scene.world = w
scene.render.resolution_x = int(res * 0.6) if not zoom else res
scene.render.resolution_y = res
cd = bpy.data.cameras.new("cam")
cd.type = "ORTHO"
cam = bpy.data.objects.new("cam", cd)
scene.collection.objects.link(cam)
scene.camera = cam
if zoom:
    cx, cy, cz, sc = [float(v) for v in zoom.split(",")]
    centre, cd.ortho_scale = Vector((cx, cy, cz)), sc
else:
    centre, cd.ortho_scale = Vector((0, 0, 0.875)), 1.9
# glTF imports with -Y as the model's front when it was authored facing +Z
for name, d in (("front", (0, -1, 0)), ("back", (0, 1, 0)), ("left", (1, 0, 0)), ("q", (0.6, -0.8, 0.12))):
    d = Vector(d).normalized()
    cam.location = centre + d * 6
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = f"{prefix}_{name}.png"
    bpy.ops.render.render(write_still=True)
print("[glb] rendered", prefix)
