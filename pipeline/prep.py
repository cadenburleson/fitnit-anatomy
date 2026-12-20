"""Stage 1: import the generated écorché surface and put it in rig space.

    blender -b -P pipeline/prep.py

Reads source/own/body_v2.glb (one fused surface, ~416k verts, A-pose). After Blender's glTF import it is
Z-up, ~0.98 units tall, facing +X with its left at +Y. We turn it to face -Y (left = +X), scale it to
common.HEIGHT and stand it on z = 0 with the midline at x = 0.

Writes build/body/body.npz (V float64 [n,3], F int32 [m,3]) and transform.json: the similarity
transform from Blender-import coordinates (and from raw glTF Y-up coordinates) to rig space, so label files
made in either frame can be mapped onto the rig mesh.
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import numpy as np

import common as C

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=C.SOURCE_GLB)
obs = [o for o in bpy.data.objects if o.type == "MESH"]
assert len(obs) == 1, [o.name for o in obs]
ob = obs[0]
me = ob.data
n = len(me.vertices)
co = np.empty(n * 3)
me.vertices.foreach_get("co", co)
co = co.reshape(-1, 3)
M = np.array(ob.matrix_world)
co = co @ M[:3, :3].T + M[:3, 3]
me.calc_loop_triangles()
F = np.empty(len(me.loop_triangles) * 3, dtype=np.int32)
me.loop_triangles.foreach_get("vertices", F)
F = F.reshape(-1, 3)

# facing: the toes reach further in front of the ankle than the heel reaches behind it
z = co[:, 2]
h = np.ptp(z)
feet = co[z < z.min() + 0.02 * h]
front_axis = 0 if np.ptp(co[:, 0]) < np.ptp(co[:, 1]) else 1      # depth axis = the narrow horizontal one
ankle = co[(z > z.min() + 0.045 * h) & (z < z.min() + 0.055 * h)][:, front_axis]
ac = 0.5 * (ankle.min() + ankle.max())
sgn = 1.0 if feet[:, front_axis].max() - ac > ac - feet[:, front_axis].min() else -1.0
fwd = np.zeros(3); fwd[front_axis] = sgn
up = np.array([0.0, 0.0, 1.0])
left = np.cross(up, fwd)
R = np.stack([left, -fwd, up])          # rows: new x (= left), new y (= back), new z (= up)
v = co @ R.T
s = C.HEIGHT / np.ptp(v[:, 2])
v *= s
v[:, 2] -= v[:, 2].min()
# midline from the trunk between the hips and the armpits (arms and legs excluded by |x| < 0.12 m)
trunk = v[(v[:, 2] > 0.95) & (v[:, 2] < 1.25) & (np.abs(v[:, 0] - np.median(v[:, 0])) < 0.12)]
v[:, 0] -= 0.5 * (trunk[:, 0].min() + trunk[:, 0].max())
# depth: put the ankle joints (middle of the lower leg just above the malleoli) at y = 0.02
ank = v[(v[:, 2] > 0.075) & (v[:, 2] < 0.095)]
v[:, 1] += 0.02 - 0.5 * (ank[:, 1].min() + ank[:, 1].max())
t = v[0] - (co[0] @ R.T) * s        # translation part
A = np.eye(4); A[:3, :3] = R * s; A[:3, 3] = t
# raw glTF (Y-up) -> Blender import (Z-up): (x, y, z) -> (x, -z, y)
G = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=float)
np.savez(C.p("body.npz"), V=v, F=F)
with open(C.p("transform.json"), "w") as f:
    json.dump({"from_blender_import": A.tolist(), "from_gltf": (A @ G).tolist(), "scale": s,
               "source": os.path.relpath(C.SOURCE_GLB, C.ROOT)}, f, indent=1)
print(f"[prep] {n} verts {len(F)} tris, front was {'+-'[sgn < 0]}{'XY'[front_axis]}, scale {s:.4f}, "
      f"bounds {v.min(0).round(3)} {v.max(0).round(3)}")
