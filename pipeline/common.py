"""Shared paths and constants for the body pipeline (pipeline/*.py, run in order by build.sh).

Plain Python: imported by the Blender stages and by the numpy/scipy stages alike.
Axes everywhere: +X = the model's left, -Y = front, +Z = up, metres (the clip definitions in pipeline/clips.py
are written in this frame).
"""
import os

PIPE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE)
SOURCE_GLB = os.path.join(ROOT, "source", "own", "body_v2.glb")   # the generated surface (source/own/README.md)
LABELS_DIR = os.environ.get("BODY_LABELS", os.path.join(ROOT, "source", "own", "labels"))   # output of pipeline/split
OUT = os.environ.get("BODY_BUILD", os.path.join(ROOT, "build", "body"))   # every intermediate file of this pipeline
EXPORT = os.path.join(OUT, "export")
HEIGHT = 1.75          # standing height the body is scaled to (top of head, soles on z = 0)
os.makedirs(OUT, exist_ok=True)


def p(*a):
    return os.path.join(OUT, *a)
