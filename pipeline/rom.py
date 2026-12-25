"""Range-of-motion check for the body: one joint at a time near the end of its range, rendered.

    blender -b -P pipeline/rom.py -- [name-filter] [--lod mobile|high] [--res 520]

Test poses are expressed from the neutral stance of animate.OwnRig (arm lengths of this body). Writes build/body/rom/<pose>_<view>.png and sheet_<n>.png contact sheets.
"""
import os
import sys
import math

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bpy
from mathutils import Vector as V

import common as C
import animate as A
from body_scene import Body

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
pos = [a for i, a in enumerate(argv) if not a.startswith("--") and not (i and argv[i - 1] in ("--lod", "--res", "--part"))]
flt = pos[0] if pos else ""
lod = argv[argv.index("--lod") + 1] if "--lod" in argv else "mobile"
RES = int(argv[argv.index("--res") + 1]) if "--res" in argv else 520
part, parts = (int(x) for x in argv[argv.index("--part") + 1].split("/")) if "--part" in argv else (0, 1)     # run N at once
OUT = C.p("rom" if parts == 1 else f"rom/{part}")
os.makedirs(OUT, exist_ok=True)
PI = math.pi

arm = A.load_rigged()
scene = bpy.context.scene
rig = A.OwnRig(arm)
R = rig.reach()
EL, WR = rig.elbow0, rig.hang


def reach(az, el, pole=(0, 1, 0), pron=0.0):
    ce = math.cos(math.radians(el))
    v = V((math.cos(math.radians(az)) * ce, -math.sin(math.radians(az)) * ce, math.sin(math.radians(el)))) * R
    return {"wrist": v, "pole": V(pole), "pron": pron}


def curl(th):
    return {"wrist": EL + (A.Rx(-th) @ (WR - EL)), "elbow_at": EL, "pron": 0.0}


UP = (0, 0.02, 1.25, 1.15)
LOW = (0, 0.02, 0.55, 1.25)
POSES = {
    "rest": ({}, [("front", *UP), ("back", *UP)]),
    "bind": (None, [("front", *UP), ("q", *UP)]),
    "abduct_90": ({"arms": reach(0, 0)}, [("front", *UP), ("back", *UP)]),
    "abduct_135": ({"arms": dict(reach(0, 45), sh=(0.25, 0))}, [("front", *UP), ("back", *UP)]),
    "abduct_170": ({"arms": dict(reach(0, 78), sh=(0.42, 0))}, [("front", *UP), ("back", *UP)]),
    "shoulder_zoom": ({"arms": dict(reach(90, 80, pole=(0.3, -1, 0)), sh=(0.4, 0))}, [("q", 0.15, 0, 1.45, 0.6), ("front", 0.15, 0, 1.45, 0.6), ("qb", 0.15, 0, 1.45, 0.6)]),
    "armpit_zoom": ({"arms": reach(0, 0)}, [("front", 0.2, 0, 1.3, 0.5), ("back", 0.2, 0, 1.3, 0.5)]),
    "flex_90": ({"arms": reach(90, 0, pole=(0, 0.2, -1))}, [("q", *UP), ("left", *UP)]),
    "flex_170": ({"arms": dict(reach(90, 80, pole=(0.3, -1, 0)), sh=(0.4, 0))}, [("q", *UP), ("left", *UP)]),
    "extend_45": ({"arms": {"wrist": V((0.08, 0.37, -0.38)) * (R / 0.535), "pole": V((0, 0.3, 1))}}, [("left", *UP), ("qb", *UP)]),
    "hadduct": ({"arms": {"wrist": V((-0.26, -0.44, 0.0)) * (R / 0.535), "pole": V((0.4, 0.3, -1))}}, [("front", *UP), ("qt", *UP)]),
    "elbow_90": ({"arms": curl(1.45)}, [("q", *UP), ("left", *UP)]),
    "elbow_145": ({"arms": curl(2.4)}, [("q", *UP), ("left", *UP)]),
    "elbow_zoom": ({"arms": curl(2.4)}, [("left", 0.2, 0, 1.2, 0.55), ("front", 0.22, 0, 1.2, 0.55)]),
    "pronate_90": ({"arms": dict(curl(1.45), pron=PI / 2)}, [("q", *UP)]),
    "pronate_180": ({"arms": dict(curl(1.45), pron=PI)}, [("q", *UP)]),
    "wrist_flex": ({"arms": dict(curl(1.45), hand=(-0.9, 0))}, [("left", 0.25, -0.2, 1.1, 0.6)]),
    "wrist_ext": ({"arms": dict(curl(1.45), hand=(0.9, 0))}, [("left", 0.25, -0.2, 1.1, 0.6)]),
    "shrug": ({"arms": {"sh": (0.35, 0.0)}}, [("front", *UP), ("back", *UP)]),
    "protract": ({"arms": {"sh": (0.0, 0.3)}}, [("qt", *UP), ("back", *UP)]),
    "hip_flex_90": ({"fk": {"LeftUpLeg": (-1.57, 0, 0), "LeftLeg": (1.57, 0, 0)}}, [("left", *LOW), ("q", *LOW)]),
    "hip_flex_120": ({"fk": {"UpLeg": (-2.05, 0, 0), "Leg": (2.2, 0, 0)}}, [("left", *LOW), ("qb", *LOW)]),
    "squat_zoom": ({"fk": {"UpLeg": (-1.9, 0, 0), "Leg": (2.2, 0, 0)}}, [("left", 0, -0.15, 0.75, 0.9), ("qb", 0, -0.1, 0.75, 0.9)]),
    "hip_abduct_40": ({"fk": {"LeftUpLeg": (0, -0.7, 0)}}, [("front", *LOW), ("back", *LOW)]),
    "hip_extend_25": ({"fk": {"LeftUpLeg": (0.44, 0, 0)}}, [("left", *LOW), ("qb", *LOW)]),
    "hip_rot": ({"fk": {"LeftUpLeg": (0, 0, 0.6), "RightUpLeg": (0, 0, 0.6)}}, [("front", *LOW)]),
    "knee_90": ({"fk": {"Leg": (1.57, 0, 0)}}, [("left", *LOW), ("back", *LOW)]),
    "knee_140": ({"fk": {"Leg": (2.45, 0, 0)}}, [("left", *LOW)]),
    "knee_zoom": ({"fk": {"Leg": (2.45, 0, 0)}}, [("left", 0.08, 0.1, 0.5, 0.7), ("back", 0.08, 0.1, 0.5, 0.7)]),
    "ankle_plantar": ({"fk": {"Foot": (0.7, 0, 0)}}, [("left", 0, 0, 0.25, 0.6)]),
    "ankle_dorsi": ({"fk": {"Foot": (-0.4, 0, 0), "ToeBase": (-0.6, 0, 0)}}, [("left", 0, 0, 0.25, 0.6)]),
    "spine_flex": ({"fk": {"Spine": (0.3, 0, 0), "Spine1": (0.35, 0, 0), "Spine2": (0.25, 0, 0)}}, [("left", *UP), ("q", *UP)]),
    "spine_extend": ({"fk": {"Spine": (-0.2, 0, 0), "Spine1": (-0.25, 0, 0), "Spine2": (-0.15, 0, 0)}}, [("left", *UP)]),
    "spine_side": ({"fk": {"Spine": (0, 0.2, 0), "Spine1": (0, 0.25, 0), "Spine2": (0, 0.15, 0)}}, [("front", *UP), ("back", *UP)]),
    "spine_twist": ({"fk": {"Spine": (0, 0, 0.2), "Spine1": (0, 0, 0.35), "Spine2": (0, 0, 0.25)}}, [("front", *UP), ("back", *UP)]),
    "neck_flex": ({"fk": {"Neck": (0.45, 0, 0), "Head": (0.3, 0, 0)}}, [("left", 0, 0, 1.5, 0.6)]),
    "neck_extend": ({"fk": {"Neck": (-0.45, 0, 0), "Head": (-0.3, 0, 0)}}, [("left", 0, 0, 1.5, 0.6)]),
    "neck_rot": ({"fk": {"Neck": (0, 0, 0.6), "Head": (0, 0, 0.5)}}, [("front", 0, 0, 1.5, 0.6), ("back", 0, 0, 1.5, 0.6)]),
}

body = Body(lod)
A.pose_armature(rig, arm, rig.solve({}))
bpy.context.view_layer.update()
body.neutral(arm)
scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.color_type, sh.show_cavity, sh.cavity_type = "STUDIO", "VERTEX", True, "BOTH"
sh.cavity_valley_factor = sh.curvature_valley_factor = 1.5
scene.display.render_aa = "5"
w = bpy.data.worlds.new("w")
w.color = (0.02, 0.02, 0.02)
scene.world = w
scene.render.resolution_x = scene.render.resolution_y = RES
cd = bpy.data.cameras.new("cam")
cd.type = "ORTHO"
cam = bpy.data.objects.new("cam", cd)
scene.collection.objects.link(cam)
scene.camera = cam
DIRS = {"front": (0, -1, 0), "back": (0, 1, 0), "left": (1, 0, 0), "right": (-1, 0, 0), "q": (0.6, -0.8, 0.15),
        "qb": (0.6, 0.8, 0.15), "qt": (0.5, -0.6, 0.6)}

files = []
for i, (name, (spec, views)) in enumerate(POSES.items()):
    if i % parts != part:
        continue
    if flt and flt not in name:
        continue
    if spec is None:
        arm.data.pose_position = "REST"
    else:
        arm.data.pose_position = "POSE"
        A.pose_armature(rig, arm, rig.solve(spec))
    bpy.context.view_layer.update()
    body.pose(arm)
    for view, cx, cy, cz, sc in views:
        d = V(DIRS[view]).normalized()
        cd.ortho_scale = sc
        cam.location = V((cx, cy, cz)) + d * 6
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        path = os.path.join(OUT, f"{name}_{view}.png")
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        files.append(path)
print("[rom] rendered", len(files))
with open(os.path.join(OUT, "files.txt"), "w") as f:
    f.write("\n".join(files))
try:
    from PIL import Image, ImageDraw
except ImportError:      # Blender's Python has no Pillow: tile with the system Python instead
    import subprocess
    subprocess.run(["python3", os.path.join(HERE, "preview.py"), "--sheets", OUT], check=False)
    Image = None
if Image:
    for i in range(0, len(files), 12):
        chunk = files[i:i + 12]
        cell = 400
        sheet = Image.new("RGB", (4 * cell, ((len(chunk) + 3) // 4) * cell), (10, 10, 10))
        dr = ImageDraw.Draw(sheet)
        for j, fp in enumerate(chunk):
            im = Image.open(fp).convert("RGB")
            im.thumbnail((cell, cell))
            sheet.paste(im, ((j % 4) * cell, (j // 4) * cell))
            dr.text(((j % 4) * cell + 6, (j // 4) * cell + 4), os.path.basename(fp)[:-4], fill=(120, 255, 160))
        sheet.save(os.path.join(OUT, f"sheet_{i // 12}.png"))
