"""Stage 2: decimate the surface into the runtime LODs and bake ambient occlusion per vertex.

    blender -b -P pipeline/lods.py

Reads build/body/body.npz, writes build/body/lod_<name>.npz with V, F and ao (0..1 per vertex).
The whole surface is decimated as one mesh, before it is cut into muscles, so neighbouring muscles keep
identical seam vertices (no cracks) and the label boundaries follow the LOD's own triangles.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import numpy as np

import common as C

LODS = {"high": 480_000, "mobile": 185_000}     # triangle budgets (the source has ~790k)
AO_SAMPLES = 48


def build(V, F, name):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(F.size)
    me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", np.arange(0, F.size, 3, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(F), 3, dtype=np.int32))
    me.update(calc_edges=True)
    me.validate()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def arrays(ob):
    me = ob.data
    V = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", V)
    me.calc_loop_triangles()
    F = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", F)
    return V.reshape(-1, 3).astype(np.float64), F.reshape(-1, 3)


def bake_ao(ob):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = AO_SAMPLES
    scene.render.bake.target = "VERTEX_COLORS"
    me = ob.data
    attr = me.color_attributes.new("ao", "FLOAT_COLOR", "POINT")
    me.color_attributes.active_color = attr
    mat = bpy.data.materials.new("ao")
    mat.use_nodes = True
    me.materials.append(mat)
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.bake(type="AO", target="VERTEX_COLORS")
    c = np.empty(len(me.vertices) * 4, np.float32)
    attr.data.foreach_get("color", c)
    return c.reshape(-1, 4)[:, 0].copy()


def main():
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    d = np.load(C.p("body.npz"))
    V, F = d["V"], d["F"]
    for name, budget in LODS.items():
        ob = build(V, F, "lod_" + name)
        mod = ob.modifiers.new("dec", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = budget / len(F)
        mod.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.modifier_apply(modifier=mod.name)
        ob.data.shade_smooth()
        ao = bake_ao(ob)
        v, f = arrays(ob)
        np.savez(C.p(f"lod_{name}.npz"), V=v, F=f, ao=ao)
        print(f"[lods] {name}: {len(v)} verts {len(f)} tris, ao mean {ao.mean():.2f} ({time.time() - t0:.0f}s)")
        bpy.data.objects.remove(ob)


main()
