"""Workout stills and videos of the anatomy body, with the worked muscles lit up.

    blender -b -P pipeline/render.py -- <exercise id | workout.json> [options]

    --out PATH          .png for a still, .mp4 for one loop of the clip, a folder/ for numbered frames   (build/renders/<id>.png)
    --at 0..1           still: moment of the clip (default: the hardest point, i.e. the end of the first phase)
    --view NAME         front | back | left | right | front-left | front-right | back-left | back-right  (default: per exercise)
    --size WxH          1080x1080
    --engine NAME       cycles (default for stills) | eevee (default for videos, about 10x faster)
    --samples N         48 cycles / 32 eevee
    --turn DEG          video: the camera travels this many degrees round the body over the clip
    --loops N           video: repeat the clip N times
    --no-props          leave out the bar, bench and dumbbells
    --transparent       PNG with alpha, no floor
    --layers a,b        superficial,deep,skeleton (default all)
    --exposure EV       brightness (0.35)
    --dim 0..1          how far the other muscles are greyed out (0.75)

A custom workout is a JSON file: {"name": "...", "clip": "squat", "view": "back-left", "equipment": "barbell",
"muscles": {"primary": ["gluteus_maximus", ...], "secondary": [...], "stabilizer": [...]}}. Muscle ids are the ones in
data/muscles.json, with _left or _right for one side only. `clip` is any id in data/clips.json.
"""
import json
import math
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bpy
import numpy as np
from mathutils import Vector as V

import common as C
from body_scene import Body

FLAGS = {"no-props", "transparent"}
VIEWS = {"front": 0, "front-left": 38, "left": 78, "back-left": 142, "back": 180, "back-right": 218, "right": 282, "front-right": 322,
         "three_quarter": 38, "three_quarter_back": 142}
STILL = {"deadlift": .13}          # clips whose telling moment is not the end of their first phase
BG = (0.0105, 0.0125, 0.0165)


def parse(argv):
    pos, o, i = [], {}, 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--"):
            k = a[2:]
            if k in FLAGS:
                o[k] = True
            else:
                i += 1; o[k] = argv[i]
        else:
            pos.append(a)
        i += 1
    if len(pos) != 1:
        raise SystemExit(__doc__)
    return pos[0], o


def workout(ref):
    if ref.endswith(".json"):
        w = json.load(open(ref)); w.setdefault("id", os.path.splitext(os.path.basename(ref))[0]); w.setdefault("name", w["id"])
    else:
        ex = {e["id"]: e for e in json.load(open(os.path.join(C.ROOT, "data", "exercises.json")))["exercises"]}
        if ref not in ex:
            raise SystemExit(f"unknown exercise {ref!r}; known: {', '.join(sorted(ex))}")
        w = dict(ex[ref])
    known = {m["id"] for m in json.load(open(os.path.join(C.ROOT, "data", "muscles.json")))["muscles"]}; known |= {k.rsplit("_", 1)[0] for k in known}
    bad = [m for ms in w.get("muscles", {}).values() for m in ms if m not in known]
    if bad:
        raise SystemExit(f"unknown muscle id(s): {', '.join(bad)}")
    return w


def node(nt, kind, inputs=None, **props):
    n = nt.nodes.new(kind)
    for k, v in props.items():
        setattr(n, k, v)
    for k, v in (inputs or {}).items():
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, n.inputs[k])
        else:
            n.inputs[k].default_value = v
    return n


def muscle_material():
    m = bpy.data.materials.new("muscle"); m.use_nodes = True; nt = m.node_tree; b = nt.nodes["Principled BSDF"]; ln = nt.links.new
    tex = lambda f, data: (lambda i: (setattr(i.colorspace_settings, "name", "Non-Color") if data else None, i)[1])(bpy.data.images.load(os.path.join(C.ROOT, "assets", "textures", f)))
    uv = node(nt, "ShaderNodeUVMap", uv_map="UVMap").outputs[0]
    alb = node(nt, "ShaderNodeTexImage", {0: uv}, image=tex("fibre_albedo.png", False)).outputs[0]
    nrm = node(nt, "ShaderNodeTexImage", {0: uv}, image=tex("fibre_normal.png", True)).outputs[0]
    col, role = node(nt, "ShaderNodeVertexColor", layer_name="Color").outputs[0], node(nt, "ShaderNodeVertexColor", layer_name="Role")
    bone, ten = (node(nt, "ShaderNodeAttribute", attribute_name=a).outputs["Fac"] for a in ("bone", "tendon"))
    mix = lambda fac, a, c, blend="MIX": node(nt, "ShaderNodeMix", {0: fac, 6: a, 7: c}, data_type="RGBA", blend_type=blend).outputs[2]
    math_ = lambda op, a, c: node(nt, "ShaderNodeMath", {0: a, 1: c}, operation=op).outputs[0]
    flesh = math_("SUBTRACT", 1.0, bone); base = mix(flesh, col, alb, "MULTIPLY")
    # the role colour takes over the hue and keeps the light and dark of the fibres and folds
    lum = node(nt, "ShaderNodeRGBToBW", {0: base}).outputs[0]
    gain = math_("MINIMUM", math_("ADD", math_("MULTIPLY", lum, 6.2), .10), 1.25)
    tint = node(nt, "ShaderNodeVectorMath", {0: role.outputs[0], 1: node(nt, "ShaderNodeCombineXYZ", {0: gain, 1: gain, 2: gain}).outputs[0]}, operation="MULTIPLY").outputs[0]
    k = math_("MULTIPLY", role.outputs[1], math_("SUBTRACT", .96, math_("MULTIPLY", ten, .62)))
    final = mix(k, base, tint); ln(final, b.inputs["Base Color"])
    ln(node(nt, "ShaderNodeNormalMap", {0: math_("MULTIPLY", flesh, .75), 1: nrm}, uv_map="UVMap").outputs[0], b.inputs["Normal"])
    ln(final, b.inputs["Emission Color"]); ln(math_("MULTIPLY", k, .55), b.inputs["Emission Strength"])
    ln(math_("ADD", math_("MULTIPLY", bone, .10), .47), b.inputs["Roughness"])
    b.inputs["Coat Weight"].default_value = .10; b.inputs["Coat Roughness"].default_value = .35
    b.inputs["Subsurface Weight"].default_value = .08; b.inputs["Subsurface Radius"].default_value = (.008, .003, .002); b.inputs["Subsurface Scale"].default_value = .5
    return m


def plain(name, color, rough, metal=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1); b.inputs["Roughness"].default_value = rough; b.inputs["Metallic"].default_value = metal
    return m


# --------------------------------------------------------------------------------------------------------- equipment
def cylinder(name, r, length, mat, bevel=.004, parent=None, x=0.0):
    """A rod along X, its middle at x."""
    n = 64; a = np.linspace(0, 2 * np.pi, n, endpoint=False); h = length / 2
    prof = [(-h, r - bevel), (-h + bevel, r), (h - bevel, r), (h, r - bevel)]
    v = [(x + px, pr * math.cos(q), pr * math.sin(q)) for px, pr in prof for q in a]
    f = [(i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j) for i in range(3) for j in range(n)] + [tuple(range(n))[::-1], tuple(range(3 * n, 4 * n))]
    me = bpy.data.meshes.new(name); me.from_pydata(v, [], f); me.materials.append(mat)
    me.shade_smooth(); ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob); ob.parent = parent
    e = ob.modifiers.new("e", "EDGE_SPLIT"); e.split_angle = math.radians(35)
    return ob


def box(name, size, at, mat, bevel=.02):
    me = bpy.data.meshes.new(name); x, y, z = (s / 2 for s in size)
    me.from_pydata([(a * x, b * y, c * z) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)], [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
    me.materials.append(mat); me.shade_smooth(); ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob); ob.location = at
    b = ob.modifiers.new("b", "BEVEL"); b.width = bevel; b.segments = 5; ob.modifiers.new("n", "WEIGHTED_NORMAL"); return ob


class Props:
    def __init__(self, kinds, rig):
        self.steel, self.rubber, self.pad = plain("steel", (.62, .63, .65), .28, 1), plain("rubber", (.018, .019, .022), .55), plain("pad", (.022, .024, .028), .5)
        self.accent = plain("accent", (.030, .62, .135), .45); self.kinds, self.items = kinds, {}
        L = {k: V(v) for k, v in json.load(open(C.p("landmarks.json"))).items() if isinstance(v, list)}
        # the middle of a closed fist, in the hand bone's own frame
        n = L["hand_normal"].normalized(); fwd = (L["mcp_row"] - L["wrist"]).normalized(); p = L["mcp_row"] - n * .024 + fwd * .010
        self.grip = {}
        for s, q in (("Left", p), ("Right", V((-p.x, p.y, p.z)))):
            self.grip[s] = rig.data.bones[s + "Hand"].matrix_local.inverted() @ q
        e = lambda n: (lambda o: (bpy.context.scene.collection.objects.link(o), setattr(o, "rotation_mode", "QUATERNION"), o)[2])(bpy.data.objects.new(n, None))
        if "barbell" in kinds:
            b = self.items["barbell"] = e("barbell"); cylinder("bar", .0140, 1.62, self.steel, .002, b)
            for s in (-1, 1):
                cylinder("sleeve", .0245, .27, self.steel, .003, b, s * .70); cylinder("collar", .036, .022, self.steel, .003, b, s * .575)
                cylinder("plate", .165, .034, self.rubber, .008, b, s * .606); cylinder("plate2", .125, .026, self.rubber, .007, b, s * .637); cylinder("ring", .0605, .036, self.accent, .004, b, s * .6065)
        if "dumbbells" in kinds:
            for s in ("Left", "Right"):
                d = self.items["db" + s] = e("db" + s); cylinder("handle", .0145, .15, self.steel, .002, d)
                for k in (-1, 1):
                    cylinder("head", .050, .052, self.rubber, .010, d, k * .094); cylinder("cap", .018, .056, self.accent, .004, d, k * .094)
        if "pullup_bar" in kinds:
            b = self.items["barbell"] = e("bar"); cylinder("bar", .0155, 1.5, self.steel, .002, b)

    def fist(self, rig, s):
        return rig.matrix_world @ rig.pose.bones[s + "Hand"].matrix @ self.grip[s]

    def update(self, rig):
        a, b = self.fist(rig, "Left"), self.fist(rig, "Right")
        if "barbell" in self.items:
            o = self.items["barbell"]; o.location = (a + b) / 2; o.rotation_quaternion = (a - b).to_track_quat("X", "Z")
        for s, p in (("Left", a), ("Right", b)):
            if "db" + s in self.items:
                ax = (rig.pose.bones[s + "Fingers1"].matrix.to_3x3().col[0]).normalized(); o = self.items["db" + s]; o.location = p; o.rotation_quaternion = ax.to_track_quat("X", "Z")

    def bench(self, verts):
        """Under the back of somebody lying down: as high as the back is."""
        t = verts[(np.abs(verts[:, 0]) < .12) & (verts[:, 2] > .3)]; top = float(np.quantile(t[:, 2], .004)); ys = np.quantile(t[:, 1], (0.0, 1.0)); y0, y1 = float(ys[0]), float(ys[1])
        self.y = (y0, y1); mid = (y0 + y1) / 2 - .02; ln = y1 - y0 + .10
        box("seat", (.29, ln, .075), (0, mid, top - .036), self.pad, .025); box("rail", (.06, ln - .1, .05), (0, mid, top - .10), self.steel, .008)
        for y in (mid - ln / 2 + .16, mid + ln / 2 - .16):
            box("post", (.055, .055, top - .12), (0, y, (top - .12) / 2), self.steel, .008); box("foot", (.46, .06, .035), (0, y, .0185), self.steel, .008)


# ------------------------------------------------------------------------------------------------------------- stage
def stage(center, radius, height, transparent):
    sc = bpy.context.scene; w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (*BG, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    if not transparent:
        n = 160; a = np.linspace(0, 2 * np.pi, n, endpoint=False); me = bpy.data.meshes.new("floor")
        me.from_pydata([(center.x + 30 * math.cos(q), center.y + 30 * math.sin(q), 0) for q in a], [], [tuple(range(n))]); ob = bpy.data.objects.new("floor", me); sc.collection.objects.link(ob)
        m = bpy.data.materials.new("floor"); m.use_nodes = True; nt = m.node_tree; b = nt.nodes["Principled BSDF"]
        # a pool of light that fades into the background colour, so there is no horizon
        geo = node(nt, "ShaderNodeNewGeometry").outputs["Position"]
        dist = node(nt, "ShaderNodeVectorMath", {0: geo, 1: (center.x, center.y, 0)}, operation="DISTANCE").outputs["Value"]
        k = node(nt, "ShaderNodeMapRange", {0: dist, 1: radius * .7, 2: radius * 3.2, 3: 1.0, 4: 0.0}, interpolation_type="SMOOTHERSTEP").outputs[0]
        b.inputs["Base Color"].default_value = (.030, .033, .040, 1); b.inputs["Roughness"].default_value = .62
        em = node(nt, "ShaderNodeEmission", {0: (*BG, 1)}); mix = node(nt, "ShaderNodeMixShader", {0: k, 1: em.outputs[0], 2: b.outputs[0]}); nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs[0]); me.materials.append(m)
    rig = bpy.data.objects.new("lights", None); sc.collection.objects.link(rig); rig.location = (center.x, center.y, 0); s = radius

    def light(name, p, energy, size, color, aim):
        l = bpy.data.lights.new(name, "AREA"); l.energy = energy * s * s; l.size = size * s; l.color = color; o = bpy.data.objects.new(name, l); sc.collection.objects.link(o); o.parent = rig
        o.location = V(p) * s; o.rotation_euler = (V((0, 0, aim)) - V(p) * s).to_track_quat("-Z", "Y").to_euler()
    z = center.z          # -Y of this rig is toward the camera; it turns with it
    light("key", (-1.5, -2.2, 2.5), 84, 1.3, (1, .965, .92), z); light("fill", (2.4, -1.7, .9), 17, 2.0, (.80, .88, 1), z)
    light("rim", (1.5, 2.0, 2.2), 95, .9, (.74, .87, 1), z); light("rim2", (-1.9, 1.7, 1.2), 42, .9, (1, .88, .78), z); light("top", (0, .1, 3.2), 16, 1.8, (1, 1, 1), z)
    return rig


def main():
    ref, o = parse(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []); w = workout(ref)
    out = o.get("out", os.path.join(C.ROOT, "build", "renders", w["id"] + ".png")); out = os.path.abspath(out); still = out.lower().endswith(".png"); video = out.lower().endswith(".mp4")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=C.p("master.blend")); sc = bpy.context.scene; rig = bpy.data.objects["Armature"]
    clips = {c["id"]: c for c in json.load(open(C.p("clips.json")))}; cid = w.get("clip") or "idle"
    if cid not in clips:
        raise SystemExit(f"unknown clip {cid!r}; known: {', '.join(clips)}")
    clip = clips[cid]; n = clip["frames"]
    layers = o.get("layers", "superficial,deep,skeleton").split(","); body = Body("high", layers); body.ob.data.materials.append(muscle_material())
    bpy.context.view_layer.update(); body.neutral(rig)                                   # master.blend rests in the neutral stance
    roles = {m: r for r in ("stabilizer", "secondary", "primary") for m in w.get("muscles", {}).get(r, [])}; body.paint(roles, float(o.get("dim", .75 if roles else 0)))
    ad = rig.animation_data; act = next(t for t in ad.nla_tracks if t.name == cid).strips[0].action        # played directly: an unmuted
    for t in ad.nla_tracks:                                                                               # track is not evaluated on the first frame
        t.mute = True
    ad.action = act
    if act.slots:
        ad.action_slot = act.slots[0]

    def go(frame):
        sc.frame_set(int(frame), subframe=frame - int(frame)); bpy.context.view_layer.update(); v = body.pose(rig)
        if props:
            props.update(rig)
        return v
    props = None; kinds = set()
    if "no-props" not in o:
        kinds = set(clip.get("props", []))
        if "equipment" in w:
            eq = w["equipment"]; kinds = (kinds - {"barbell"}) | ({"barbell"} if eq == "barbell" else {"dumbbells"} if "dumbbell" in eq else set())
        elif cid == "biceps_curl":
            kinds.add("dumbbells")
        props = Props(kinds, rig)
    lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    ph = clip["phases"]; at = float(o.get("at", w.get("at", STILL.get(cid, ph[0]["end"] if ph and not clip["static"] else 0))))
    for q in [0, at * n] if still else np.linspace(0, n, 9)[:-1]:          # frame the moment, or the whole movement
        v = go(q)
        if q == 0 and "bench" in kinds:
            props.bench(v[body.kind[body.piece] != "skeleton"])
        if still and q != at * n:
            continue
        lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0))
    if {"barbell", "pullup_bar"} & kinds:
        lo[0], hi[0] = min(lo[0], -.80), max(hi[0], .80); lo[2] = min(lo[2], 0)
    width, height = (int(x) for x in o.get("size", "1080x1080").lower().split("x"))
    center = V((lo + hi) / 2); cd = bpy.data.cameras.new("cam"); cam = bpy.data.objects.new("cam", cd); sc.collection.objects.link(cam); sc.camera = cam; cd.lens = 70; cd.sensor_width = 36; cd.sensor_fit = "AUTO"
    view = o.get("view", w.get("view", {"bench_press": "left", "deadlift": "front-left"}.get(cid, w.get("camera", "front-left")))); az = math.radians(VIEWS.get(view, 38)); ex = max(hi - lo) / 2
    lights = stage(center, float(ex) * 1.05, center.z, "transparent" in o)
    corners = [V((x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]

    def aim(a):
        d = V((math.sin(a) * .985, -math.cos(a) * .985, .17)).normalized(); r = d.cross(V((0, 0, 1))).normalized() * -1; u = d.cross(r)
        if u.z < 0:
            u = -u
        tx, ty = (math.tan(math.atan(18 / 70)), math.tan(math.atan(18 / 70)) * height / width) if width >= height else (math.tan(math.atan(18 / 70)) * width / height, math.tan(math.atan(18 / 70)))
        dist = max(max(abs((c - center) @ r) / tx, abs((c - center) @ u) / ty) + (c - center) @ d for c in corners) * 1.06
        cam.location = center + d * dist; cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler(); lights.rotation_euler = (0, 0, a)
    aim(az)
    engine = o.get("engine", "cycles" if still else "eevee"); sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = width, height, 100
    sc.view_settings.view_transform = "AgX"; sc.view_settings.look = "AgX - Punchy"; sc.view_settings.exposure = float(o.get("exposure", .35)); sc.render.film_transparent = "transparent" in o
    sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.color_mode = "RGBA" if "transparent" in o else "RGB"
    if engine == "cycles":
        sc.render.engine = "CYCLES"; sc.cycles.samples = int(o.get("samples", 48)); sc.cycles.use_denoising = True; sc.cycles.max_bounces = 5; p = bpy.context.preferences.addons["cycles"].preferences
        for t in ("OPTIX", "CUDA", "METAL", "HIP", "ONEAPI"):
            try:
                p.compute_device_type = t; p.get_devices()
            except TypeError:
                continue
            if any(d.type == t for d in p.devices):
                for d in p.devices:
                    d.use = d.type == t
                sc.cycles.device = "GPU"; break
    else:
        sc.render.engine = "BLENDER_EEVEE"; sc.eevee.taa_render_samples = int(o.get("samples", 32)); sc.eevee.use_raytracing = True; sc.eevee.use_shadow_jitter_viewport = True
    if still:
        go(at * n); sc.render.filepath = out; bpy.ops.render.render(write_still=True)
        print(f"[render] {w['name']}: {out}"); return
    folder = out if not video else out[:-4] + "_frames"; os.makedirs(folder, exist_ok=True); turn = math.radians(float(o.get("turn", 0))); loops = int(o.get("loops", 1)); total = n * loops
    a, b = (int(x) for x in o.get("part", "0/1").split("/"))                               # several processes can share one video: --part i/N to a folder/
    for i in range(a, total, b):
        go(i % n)
        if turn:
            full = abs(math.degrees(turn)) % 360 == 0; aim(az + (turn * i / total if full else turn / 2 * math.sin(2 * math.pi * i / total)))
        sc.render.filepath = os.path.join(folder, f"{i:05d}.png"); bpy.ops.render.render(write_still=True)
    if video:
        ff = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
        subprocess.run([ff, "-y", "-loglevel", "error", "-framerate", str(clip["fps"]), "-i", os.path.join(folder, "%05d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "17", "-movflags", "+faststart", out], check=True)
        shutil.rmtree(folder)
    print(f"[render] {w['name']}: {total} frames -> {out}")


main()
