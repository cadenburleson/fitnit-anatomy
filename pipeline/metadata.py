"""Stage 8 (last step): data/muscles.json and data/clips.json for the built body.

    python3 pipeline/metadata.py [--out data]

muscles.json joins the hand-edited sources (data/src/muscle-ids.tsv via muscles.py, data/src/muscle-info.json,
back-links from data/exercises.json) with what the build measured (per-node geometry from export.py, which
muscles have a mesh). Fields the viewer reads beyond names and text:
  asset            {"layers": ["superficial"], "skeleton": false, "surface": true}: one surface layer and no
                   skeleton mesh, so the viewer hides the layer switch
  muscle.mesh      false when this body has no mesh for that muscle (deep muscles, parts the split could not
                   separate)
  muscle.standIn   for such a muscle, the visible muscle it is drawn on (null = no surface highlight; the muscle
                   is named in lists and labels only), and muscle.standInRelation, "under" (the visible muscle
                   covers it) or "beside" (the nearest visible surface; the muscle itself is not shown)
Geometry is measured on the exported meshes in the neutral stance (export.py geometry.json). A muscle without a
mesh gets its stand-in's geometry so the camera can frame it.
Writes build/body/missing.json: every exercise muscle with no mesh, and what it is drawn on.

Without a build in build/body (a fresh clone), the measured part (per-node geometry, clip timing) is read back
from the committed data/muscles.json and data/clips.json, so `npm run build:data` works after editing the
exercise mapping, the muscle texts or the stand-in table without rebuilding the body.
"""
import os
import sys
import json

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C
import muscles as T

# Muscles this surface cannot show -> (visible muscle to draw them on, relation). General anatomy, not measured.
# "under": the stand-in covers the muscle, so lighting the stand-in in the viewer's deep style points at the
# right place. "beside": the muscle lies next to the stand-in in the same layer and simply is not separate on
# this mesh. None: no visible surface is a fair proxy; the muscle is named in lists and labels only.
COVER = {
    # thigh and hip
    "vastus_intermedius": ("rectus_femoris", "under"),
    "adductor_brevis": ("adductor_longus", "under"),
    "pectineus": ("adductor_longus", "beside"),
    "biceps_femoris_short_head": ("biceps_femoris_long_head", "under"),
    "gluteus_minimus": ("gluteus_medius", "under"),
    # Psoas major and iliacus lie inside the abdomen and pelvis, behind the viscera, and reach the surface only
    # for a few centimetres in the femoral triangle, which this mesh does not label. Sartorius (the old stand-in)
    # crosses over that spot but is a different muscle with a different action, so no surface is lit.
    "psoas_major": (None, None),
    "iliacus": (None, None),
    # lower leg
    "plantaris": ("gastrocnemius_lateral_head", "under"),
    "popliteus": ("gastrocnemius_medial_head", "under"),
    "tibialis_posterior": ("soleus", "under"),
    "flexor_digitorum_longus": ("soleus", "under"),
    "flexor_hallucis_longus": ("soleus", "under"),
    # sole of the foot: not visible from any normal camera angle and not split on this mesh
    "abductor_hallucis": (None, None),
    "flexor_digitorum_brevis": (None, None),
    # trunk
    "internal_oblique": ("external_oblique", "under"),
    "transversus_abdominis": ("external_oblique", "under"),
    # the erector spinae shows on this mesh as one column, labelled longissimus thoracis
    "iliocostalis_lumborum": ("longissimus_thoracis", "beside"),
    "iliocostalis_thoracis": ("longissimus_thoracis", "beside"),
    "spinalis_thoracis": ("longissimus_thoracis", "beside"),
    "multifidus": ("longissimus_thoracis", "under"),
    "quadratus_lumborum": ("longissimus_thoracis", "under"),
    # shoulder girdle and back
    "rhomboid_major": ("trapezius_middle", "under"),
    "rhomboid_minor": ("trapezius_middle", "under"),
    "supraspinatus": ("trapezius_upper", "under"),
    "levator_scapulae": ("trapezius_upper", "under"),
    "subscapularis": ("teres_major", "under"),
    "teres_minor": ("infraspinatus", "beside"),
    "pectoralis_minor": ("pectoralis_major_sternocostal", "under"),
    "subclavius": ("pectoralis_major_clavicular", "under"),
    "longissimus_thoracis": ("latissimus_dorsi", "under"),
    # neck: the prevertebral muscles lie behind the larynx and trachea, under the front strap muscles
    "longus_colli": ("sternohyoid", "under"),
    "longus_capitis": ("sternohyoid", "under"),
    "scalenus_anterior": ("scalenus_medius", "beside"),
    "scalenus_posterior": ("scalenus_medius", "beside"),
    # arm and forearm
    "triceps_brachii_medial_head": ("triceps_brachii_long_head", "under"),
    "anconeus": ("triceps_brachii_lateral_head", "beside"),
    "coracobrachialis": ("biceps_brachii_short_head", "under"),
    "brachialis": ("biceps_brachii_short_head", "under"),
    "flexor_digitorum_superficialis": ("flexor_carpi_radialis", "under"),
    "flexor_pollicis_longus": ("flexor_carpi_radialis", "under"),
    "flexor_digitorum_profundus": ("flexor_carpi_ulnaris", "under"),
    "extensor_carpi_radialis_longus": ("extensor_carpi_radialis_brevis", "beside"),
}

ATTRIBUTION = [
    {"work": "Fitnit Anatomy (3D model, muscle labels, animation clips and data)", "author": "Caden Burleson",
     "license": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/",
     "source": "https://github.com/cadenburleson/fitnit-anatomy",
     "text": "Fitnit Anatomy by Caden Burleson (https://github.com/cadenburleson/fitnit-anatomy), licensed under CC BY 4.0"},
]


def from_committed(out):
    """Per-node geometry and clip timing as the last build wrote them into data/."""
    prev = json.load(open(os.path.join(out, "muscles.json")))
    geo = {}
    for m in prev["muscles"]:
        for side in m.get("meshSides", []):
            geo[m["id"] if side == "center" else f"{m['id']}_{side}"] = dict(m["geometry"][side], bones=m["bones"])
    print(f"[metadata] no build in {os.path.relpath(C.OUT, C.ROOT)}: geometry and clips read from the committed data")
    return geo, json.load(open(os.path.join(out, "clips.json")))


def main():
    argv = sys.argv[1:]
    out = os.path.join(C.ROOT, argv[argv.index("--out") + 1] if "--out" in argv else "data")
    os.makedirs(out, exist_ok=True)
    info = json.load(open(os.path.join(C.ROOT, "data/src/muscle-info.json")))
    exercises = json.load(open(os.path.join(C.ROOT, "data/exercises.json")))
    if os.path.exists(os.path.join(C.EXPORT, "geometry.json")):
        geo = json.load(open(os.path.join(C.EXPORT, "geometry.json")))
        clips = json.load(open(C.p("clips.json")))
    else:
        geo, clips = from_committed(out)
    rows = T.rows()
    byid = {r["id"]: r for r in rows}
    for k, (cover, rel) in COVER.items():
        assert k in byid, f"COVER: unknown id {k}"
        assert cover is None or cover in byid, f"COVER: unknown stand-in {cover}"
        assert rel in (None, "under", "beside"), rel

    def nodes(r):
        return [f"{r['id']}_{s}" for s in ("left", "right")] if r["paired"] else [r["id"]]

    has = {r["id"]: any(n in geo for n in nodes(r)) for r in rows}

    def stand_in(mid, seen=()):
        """First muscle with a mesh along the COVER chain, and the relation of the first step."""
        cover, rel = COVER.get(mid, (None, None))
        if not cover or cover in seen:
            return None, None
        if has[cover]:
            return cover, rel
        nxt, _ = stand_in(cover, seen + (mid,))
        return nxt, rel

    back = {}
    for e in exercises["exercises"]:
        for role in ("primary", "secondary", "stabilizer"):
            for m in e.get("muscles", {}).get(role, []):
                base = m[:-5] if m.endswith("_left") else (m[:-6] if m.endswith("_right") else m)
                back.setdefault(base, {"primary": [], "secondary": [], "stabilizer": []})[role].append(e["id"])

    muscles, missing = [], {}
    for r in rows:
        i = info.get(r["id"], {"description": "", "origin": "", "insertion": "", "actions": [], "review": True})
        sides = ["left", "right"] if r["paired"] else ["center"]
        geometry, bones = {}, set()
        for side, node in zip(sides, nodes(r)):
            g = geo.get(node)
            if g is None and r["paired"]:          # one side missing: mirror the other for framing
                other = geo.get(nodes(r)[1 - sides.index(side)])
                if other:
                    g = dict(other, centroid=[-other["centroid"][0]] + other["centroid"][1:],
                             min=[-other["max"][0]] + other["min"][1:], max=[-other["min"][0]] + other["max"][1:],
                             axis=[-other["axis"][0]] + other["axis"][1:])
            if g:
                geometry[side] = {k: g[k] for k in ("centroid", "min", "max", "axis", "length")}
                bones |= {b.replace("Left", "").replace("Right", "") for b in g.get("bones", [])}
        entry = {
            "id": r["id"], "name": r["name"], "commonName": r["common"], "group": r["group"], "layer": r["layer"],
            "kind": r["kind"], "region": r["region"], "paired": r["paired"], "sides": sides,
            "description": i["description"], "origin": i["origin"], "insertion": i["insertion"], "actions": i["actions"],
            "review": bool(i.get("review")), "bones": sorted(bones),
            "mesh": has[r["id"]],
            "meshSides": [s for s, n in zip(sides, nodes(r)) if n in geo],
            "exercises": back.get(r["id"], {"primary": [], "secondary": [], "stabilizer": []}),
        }
        if i.get("review_note"):
            entry["reviewNote"] = i["review_note"]
        if not has[r["id"]]:
            s, rel = stand_in(r["id"])
            entry["standIn"] = s
            entry["standInRelation"] = rel if s else None
            if s:
                sg = byid[s]
                for side in sides:
                    sn = f"{s}_{side}" if sg["paired"] and side != "center" else (f"{s}_left" if sg["paired"] else s)
                    if sn in geo:
                        geometry[side] = {k: geo[sn][k] for k in ("centroid", "min", "max", "axis", "length")}
            if r["id"] in back:
                missing[r["id"]] = {"standIn": s, "relation": rel if s else None}
        entry["geometry"] = geometry or None
        muscles.append(entry)

    out_json = {
        "version": 1, "units": "metres", "axes": "glTF: +Y up, +Z front, +X = the model's left",
        "asset": {"body": "fitnit-v2", "layers": ["superficial"], "skeleton": False, "surface": True},
        "groups": [{"id": g, "name": n} for g, n in T.GROUPS],
        "layers": ["superficial", "deep"],
        "regions": sorted({r["region"] for r in rows if r["region"]}),
        "attribution": ATTRIBUTION,
        "muscles": muscles,
    }
    with open(os.path.join(out, "muscles.json"), "w") as f:
        json.dump(out_json, f, separators=(",", ":"), ensure_ascii=False)
    with open(os.path.join(out, "clips.json"), "w") as f:
        json.dump(clips, f, separators=(",", ":"))
    with open(C.p("missing.json"), "w") as f:
        json.dump({"exercise_muscles_without_mesh": missing}, f, indent=1)
    shown = sum(1 for m in muscles if m["mesh"])
    drawn = sum(1 for v in missing.values() if v["standIn"])
    print(f"[metadata] {len(muscles)} muscles, {shown} with a mesh; {len(missing)} exercise muscles have none "
          f"({drawn} drawn on a stand-in, {len(missing) - drawn} label only) -> {os.path.relpath(out, C.ROOT)}")
    for k, v in sorted(missing.items()):
        print(f"   {k:32s} -> {v['standIn'] or '(label only)'}{' (' + v['relation'] + ')' if v['relation'] else ''}")


main()
