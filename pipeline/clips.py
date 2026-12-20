"""The exercise clips, as code: pose functions, timing curves, the two-bone IK solver and the baker.

Imported by animate.py (Blender), which solves every clip on the body's own rig. Nothing here reads a model;
the clips are defined relative to the rig's joint positions (rig.head[...]) and in absolute metres.

Every clip is defined by
  * a pose function  pose(s) -> pose spec, where s in [0, 1] is the rep
    progress (0 = start position, 1 = end of the first phase), and
  * a timing curve   [(seconds, s, phase_label), ...] that loops back to s=0.

Pose specs describe *contacts and joint intent* (where the ankles and wrists
are, which way knees/elbows point, pelvis position and pitch, spine flexion).
An analytic two-bone IK solver turns that into bone matrices, so feet stay
planted and hands stay on the bar exactly, at every frame. Adding an exercise
means adding one pose function and one timing curve (see docs/ADDING.md).

Axes (armature space, metres): +X = model's left, -Y = front, +Z = up.
Angles in radians. "flex" is rotation about +X: positive tips the top of the
bone forward (spine/hip flexion); for a hanging limb positive swings it back.
"""
import math

import bpy
from mathutils import Vector as V, Matrix, Quaternion

FPS = 30
ARM_ROLLS, FORE_ROLLS = 4, 6   # twist bones per upper arm / forearm; must match rig.py
PI = math.pi


def Rx(a): return Matrix.Rotation(a, 4, "X")
def Ry(a): return Matrix.Rotation(a, 4, "Y")
def Rz(a): return Matrix.Rotation(a, 4, "Z")
def Q(flex=0.0, side=0.0, twist=0.0): return Rz(twist) @ Ry(side) @ Rx(flex)
def rot(M): return M.to_3x3().to_4x4()
def T(v): return Matrix.Translation(v)


def lerp(a, b, s):
    if isinstance(a, (int, float)):
        return a + (b - a) * s
    if isinstance(a, V):
        return a.lerp(b, s)
    return type(a)(lerp(x, y, s) for x, y in zip(a, b))


def mirror_v(v):
    return V((-v.x, v.y, v.z))


def frame(origin, ydir, xhint):
    """Bone matrix with Y along ydir and X as close to xhint as possible."""
    y = ydir.normalized()
    z = xhint.cross(y)
    if z.length < 1e-8:
        z = y.orthogonal()
    z.normalize()
    x = y.cross(z)
    M = Matrix((x, y, z)).transposed().to_4x4()
    M.translation = origin
    return M


def two_bone(p0, target, pole, L1, L2):
    a = target - p0
    d = max(abs(L1 - L2) + 1e-4, min(a.length, L1 + L2 - 1e-4))
    ah = a.normalized()
    k = pole - pole.dot(ah) * ah
    if k.length < 1e-6:
        k = ah.orthogonal()
    k.normalize()
    h = ah.cross(k).normalized()
    ca = (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)
    sa = math.sqrt(max(0.0, 1 - ca * ca))
    mid = p0 + L1 * (ca * ah + sa * k)
    end = p0 + d * ah
    return mid, end, h


class Rig:
    def __init__(self, arm):
        self.arm = arm
        bones = arm.data.bones
        self.names = [b.name for b in bones]
        self.R = {b.name: b.matrix_local.copy() for b in bones}
        self.Rr = {n: rot(m) for n, m in self.R.items()}
        self.parent = {b.name: (b.parent.name if b.parent else None) for b in bones}
        self.P = {n: (self.R[self.parent[n]].inverted() @ self.R[n]) for n in self.names if self.parent[n]}
        self.head = {b.name: b.head_local.copy() for b in bones}
        self.tail = {b.name: b.tail_local.copy() for b in bones}
        self.len = {b.name: b.length for b in bones}
        # depth-first order so parents are always solved first
        self.order = []
        def walk(n):
            self.order.append(n)
            for c in self.names:
                if self.parent[c] == n:
                    walk(c)
        walk("Hips")

    # ------------------------------------------------------------ solve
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
                if b.startswith(pre) and b[len(pre):] in fkd:  # symmetric spec, mirrored for the right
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
            # ---------------- arm
            spec = p.get("arm" + S)
            mirrored = False
            if spec is None and "arms" in p:
                spec, mirrored = p["arms"], sgn < 0
            spec = spec or {}
            mv = (lambda v: mirror_v(V(v))) if mirrored else (lambda v: V(v))
            elev, protr = spec.get("sh", (0.0, 0.0))
            fk(S + "Shoulder", Rz(-sgn * protr) @ Ry(-sgn * elev))
            if "wrist" in spec:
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
                L1 = self.len[S + "Arm"]
                L2 = (self.tail[S + "ForeArmRoll"] - self.head[S + "ForeArm"]).length
                mid, end, h = two_bone(p0, tgt, pole, L1, L2)
                M[S + "Arm"] = frame(p0, mid - p0, h)
                M[S + "ForeArm"] = frame(mid, end - mid, h)
                yf = (end - mid).normalized()
                roll0 = frame(mid + yf * self.len[S + "ForeArm"], yf, h)
                if "hand_abs" in spec:
                    rx, ry, rz = spec["hand_abs"]
                    if mirrored:
                        ry, rz = -ry, -rz
                    Hd = rot(Rz(rz) @ Ry(ry) @ Rx(rx)) @ Rr[S + "Hand"]
                    H0 = rot(roll0 @ P[S + "Hand"])
                    q = (Hd @ H0.inverted()).to_quaternion()
                    proj = V((q.x, q.y, q.z)).dot(yf)
                    phi = 2 * math.atan2(proj, q.w)
                    phi = sgn * (((sgn * phi + 0.6) % (2 * PI)) - 0.6)  # resolve the +-180 deg ambiguity as pronation
                    M[S + "ForeArmRoll"] = roll0 @ Ry(phi)
                    M[S + "Hand"] = T(end) @ Hd
                else:
                    phi = sgn * spec.get("pron", 0.0)
                    M[S + "ForeArmRoll"] = roll0 @ Ry(phi)
                    ext, dev = spec.get("hand", (0.0, 0.0))
                    fk(S + "Hand", Ry(sgn * dev) @ Rx(ext))
                # pronation builds up evenly along the forearm, reaching all of it at the wrist
                for k in range(1, FORE_ROLLS):
                    M[S + f"ForeArmRoll{k}"] = M[S + "ForeArm"] @ P[S + f"ForeArmRoll{k}"] @ Ry(phi * k / FORE_ROLLS)
            else:
                for b in ["Arm", "ForeArm"] + [f"ForeArmRoll{k}" for k in range(1, FORE_ROLLS)] + ["ForeArmRoll", "Hand"]:
                    fk(S + b)
            twist = self.arm_twist(S, sgn, M)
            M[S + "ArmRoll"] = M[S + "Arm"] @ Ry(-twist)                                    # shoulder end: swing only
            for k in range(1, ARM_ROLLS):                                                   # and in even steps to the elbow
                M[S + f"ArmRoll{k}"] = M[S + "Arm"] @ P[S + f"ArmRoll{k}"] @ Ry(-twist * (1 - k / ARM_ROLLS))
            # fingers: grip 0 = open hand (rest), 1 = closed around a bar
            # "flat" straightens the naturally curled resting fingers, for palms pressed on the floor
            g, flat = spec.get("grip", 0.0), spec.get("flat", 0.0)
            for b, a, f in (("Fingers1", 1.15, 0.2), ("Fingers2", 1.5, 0.6), ("Fingers3", 0.85, 0.12)):
                M[S + b] = M[self.parent[S + b]] @ P[S + b] @ Rx(-a * g + f * flat)
            fk(S + "Thumb1", Q(0.0, sgn * 0.25 * g, -sgn * 0.75 * g))
            fk(S + "Thumb2", Q(0.0, 0.0, -sgn * 0.55 * g))
            fk(S + "Thumb3", Q(0.0, 0.0, -sgn * 0.55 * g))

            # ---------------- leg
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

    def arm_twist(self, S, sgn, M):
        """Axial twist (radians) of the upper arm about its own axis.

        Twist is measured against a twist-free reference frame obtained by swinging the arm from the T-pose
        direction, whose singularity (arm pointing medially through the chest) is never reached.
        """
        Lm = ((M[S + "Shoulder"] @ self.P[S + "Arm"]).inverted() @ M[S + "Arm"]).to_3x3()
        Y = V((0, 1, 0))
        r = (self.Rr[S + "Arm"].to_3x3().inverted() @ V((sgn, 0, 0))).normalized()
        d = (Lm @ Y).normalized()
        F0 = r.rotation_difference(d).to_matrix() @ Y.rotation_difference(r).to_matrix()
        q = (F0.inverted() @ Lm).to_quaternion()
        ang = 2 * math.atan2(q.y, q.w)
        return (ang + PI) % (2 * PI) - PI

    def basis(self, M):
        out = {}
        for b in self.order:
            base = (M[self.parent[b]] @ self.P[b]) if self.parent[b] else self.R[b]
            loc, quat, _ = (base.inverted() @ M[b]).decompose()
            if b != "Hips" and loc.length > 2e-3:
                raise RuntimeError(f"{b}: IK left a {loc.length * 1000:.1f} mm gap")
            out[b] = (loc, quat)
        return out


# ====================================================================== clips
def make_clips(rig):
    SH, EL, WR = rig.head["LeftArm"], rig.head["LeftForeArm"], rig.head["LeftHand"]
    ANK, TOE = rig.head["LeftFoot"], rig.head["LeftToeBase"]
    HANG = WR - SH                      # relaxed arm, shoulder space
    GRIP_OVER = (0.0, PI, 0.0)          # fingers up, palm forward (bar overhead / bench)
    GRIP_DOWN = (0.0, 0.0, PI)          # fingers down, palm back (deadlift)
    PALM_FLOOR = (-PI / 2, PI, 0.0)     # fingers toward head, palm on floor (prone)
    PRONE_PIVOT = V((0, TOE.y, TOE.z))  # body pivots about the toe joints when prone
    clips = []

    def clip(cid, name, pose, curve, **extra):
        clips.append(dict(id=cid, name=name, pose=pose, curve=curve, **extra))

    # ---- idle: quiet breathing
    def idle(s):
        return {"hips": {"d": (0, 0, -0.002 * s)},
                "fk": {"Spine1": (-0.008 * s, 0, 0), "Spine2": (-0.022 * s, 0, 0), "Neck": (0.012 * s, 0, 0),
                       "Head": (0.01 * s, 0, 0), "Arm": (0, 0.012 * s, 0)},
                "arms": {"sh": (0.035 * s, 0.0)}}
    clip("idle", "Idle", idle, [(0, 0, None), (2.0, 1, "inhale"), (4.0, 0, "exhale")])

    # ---- static reference poses
    def t_pose(s):
        return {"arms": {"wrist": V((0.535, 0.0, 0.0)), "pole": V((0, 1, 0)), "pron": PI / 2}}
    clip("t_pose", "T-pose", t_pose, [(0, 0, None), (1.0, 0, None)], static=True)

    def a_pose(s):
        return {"arms": {"wrist": V((0.375, 0.0, -0.375)), "pole": V((0, 1, 0)), "pron": PI / 2}}
    clip("a_pose", "A-pose", a_pose, [(0, 0, None), (1.0, 0, None)], static=True)

    # ---- squat (bodyweight, arms counterbalance)
    def squat(s):
        return {"hips": {"d": (0, lerp(0.0, 0.215, s), lerp(-0.012, -0.415, s)), "rot": (lerp(0.0, 0.50, s), 0, 0)},
                "fk": {"Spine": (0.08 * s, 0, 0), "Spine1": (0.07 * s, 0, 0), "Spine2": (0.04 * s, 0, 0),
                       "Neck": (-0.30 * s, 0, 0), "Head": (-0.22 * s, 0, 0)},
                "legs": {"ankle": V((0.17, ANK.y, ANK.z)), "pole": V((0.38, -1, 0)), "foot_abs": (0.0, 0.28), "toe_abs": True},
                "arms": {"wrist": lerp(HANG, V((0.03, -0.50, 0.03)), s), "pole": lerp(V((0, 1, 0)), V((0.6, 0.2, -1)), s),
                         "pron": lerp(1.1, 1.5, s), "sh": (0.0, 0.12 * s)}}
    clip("squat", "Squat", squat, [(0, 0, None), (1.3, 1, "eccentric"), (1.6, 1, "hold"), (2.6, 0, "concentric"), (3.0, 0, "hold")])

    # ---- push-up
    def pushup(s):
        return {"root": {"pitch": lerp(1.245, 1.50, s), "pivot": PRONE_PIVOT, "at": V((0, 0.80, TOE.z))},
                "fk": {"Neck": (-0.22, 0, 0), "Head": (-0.16, 0, 0)},
                "legs": {"toe_abs": True},
                "arms": {"space": "world", "wrist": V((0.25, -0.50, 0.058)), "pole": V((0.9, 1, 0.15)),
                         "hand_abs": PALM_FLOOR, "flat": 1.0, "sh": (0.0, lerp(0.16, -0.14, s))}}
    clip("push_up", "Push-up", pushup, [(0, 0, None), (1.1, 1, "eccentric"), (1.3, 1, "hold"), (2.2, 0, "concentric"), (2.6, 0, "hold")])

    # ---- plank (forearm, isometric)
    def plank(s):
        return {"root": {"pitch": 1.418 - 0.006 * s, "pivot": PRONE_PIVOT, "at": V((0, 0.80, TOE.z))},
                "fk": {"Neck": (-0.14, 0, 0), "Head": (-0.10, 0, 0), "Spine2": (-0.012 * s, 0, 0)},
                "legs": {"toe_abs": True},
                "arms": {"space": "world", "wrist": V((0.165, -0.785, 0.052)), "elbow_at": V((0.20, -0.535, 0.05)),
                         "hand_abs": PALM_FLOOR, "flat": 1.0, "sh": (0.0, 0.14)}}
    clip("plank", "Plank", plank, [(0, 0, None), (1.6, 1, "isometric"), (3.2, 0, "isometric")])

    # ---- biceps curl (supinated, both arms)
    def curl(s):
        th = lerp(0.05, 2.25, s)
        E = (EL - SH) + V((0, -0.035 * s, 0.012 * s))
        wrist = E + (Rx(-th) @ (WR - EL))
        return {"arms": {"wrist": wrist, "elbow_at": E, "pron": 0.0, "hand": (-0.18 * s, 0.0), "grip": 0.95},
                "fk": {"Spine2": (-0.015 * s, 0, 0)}}
    clip("biceps_curl", "Biceps curl", curl, [(0, 0, None), (1.1, 1, "concentric"), (1.4, 1, "hold"), (2.7, 0, "eccentric"), (3.0, 0, "hold")])

    # ---- pull-up (overhand)
    def pullup(s):
        return {"hips": {"d": (0, lerp(0.0, 0.07, s), lerp(0.30, 0.79, s)), "rot": (lerp(0.02, -0.14, s), 0, 0)},
                "fk": {"Spine1": (-0.05 * s, 0, 0), "Spine2": (-0.10 * s, 0, 0), "Neck": (-0.10 * s, 0, 0), "Head": (-0.14 * s, 0, 0),
                       "UpLeg": (lerp(-0.06, -0.20, s), 0, 0), "Leg": (lerp(0.25, 0.75, s), 0, 0), "Foot": (0.45, 0, 0)},
                "arms": {"space": "world", "wrist": V((0.30, 0.0, 2.235)), "pole": lerp(V((1, 0.45, 0.1)), V((0.55, 0.30, -1)), s),
                         "hand_abs": GRIP_OVER, "grip": 1.0, "sh": (lerp(0.34, -0.04, s), lerp(0.0, -0.16, s))}}
    clip("pull_up", "Pull-up", pullup, [(0, 0, None), (1.2, 1, "concentric"), (1.5, 1, "hold"), (2.9, 0, "eccentric"), (3.3, 0, "hold")],
         props=["pullup_bar"])

    # ---- bench press (barbell)
    def bench(s):
        return {"root": {"pitch": -PI / 2, "pivot": V((0, 0, 0)), "at": V((0, -1.0, 0.55))},
                "fk": {"Spine1": (-0.07, 0, 0), "Spine2": (-0.05, 0, 0)},
                "legs": {"ankle": V((0.20, -0.52, ANK.z)), "pole": V((0.18, -0.3, 1)), "foot_abs": (0.0, 0.22), "toe_abs": True},
                "arms": {"space": "world", "wrist": lerp(V((0.30, 0.37, 1.03)), V((0.30, 0.30, 0.715)), s),
                         "pole": lerp(V((1, -0.2, -0.3)), V((1, -0.5, -0.85)), s), "hand_abs": GRIP_OVER, "grip": 1.0,
                         "sh": (0.0, lerp(-0.05, -0.20, s))}}
    clip("bench_press", "Bench press", bench, [(0, 0, None), (1.3, 1, "eccentric"), (1.5, 1, "hold"), (2.5, 0, "concentric"), (2.9, 0, "hold")],
         props=["barbell", "bench"])

    # ---- deadlift (conventional barbell)
    def deadlift(s):
        bar = V((0.215, lerp(-0.04, -0.125, s), lerp(0.225, 0.80, s) + 0.065))
        return {"hips": {"d": (0, lerp(0.34, 0.0, s), lerp(-0.30, -0.004, s)), "rot": (lerp(1.08, 0.0, s), 0, 0)},
                "fk": {"Spine": (lerp(0.03, 0, s), 0, 0), "Spine1": (lerp(0.03, -0.02, s), 0, 0), "Spine2": (lerp(0.02, -0.04, s), 0, 0),
                       "Neck": (lerp(-0.30, 0, s), 0, 0), "Head": (lerp(-0.16, 0, s), 0, 0)},
                "legs": {"ankle": V((0.105, ANK.y, ANK.z)), "pole": V((0.28, -1, 0)), "foot_abs": (0.0, 0.16), "toe_abs": True},
                "arms": {"space": "world", "wrist": bar, "pole": V((0.2, 1, 0.3)), "hand_abs": GRIP_DOWN, "grip": 1.0,
                         "sh": (lerp(-0.04, 0.0, s), lerp(0.05, -0.10, s))}}
    clip("deadlift", "Deadlift", deadlift, [(0, 0, None), (1.3, 1, "concentric"), (1.7, 1, "hold"), (3.0, 0, "eccentric"), (3.4, 0, "hold")],
         props=["barbell"])

    # ---- overhead / shoulder press (barbell, standing)
    def press(s):
        return {"fk": {"Spine2": (-0.05 * (1 - s), 0, 0), "Neck": (-0.08 * (1 - s), 0, 0)},
                "arms": {"space": "world", "wrist": lerp(V((0.25, -0.075, 1.47)), V((0.21, 0.03, 1.945)), s),
                         "pole": lerp(V((0.9, -0.35, -1)), V((1, 0.55, -0.25)), s), "hand_abs": GRIP_OVER, "grip": 1.0,
                         "sh": (lerp(0.04, 0.38, s), 0.0)}}
    clip("shoulder_press", "Shoulder press", press, [(0, 0, None), (1.1, 1, "concentric"), (1.4, 1, "hold"), (2.6, 0, "eccentric"), (3.0, 0, "hold")],
         props=["barbell"])

    # ---- lunge (split stance, left leg forward)
    def lunge(s):
        return {"hips": {"d": (0, 0.045, lerp(-0.10, -0.375, s)), "rot": (lerp(0.05, 0.13, s), 0, 0)},
                "fk": {"Neck": (-0.06 * s, 0, 0)},
                "legLeft": {"ankle": V((0.09, -0.30, ANK.z)), "pole": V((0.08, -1, 0)), "foot_abs": (0.0, 0.05), "toe_abs": True},
                "legRight": {"ankle": V((-0.09, 0.44, 0.135)), "pole": V((-0.03, -1, -0.25)), "foot_abs": (0.80, 0.0), "toe_abs": True},
                "arms": {"wrist": HANG + V((0.01, 0, 0)), "pole": V((0, 1, 0)), "pron": 1.2}}
    clip("lunge", "Lunge", lunge, [(0, 0, None), (1.2, 1, "eccentric"), (1.4, 1, "hold"), (2.4, 0, "concentric"), (2.8, 0, "hold")])
    return clips


def ease(u):
    return u * u * u * (u * (u * 6 - 15) + 10)  # smootherstep: zero velocity + acceleration at both ends


def sample_curve(curve, t):
    for (t0, s0, _), (t1, s1, _) in zip(curve, curve[1:]):
        if t <= t1 + 1e-9:
            return s0 + (s1 - s0) * ease((t - t0) / (t1 - t0)) if t1 > t0 else s1
    return curve[-1][1]


def bake(rig, arm, c):
    dur = c["curve"][-1][0]
    nframes = int(round(dur * FPS))
    act = bpy.data.actions.new(c["id"])
    act.use_fake_user = True
    arm.animation_data_create()
    arm.animation_data.action = act
    prev = {}
    lo, hi = V((1e9, 1e9, 1e9)), V((-1e9, -1e9, -1e9))
    for f in range(nframes + 1):
        s = sample_curve(c["curve"], f / FPS)
        M = rig.solve(c["pose"](s))
        for b in ("Hips", "Head", "LeftHand", "RightHand", "LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase", "LeftForeArm", "RightForeArm"):
            for pt in (M[b].to_translation(), M[b] @ V((0, rig.len[b], 0))):
                lo, hi = V(map(min, lo, pt)), V(map(max, hi, pt))
        B = rig.basis(M)
        for b, (loc, quat) in B.items():
            if b in prev and prev[b].dot(quat) < 0:
                quat.negate()
            prev[b] = quat.copy()
            pb = arm.pose.bones[b]
            pb.rotation_quaternion = quat
            pb.keyframe_insert("rotation_quaternion", frame=f, group=b)
            if b == "Hips":
                pb.location = loc
                pb.keyframe_insert("location", frame=f, group=b)
    track = arm.animation_data.nla_tracks.new()
    track.name = c["id"]
    strip = track.strips.new(c["id"], 0, act)
    strip.name = c["id"]
    track.mute = True
    arm.animation_data.action = None
    phases = [dict(type=lab, start=round(t0 / dur, 4), end=round(t1 / dur, 4))
              for (t0, _, _), (t1, _, lab) in zip(c["curve"], c["curve"][1:]) if lab]
    ctr = (lo + hi) / 2
    # framing for the viewer, glTF axes (Y up): (x, y, z)_blender -> (x, z, -y)
    bounds = dict(center=[round(ctr.x, 4), round(ctr.z, 4), round(-ctr.y, 4)], radius=round((hi - lo).length / 2 * 0.88 + 0.1, 4))
    return dict(id=c["id"], name=c["name"], duration=round(dur, 4), fps=FPS, frames=nframes, loop=True,
                static=bool(c.get("static")), phases=phases, props=c.get("props", []), bounds=bounds)
