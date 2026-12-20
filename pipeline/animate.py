"""Stage 6: solve the 12 exercise clips of pipeline/clips.py on the body's rig.

    blender -b -P pipeline/animate.py

Reads build/body/rigged.blend, writes build/body/master.blend (rig + one NLA track per clip, the
armature posed in the neutral anatomical stance) and build/body/clips.json.

The clips are not stored as keyframes: the pose functions (make_clips in clips.py: contacts,
pole vectors, pelvis offsets, spine flexion) are solved again by the same two-bone IK on this skeleton.
The clip definitions were first written for a different, taller reference rig. Three things are
adapted here:

1. Bind pose. This mesh is bound in its own A-pose (arms ~30 degrees out, palms forward), not in the
   anatomical position. make_clips reads the rest elbow and wrist to define "arms hanging" (HANG, the curl),
   so it is handed a neutral stance instead: arms hanging at the sides, palms forward (NEUTRAL_*). Arms that a
   clip leaves free (idle) are solved into that stance, and hand orientations given in absolute terms
   (hand_abs: bar grips, palms on the floor) are measured from the neutral hand, as they were from the old
   rest hand. Pronation keeps its meaning (0 = palm forward) because ForeArmRoll/Hand roll their Z to the back
   of the hand (rig.py); the forearm twist bones carry the difference between the rest twist and the
   wanted one in even steps.
2. Proportions. World-space contacts were placed for the old body. Free reaches simply straighten the arm.
   Where the hands are planted (push-up, plank: floor; pull-up: bar) the body is moved instead, so the
   contact still holds: prone clips pitch a little lower about the toes, the pull-up bar comes down to
   this body's reach. Corrections are printed.
3. The neutral stance is also the pose the exported model shows before any clip plays (export.py).
"""
import os
import sys
import json
import math
import types
import importlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import bpy
from mathutils import Vector as V, Matrix, Quaternion

import common as C

anim = importlib.import_module("clips")
Rx, Ry, Rz, Q, rot, T, frame, two_bone, mirror_v = anim.Rx, anim.Ry, anim.Rz, anim.Q, anim.rot, anim.T, anim.frame, anim.two_bone, anim.mirror_v
PI = math.pi
FORE_ROLLS, ARM_ROLLS = anim.FORE_ROLLS, anim.ARM_ROLLS

NEUTRAL_ABDUCT = math.radians(6)        # upper arm away from the body
NEUTRAL_FORE = (math.radians(9), math.radians(10))   # forearm: abduction (carrying angle), forward flexion
REACH = 0.985                           # planted hands: keep the arm at most this straight


class OwnRig(anim.Rig):
    def __init__(self, arm):
        super().__init__(arm)
        self.L1 = self.len["LeftArm"]
        self.L2 = (self.tail["LeftForeArmRoll"] - self.head["LeftForeArm"]).length
        SH = self.head["LeftArm"]
        du = V((math.sin(NEUTRAL_ABDUCT), 0.0, -math.cos(NEUTRAL_ABDUCT)))
        ab, fl = NEUTRAL_FORE
        df = V((math.sin(ab), -math.sin(fl), -math.cos(ab) * math.cos(fl))).normalized()
        EL = SH + du * self.L1
        WR = EL + df * self.L2
        self.neutral = dict(self.head)
        for S, f in (("Left", lambda v: v), ("Right", mirror_v)):
            self.neutral[S + "ForeArm"] = f(EL)
            self.neutral[S + "Hand"] = f(WR)
        self.hang = WR - SH
        self.elbow0 = EL - SH
        # rest twist of the hand about the forearm, from the elbow's roll to the back of the hand (rig.py)
        self.rest_twist = {}
        for S in ("Left", "Right"):
            zr = self.R[S + "ForeArm"].to_3x3().inverted() @ self.R[S + "ForeArmRoll"].to_3x3().col[2]
            self.rest_twist[S] = math.atan2(zr.x, zr.z)
        # neutral hand frame (arm hanging, palm forward): reference for absolute hand orientations
        self.Rref = dict(self.Rr)
        self._ref = True
        M = self.solve({})
        self._ref = False
        for S in ("Left", "Right"):
            self.Rref[S + "Hand"] = rot(M[S + "Hand"])

    def neutral_arm(self, S, spec):
        spec = dict(spec)
        sgn = 1 if S == "Left" else -1
        swing = spec.pop("_swing", 0.0)
        R = Ry(-sgn * swing).to_3x3()
        f = (lambda v: v) if S == "Left" else mirror_v
        spec.setdefault("wrist", f(R @ self.hang))
        spec.setdefault("elbow_at", f(R @ self.elbow0))
        spec.setdefault("pron", 0.0)
        return spec

    # ------------------------------------------------------------------ solve (clips.Rig.solve, adapted)
    def solve(self, p):
        R, Rr, P = self.R, self.Rr, self.P
        root = p.get("root")
        if root:
            G = T(V(root["at"])) @ Rx(root.get("pitch", 0.0)) @ T(-V(root["pivot"]))
        else:
            G = Matrix.Identity(4)
        Gr = rot(G)
        M = {}
        fkd = p.get("fk", {})

        def fk_q(b):
            if b in fkd:
                return Q(*fkd[b])
            for pre in ("Left", "Right"):
                if b.startswith(pre) and b[len(pre):] in fkd:
                    f, s, t = fkd[b[len(pre):]]
                    return Q(f, s, t) if pre == "Left" else Q(f, -s, -t)
            return None

        def fk(b, q=None):
            q = q if q is not None else fk_q(b)
            base = M[self.parent[b]] @ P[b]
            M[b] = base if q is None else base @ (Rr[b].inverted() @ q @ Rr[b])

        hp = p.get("hips", {})
        M["Hips"] = G @ T(self.head["Hips"] + V(hp.get("d", (0, 0, 0)))) @ Q(*hp.get("rot", (0, 0, 0))) @ Rr["Hips"]
        for b in ("Spine", "Spine1", "Spine2", "Neck", "Head"):
            fk(b)

        for S, sgn in (("Left", 1), ("Right", -1)):
            spec = p.get("arm" + S)
            mirrored = False
            if spec is None and "arms" in p:
                spec, mirrored = p["arms"], sgn < 0
            spec = dict(spec or {})
            if "wrist" not in spec:
                # free arm: hang in the neutral stance (the old rig's rest pose); a clip's small FK swing of the
                # upper arm sideways (idle) becomes a swing of the hanging arm
                swing = fkd.get("Arm", (0, 0, 0))[1] if "Arm" in fkd else 0.0
                spec["_swing"] = swing
                spec = self.neutral_arm("Left", spec)
                mirrored = sgn < 0
            mv = (lambda v: mirror_v(V(v))) if mirrored else (lambda v: V(v))
            elev, protr = spec.get("sh", (0.0, 0.0))
            fk(S + "Shoulder", Rz(-sgn * protr) @ Ry(-sgn * elev))
            p0 = (M[S + "Shoulder"] @ P[S + "Arm"]).to_translation()
            space = spec.get("space", "shoulder")
            if space == "shoulder":
                to_pt = lambda v: p0 + Gr @ v
                to_dir = lambda v: Gr @ v
            elif space == "rest":
                to_pt = lambda v: G @ v
                to_dir = lambda v: Gr @ v
            else:
                to_pt = lambda v: v
                to_dir = lambda v: v
            tgt = to_pt(mv(spec["wrist"]))
            pole = (to_pt(mv(spec["elbow_at"])) - p0) if "elbow_at" in spec else to_dir(mv(spec.get("pole", (0, 1, 0))))
            mid, end, h = two_bone(p0, tgt, pole, self.L1, self.L2)
            M[S + "Arm"] = frame(p0, mid - p0, h)
            M[S + "ForeArm"] = frame(mid, end - mid, h)
            yf = (end - mid).normalized()
            roll0 = frame(mid + yf * self.len[S + "ForeArm"], yf, h)
            if "hand_abs" in spec:
                rx, ry, rz = spec["hand_abs"]
                if mirrored:
                    ry, rz = -ry, -rz
                Hd = rot(Rz(rz) @ Ry(ry) @ Rx(rx)) @ self.Rref[S + "Hand"]
                H0 = rot(roll0 @ P[S + "Hand"])
                q = (Hd @ H0.inverted()).to_quaternion()
                proj = V((q.x, q.y, q.z)).dot(yf)
                phi = 2 * math.atan2(proj, q.w)
                phi = sgn * (((sgn * phi + 0.6) % (2 * PI)) - 0.6)
                M[S + "ForeArmRoll"] = roll0 @ Ry(phi)
                M[S + "Hand"] = T(end) @ Hd
            else:
                phi = sgn * spec.get("pron", 0.0)
                M[S + "ForeArmRoll"] = roll0 @ Ry(phi)
                ext, dev = spec.get("hand", (0.0, 0.0))
                fk(S + "Hand", Ry(sgn * dev) @ Rx(ext))
            # the twist bones carry (wanted twist - rest twist) in even steps from the elbow to the wrist
            dphi = phi - self.rest_twist[S]
            for k in range(1, FORE_ROLLS):
                M[S + f"ForeArmRoll{k}"] = M[S + "ForeArm"] @ P[S + f"ForeArmRoll{k}"] @ Ry(dphi * k / FORE_ROLLS)
            twist = self.arm_twist(S, sgn, M)
            M[S + "ArmRoll"] = M[S + "Arm"] @ Ry(-twist)
            for k in range(1, ARM_ROLLS):
                M[S + f"ArmRoll{k}"] = M[S + "Arm"] @ P[S + f"ArmRoll{k}"] @ Ry(-twist * (1 - k / ARM_ROLLS))
            g, flat = spec.get("grip", 0.0), spec.get("flat", 0.0)
            for b, a, f in (("Fingers1", 1.15, 0.2), ("Fingers2", 1.5, 0.6), ("Fingers3", 0.85, 0.12)):
                M[S + b] = M[self.parent[S + b]] @ P[S + b] @ Rx(-a * g + f * flat)
            fk(S + "Thumb1", Q(0.0, sgn * 0.25 * g, -sgn * 0.75 * g))
            fk(S + "Thumb2", Q(0.0, 0.0, -sgn * 0.55 * g))
            fk(S + "Thumb3", Q(0.0, 0.0, -sgn * 0.55 * g))

            spec = p.get("leg" + S)
            mirrored = False
            if spec is None and "legs" in p:
                spec, mirrored = p["legs"], sgn < 0
            spec = spec or {}
            mv = (lambda v: mirror_v(V(v))) if mirrored else (lambda v: V(v))
            if "ankle" in spec:
                p0 = (M["Hips"] @ P[S + "UpLeg"]).to_translation()
                in_rest = spec.get("space", "world") == "rest"
                tgt = mv(spec["ankle"])
                pole = mv(spec.get("pole", (0, -1, 0)))
                if in_rest:
                    tgt, pole = G @ tgt, Gr @ pole
                mid, end, h = two_bone(p0, tgt, pole, self.len[S + "UpLeg"], self.len[S + "Leg"])
                M[S + "UpLeg"] = frame(p0, mid - p0, h)
                M[S + "Leg"] = frame(mid, end - mid, h)
            else:
                fk(S + "UpLeg")
                fk(S + "Leg")
            pitch, yaw = spec.get("foot_abs", (None, 0.0))
            if pitch is not None:
                M[S + "Foot"] = T((M[S + "Leg"] @ P[S + "Foot"]).to_translation()) @ rot(Rz(sgn * yaw) @ Rx(pitch)) @ Rr[S + "Foot"]
            else:
                fk(S + "Foot")
            if spec.get("toe_abs"):
                M[S + "ToeBase"] = T((M[S + "Foot"] @ P[S + "ToeBase"]).to_translation()) @ rot(Rz(sgn * yaw)) @ Rr[S + "ToeBase"]
            else:
                fk(S + "ToeBase")
        return M

    # ------------------------------------------------------------------ helpers for the retarget
    def shoulder_at(self, pose, S="Left"):
        M = self.solve(pose)
        return (M[S + "Shoulder"] @ self.P[S + "Arm"]).to_translation()

    def reach(self):
        return self.L1 + self.L2


def world_wrist(spec, S):
    w = V(spec["wrist"])
    return w if S == "Left" else mirror_v(w)


def retarget(rig, clips):
    """Keep planted hands planted on a body with other proportions (see module docstring)."""
    by = {c["id"]: c for c in clips}
    Lr = rig.reach() * REACH
    notes = []

    def need(pose):
        """How far the further-away planted hand is beyond comfortable reach (m)."""
        a = pose["arms"]
        out = 0.0
        for S in ("Left", "Right"):
            p0 = rig.shoulder_at(pose, S)
            out = max(out, (world_wrist(a, S) - p0).length - Lr)
        return out

    # prone clips: pitch the body down about the toes until both hands reach the floor
    for cid in ("push_up", "plank"):
        c = by.get(cid)
        if not c:
            continue
        base = c["pose"]

        def make(base):
            def pose(s):
                p = base(s)
                lo, hi = 0.0, 0.5
                if need(p) <= 0:
                    return p
                for _ in range(22):
                    m = 0.5 * (lo + hi)
                    q = dict(p, root=dict(p["root"], pitch=p["root"]["pitch"] + m))
                    if need(q) > 0:
                        lo = m
                    else:
                        hi = m
                return dict(p, root=dict(p["root"], pitch=p["root"]["pitch"] + hi))
            return pose
        c["pose"] = make(base)
        extra = max(c["pose"](s)["root"]["pitch"] - base(s)["root"]["pitch"] for s in (0, 0.5, 1))
        notes.append(f"{cid}: body pitched up to {math.degrees(extra):.1f} deg lower so the hands reach the floor")

    # pull-up: lower the bar (constant over the clip, so the grip does not slide) to this body's reach
    c = by.get("pull_up")
    if c:
        base = c["pose"]
        dz = max(0.0, max(need(base(s)) for s in [i / 10 for i in range(11)])) + 0.002
        for _ in range(4):
            def pose(s, base=base, dz=dz):
                p = base(s)
                a = dict(p["arms"], wrist=V(p["arms"]["wrist"]) - V((0, 0, dz)))
                return dict(p, arms=a)
            extra = max(need(pose(s)) for s in [i / 10 for i in range(11)])
            if extra <= 0:
                break
            dz += extra + 0.002
        c["pose"] = pose
        notes.append(f"pull_up: bar lowered by {dz * 1000:.0f} mm to the body's reach")

    # report free reaches that will simply straighten (no planted contact, so nothing slides)
    for c in clips:
        worst = 0.0
        for i in range(11):
            p = c["pose"](i / 10)
            a = p.get("arms", {})
            if a.get("space") == "world" and "wrist" in a:
                for S in ("Left", "Right"):
                    worst = max(worst, (world_wrist(a, S) - rig.shoulder_at(p, S)).length - rig.reach())
        if worst > 0.002:
            notes.append(f"{c['id']}: world-space grip up to {worst * 1000:.0f} mm beyond reach (arm straightens; no prop to hold)")
    return notes


def make_own_clips(rig):
    proxy = types.SimpleNamespace(head=rig.neutral)
    clips = anim.make_clips(proxy)
    return clips, retarget(rig, clips)


def load_rigged():
    bpy.ops.wm.open_mainfile(filepath=C.p("rigged.blend"))
    return bpy.data.objects["Armature"]


def pose_armature(rig, arm, M):
    B = rig.basis(M)
    for b, (loc, quat) in B.items():
        pb = arm.pose.bones[b]
        pb.rotation_quaternion = quat
        pb.location = loc if b == "Hips" else (0, 0, 0)


def main():
    arm = load_rigged()
    scene = bpy.context.scene
    scene.render.fps = anim.FPS
    rig = OwnRig(arm)
    print(f"[animate] arm reach {rig.reach():.3f} m (upper {rig.L1:.3f}, fore {rig.L2:.3f}); rest twist of the hand "
          f"{math.degrees(rig.rest_twist['Left']):.1f} deg")
    # meshes are not needed while baking (and would be re-evaluated every frame)
    hidden = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in hidden:
        o.modifiers["Armature"].show_viewport = False
    clips, notes = make_own_clips(rig)
    for n in notes:
        print("[retarget]", n)
    if arm.animation_data:
        for t in list(arm.animation_data.nla_tracks):
            arm.animation_data.nla_tracks.remove(t)
    meta = [anim.bake(rig, arm, c) for c in clips]
    for o in hidden:
        o.modifiers["Armature"].show_viewport = True
    # leave the armature in the neutral stance: that is the pose the exported model shows by default
    pose_armature(rig, arm, rig.solve({}))
    scene.frame_start, scene.frame_end = 0, max(m["frames"] for m in meta)
    with open(C.p("clips.json"), "w") as f:
        json.dump(meta, f, indent=1)
    with open(C.p("retarget.json"), "w") as f:
        json.dump({"notes": notes, "reach": rig.reach(), "rest_twist_deg": math.degrees(rig.rest_twist["Left"])}, f, indent=1)
    path = C.p("master.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
    print(f"[animate] {len(meta)} clips:", ", ".join(f"{m['id']}({m['duration']}s)" for m in meta))


if __name__ == "__main__":
    main()
