"""P3-SAM automatic part segments for the work mesh (run with the partllm env python; see split_v2.py p3sam).

    python v2_p3sam.py <work_gltf.glb> <out.npz>

Writes face centroids (in the GLB's frame) and P3-SAM's per-face segment id. Only the segment borders are used,
as cheap-cut hints in the graph cut.
"""
import os
import sys
import time

import numpy as np
import trimesh

DEMO = os.environ.get("P3SAM_DEMO", os.path.expanduser("~/P3-SAM/demo"))   # P3-SAM checkout
WEIGHTS = os.environ.get("P3SAM_WEIGHTS", os.path.expanduser("~/P3-SAM/weights/p3sam.safetensors"))
src, dst = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
os.chdir(DEMO)
sys.path.insert(0, DEMO)
sys.path.insert(0, os.path.dirname(DEMO))
from auto_mask import AutoMask, set_seed

t0 = time.time()
am = AutoMask(WEIGHTS)
mesh = trimesh.load(src, force="mesh")
set_seed(42)
dbg = os.path.join(os.path.dirname(dst), "p3sam_dbg")
os.makedirs(dbg, exist_ok=True)
aabb, face_ids, m2 = am.predict_aabb(mesh, save_path=dbg, point_num=60000, prompt_num=400, threshold=0.95,
                                     post_process=0, save_mid_res=0, show_info=0, seed=42, is_parallel=0,
                                     clean_mesh_flag=0, prompt_bs=2)
face_ids = np.asarray(face_ids)
np.savez_compressed(dst, centers=np.asarray(m2.triangles_center), labels=face_ids)
print(f"[p3sam] {len(np.unique(face_ids))} segments on {len(face_ids)} faces, {time.time() - t0:.0f}s")
