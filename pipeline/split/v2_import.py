"""Import source/own/body_v2.glb with Blender and save its triangles in Blender world coordinates.

    blender -b -P pipeline/split/v2_import.py -- <body_v2.glb> <out.npz>

Blender's glTF importer turns glTF (+Y up) into Z up: (x, y, z)_gltf -> (x, -z, y). Everything in source/own/labels is
in this frame, so the output lines up with a plain File > Import of body_v2.glb.
"""
import sys
import bpy
import bmesh
import numpy as np

src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
bm = bmesh.new()
for o in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
    m = bmesh.new()
    m.from_mesh(o.data)
    m.transform(o.matrix_world)
    tmp = bpy.data.meshes.new("tmp")
    m.to_mesh(tmp)
    bm.from_mesh(tmp)
    m.free()
bmesh.ops.triangulate(bm, faces=bm.faces)
bm.verts.index_update()
V = np.array([v.co[:] for v in bm.verts], np.float64)
F = np.array([[v.index for v in f.verts] for f in bm.faces], np.int64)
np.savez_compressed(out, v=V.astype(np.float32), f=F.astype(np.int32))
print(f"[import] {len(V)} verts {len(F)} faces  min {V.min(0).round(4)}  max {V.max(0).round(4)}")
