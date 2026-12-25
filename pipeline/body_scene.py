"""The skinned body inside Blender, posed with the same arithmetic as the viewer (used by rom.py and render.py).

    body = Body("high"); body.pose(arm); body.paint({"gluteus_maximus": "primary"})

One mesh object holds every piece. pose() skins it with numpy (linear blend, four bones) and adds the muscle bulge:
each muscle's centre line (lines.json) is measured in the pose, and where it is shorter than in the neutral stance the
belly swells so that its volume is kept.
"""
import json
import os

import bpy
import numpy as np

import common as C

BULGE = 1.0          # 1 = volume preserving
ROLE = {"primary": (0.030, 0.62, 0.135), "secondary": (0.88, 0.36, 0.035), "stabilizer": (0.07, 0.33, 0.85)}


def mat4(m):
    return np.array(m, dtype=np.float64)


class Body:
    def __init__(self, lod="high", layers=("superficial", "deep", "skeleton")):
        d = np.load(C.p(f"body_{lod}.npz")); self.names = [str(x) for x in d["names"]]
        lay = d["layers"]; keep = np.isin(lay, layers); vm = keep[d["piece"]]; new = np.cumsum(vm) - 1
        F = d["F"]; F = new[F[vm[F[:, 0]]]]
        self.F, self.V, self.piece = F, d["V"][vm].astype(np.float64), d["piece"][vm]
        self.rgb, self.belly, self.tendon, self.uv = d["rgb"][vm], d["belly"][vm], d["tendon"][vm], d["uv"][vm]
        self.idx, self.w, self.bones = d["idx"][vm].astype(int), d["w"][vm].astype(np.float64), [str(b) for b in d["bones"]]
        self.kind = d["kinds"]; self.layer = lay
        J = json.load(open(C.p("lines.json")))["muscles"]; self.lines = [J.get(n) for n in self.names]
        ok = [i for i, l in enumerate(self.lines) if l]; self.li = np.array(ok)
        self.lp = np.array([[q["p"] for q in self.lines[i]["line"]] for i in ok]); self.lb = np.array([[q["b"] for q in self.lines[i]["line"]] for i in ok])
        self.lw = np.array([[q["w"] for q in self.lines[i]["line"]] for i in ok]); self.thick = np.array([self.lines[i]["thickness"] for i in ok])
        self.rest = None
        me = self.me = bpy.data.meshes.new("body"); n = len(self.V)
        me.vertices.add(n); me.vertices.foreach_set("co", self.V.astype(np.float32).ravel())
        me.loops.add(F.size); me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
        me.polygons.add(len(F)); me.polygons.foreach_set("loop_start", np.arange(0, F.size, 3, dtype=np.int32))
        me.update(calc_edges=True); me.shade_smooth()
        self.col = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT"); self.role = me.color_attributes.new("Role", "FLOAT_COLOR", "POINT")
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", self.uv[F.ravel()].astype(np.float32).ravel())
        t = me.attributes.new("tendon", "FLOAT", "POINT"); t.data.foreach_set("value", self.tendon.astype(np.float32))
        s = me.attributes.new("bone", "FLOAT", "POINT"); s.data.foreach_set("value", (self.kind[self.piece] == "skeleton").astype(np.float32))
        self.ob = bpy.data.objects.new("body", me); bpy.context.scene.collection.objects.link(self.ob)
        self.paint({})

    def paint(self, roles, dim=0.0):
        """roles: muscle id or node id -> primary | secondary | stabilizer; dim greys out everything else."""
        c = np.zeros((len(self.names), 4), np.float32)
        for i, n in enumerate(self.names):
            r = roles.get(n) or roles.get(n.rsplit("_", 1)[0])
            if r:
                c[i] = (*ROLE[r], 1.0)
        col = self.rgb.copy(); off = (c[self.piece, 3] == 0) & (self.kind[self.piece] != "skeleton")
        if dim:
            lum = col[off] @ np.array([.2126, .7152, .0722]); g = (lum[:, None] * 1.7 + .012) * np.array([1., .93, .94]); col[off] = col[off] * (1 - dim) + g * dim
        self.col.data.foreach_set("color", np.c_[col, np.ones(len(col))].astype(np.float32).ravel())
        self.role.data.foreach_set("color", c[self.piece].ravel()); self.me.update()

    def matrices(self, arm):
        out = np.empty((len(self.bones), 3, 4))
        for i, b in enumerate(self.bones):
            pb = arm.pose.bones[b]; out[i] = mat4(pb.matrix @ pb.bone.matrix_local.inverted())[:3]
        return out

    def lengths(self, M):
        p = np.einsum("mkjab,mkb->mkja", M[self.lb], np.concatenate([self.lp, np.ones(self.lp.shape[:2] + (1,))], 2))
        p = (p * self.lw[..., None]).sum(2); return np.linalg.norm(np.diff(p, axis=1), axis=2).sum(1)

    def neutral(self, arm):
        """Call with the armature in the neutral stance: shortening is measured from here."""
        self.rest = self.lengths(self.matrices(arm))

    def skin(self, arm, bulge=BULGE):
        M = self.matrices(arm); v = self.V
        if bulge and self.rest is not None:
            k = np.clip(np.sqrt(self.rest / self.lengths(M)) - 1, -.12, .28) * bulge
            amt = np.zeros(len(self.names)); amt[self.li] = k * np.minimum(self.thick, .04) * .5; v = v + self.normals(self.V) * (self.belly * amt[self.piece])[:, None]
        out = np.zeros_like(v)
        for j in range(4):
            m = M[self.idx[:, j]]; out += self.w[:, j, None] * (np.einsum("nab,nb->na", m[:, :, :3], v) + m[:, :, 3])
        return out

    def normals(self, v):
        if not hasattr(self, "N0"):
            F = self.F; fn = np.cross(v[F[:, 1]] - v[F[:, 0]], v[F[:, 2]] - v[F[:, 0]]); n = np.zeros_like(v)
            for k in range(3):
                for c in range(3):
                    n[:, c] += np.bincount(F[:, k], fn[:, c], len(v))
            self.N0 = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-14)
        return self.N0

    def pose(self, arm, bulge=BULGE):
        v = self.skin(arm, bulge); self.me.vertices.foreach_set("co", v.astype(np.float32).ravel()); self.me.update(); return v
