"""The muscle table: every muscle id the data and the viewer know, read from data/src/muscle-ids.tsv.

Plain Python, imported by labels.py and metadata.py (and by the split's report).

Columns of muscle-ids.tsv (tab separated, hand-edited):
  id            stable base id; the mesh/node id is f"{id}_{side}" (side left/right) or the bare id on the midline
  display_name  anatomical name shown in the UI
  common_name   plain-language name
  group         one of GROUPS below
  layer         superficial | deep (a judgement call: what a viewer sees on an écorché without dissection)
  kind          muscle | connective
  paired        True (left and right) | False (one midline structure)
  region        one of Fitnit's 17 region slugs (abs, chest, deltoids, ...) or empty
  bones         rig bones the muscle may follow, i.e. what it attaches to or lies on (codes: skin.py CODES)
A muscle can be in the table without a mesh on the body; metadata.py records which have one.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TSV = os.path.join(ROOT, "data", "src", "muscle-ids.tsv")

GROUPS = [
    ("head", "Head"),
    ("neck", "Neck"),
    ("chest", "Chest"),
    ("back", "Back"),
    ("shoulders", "Shoulders"),
    ("arms", "Upper arms"),
    ("forearms", "Forearms"),
    ("hands", "Hands"),
    ("core", "Core"),
    ("hips", "Hips"),
    ("glutes", "Glutes"),
    ("thighs", "Thighs"),
    ("lower_legs", "Calves & lower legs"),
    ("feet", "Feet"),
]


def rows():
    """One dict per muscle, in table order: id, name, common, group, layer, kind, paired (bool), region (str|None)."""
    out = []
    with open(TSV) as f:
        head = f.readline().rstrip("\n").split("\t")
        for line in f:
            if not line.strip():
                continue
            r = dict(zip(head, line.rstrip("\n").split("\t")))
            out.append(dict(id=r["id"], name=r["display_name"], common=r["common_name"], group=r["group"],
                            layer=r["layer"], kind=r["kind"], paired=r["paired"] == "True", region=r.get("region") or None, bones=r["bones"]))
    return out


def table():
    return {r["id"]: r for r in rows()}


if __name__ == "__main__":
    rs = rows()
    ids = [r["id"] for r in rs]
    assert len(ids) == len(set(ids)), "duplicate ids"
    groups = {g for g, _ in GROUPS}
    for r in rs:
        assert r["group"] in groups, r
        assert r["layer"] in ("superficial", "deep") and r["kind"] in ("muscle", "connective"), r
    print(len(rs), "muscles,", sum(2 if r["paired"] else 1 for r in rs), "node ids")
