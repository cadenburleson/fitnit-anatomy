"""Render measured views of the normalised body for placing segmentation seeds.

    blender -b -P pipeline/gen/views.py -- <dir with body.npz> [name ...]

Each view is an orthographic, 1200 px square render of `size` metres, written as view_<name>.png with a
view_<name>.json describing the pixel -> world mapping (and grid_<name>.png with a 50 px grid for reading
coordinates). `dist` is how far in front of `centre` the camera sits: views taken from inside a gap (between
the legs, between arm and thigh) use a short distance so that whatever is behind the camera isn't drawn.
"""
import sys
import json
import math

import bpy
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index("--") + 1:]
D = argv[0]
only = set(argv[1:])

ARM_N = Vector((0.90, 0, 0.43)).normalized()       # outward-and-up normal to the A-pose arm, in the coronal plane
VIEWS = {
    # name: (centre, size, view direction (camera -> body is -dir), image-right vector, camera distance)
    "front": ((0, 0, 1.2), 1.0, (0, -1, 0), (1, 0, 0), 5.0),
    "back": ((0, 0, 1.2), 1.0, (0, 1, 0), (-1, 0, 0), 5.0),
    "left": ((0, 0, 1.2), 1.0, (1, 0, 0), (0, 1, 0), 5.0),
    "head_front": ((0, 0, 1.585), 0.42, (0, -1, 0), (1, 0, 0), 5.0),
    "head_left": ((0, 0, 1.585), 0.42, (1, 0, 0), (0, 1, 0), 5.0),
    "head_back": ((0, 0, 1.585), 0.42, (0, 1, 0), (-1, 0, 0), 5.0),
    "arm_front": ((0.36, 0, 1.12), 0.86, (0, -1, 0), (1, 0, 0), 5.0),
    "arm_back": ((0.36, 0, 1.12), 0.86, (0, 1, 0), (-1, 0, 0), 5.0),
    "arm_top": ((0.36, 0, 1.12), 0.86, tuple(ARM_N), (0, 1, 0), 5.0),
    "leg_front": ((0.09, 0, 0.5), 1.05, (0, -1, 0), (1, 0, 0), 5.0),
    "leg_back": ((0.09, 0, 0.5), 1.05, (0, 1, 0), (-1, 0, 0), 5.0),
    "leg_outer": ((0.09, 0, 0.5), 1.05, (1, 0, 0), (0, 1, 0), 0.26),     # camera at x=0.35: the hand is behind it
    "leg_inner": ((0.09, 0, 0.5), 1.05, (-1, 0, 0), (0, -1, 0), 0.085),  # camera at x=0.005: between the legs
    "foot_top": ((0.1, -0.03, 0.05), 0.36, (0, -0.35, 1), (1, 0, 0), 5.0),
    # close-ups for the narrow limb muscles
    "uarm_front": ((0.27, 0.0, 1.29), 0.42, (0, -1, 0), (1, 0, 0), 5.0),
    "uarm_back": ((0.27, 0.0, 1.29), 0.42, (0, 1, 0), (-1, 0, 0), 5.0),
    "uarm_top": ((0.27, 0.0, 1.29), 0.42, tuple(ARM_N), (0, 1, 0), 5.0),
    "farm_front": ((0.385, 0.0, 1.05), 0.42, (0, -1, 0), (1, 0, 0), 5.0),
    "farm_back": ((0.385, 0.0, 1.05), 0.42, (0, 1, 0), (-1, 0, 0), 5.0),
    "farm_top": ((0.385, 0.0, 1.05), 0.42, tuple(ARM_N), (0, 1, 0), 5.0),
    "hand_front": ((0.48, -0.02, 0.84), 0.3, (0, -1, 0), (1, 0, 0), 5.0),
    "hand_back": ((0.48, -0.02, 0.84), 0.3, (0, 1, 0), (-1, 0, 0), 5.0),
    "thigh_front": ((0.09, 0.0, 0.72), 0.6, (0, -1, 0), (1, 0, 0), 5.0),
    "thigh_back": ((0.09, 0.0, 0.72), 0.6, (0, 1, 0), (-1, 0, 0), 5.0),
    "thigh_outer": ((0.09, 0.0, 0.72), 0.6, (1, 0, 0), (0, 1, 0), 0.26),
    "thigh_inner": ((0.09, 0.0, 0.72), 0.6, (-1, 0, 0), (0, -1, 0), 0.085),
    "shank_front": ((0.08, 0.0, 0.3), 0.6, (0, -1, 0), (1, 0, 0), 5.0),
    "shank_back": ((0.08, 0.0, 0.3), 0.6, (0, 1, 0), (-1, 0, 0), 5.0),
    "shank_outer": ((0.08, 0.0, 0.3), 0.6, (1, 0, 0), (0, 1, 0), 0.26),
    "shank_inner": ((0.08, 0.0, 0.3), 0.6, (-1, 0, 0), (0, -1, 0), 0.085),
}


def main():
    z = np.load(f"{D}/body.npz")
    V, F = z["verts"].astype(float), z["faces"]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    me = bpy.data.meshes.new("body")
    me.from_pydata(V.tolist(), [], F.tolist())
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()
    scene.collection.objects.link(bpy.data.objects.new("body", me))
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
    cd.type = "ORTHO"
    cd.clip_start = 0.0005
    cam = bpy.data.objects.new("cam", cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    for name, (c, size, d, right, dist) in VIEWS.items():
        if only and name not in only:
            continue
        d = Vector(d).normalized()
        r = Vector(right)
        r = (r - d * r.dot(d)).normalized()
        c = Vector(c)
        cd.ortho_scale = size
        cam.location = c + d * dist
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        # make the camera's image-right match `right` (track_quat picks a roll from the Y-up hint)
        m = cam.rotation_euler.to_matrix()
        cam_right = m.col[0]
        ang = math.atan2(cam_right.cross(r).dot(-d), cam_right.dot(r))
        cam.rotation_euler = (m @ Matrix.Rotation(-ang, 3, "Z")).to_euler()
        bpy.context.view_layer.update()
        m = cam.matrix_world.to_3x3()
        scene.render.filepath = f"{D}/view_{name}.png"
        bpy.ops.render.render(write_still=True)
        json.dump(dict(centre=list(c), right=list(m.col[0]), up=list(m.col[1]), ray=list(-d), size=size, px=1200, dist=dist),
                  open(f"{D}/view_{name}.json", "w"))
    print("[views] done")


main()
