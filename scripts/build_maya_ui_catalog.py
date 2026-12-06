"""Build knowledge/app_vocab/maya_ui.json from two reports of scripts/maya_ui_survey.py run in a real Maya.

    python scripts/build_maya_ui_catalog.py <survey.json> <survey_menus.json>

survey.json gives the shelf tabs and their buttons; survey_menus.json gives every menu of every menu set (read with each set active, so "Skeleton" exists only in Rigging and Common).
The catalogue is what `ingestion/targets_maya.py` resolves a tutorial's words against; it is data from Maya itself, never written by hand or by a model.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "knowledge" / "app_vocab" / "maya_ui.json"


def clean(text: str) -> str:
    text = text.split("\t")[0]                                       # "Move\tW" -> the label only
    return re.sub(r"\s*(\.\.\.|…)\s*$", "", text).strip()


def paths(items: list[dict], prefix: tuple[str, ...] = ()) -> list[dict]:
    """Every leaf and submenu of a menu as a path ("Polygon Primitives > Cube"). An empty label next to a labelled item is Maya's option box for it."""
    out: list[dict] = []
    for i, it in enumerate(items):
        if it.get("separator"):
            continue
        label = clean(it.get("text", ""))
        if re.search(r"(Option|Dialog)Item$", label):                # an option box has no text: Maya shows its object name (mirrorJointOptionItem)
            label = ""
        if not label:
            if out and not out[-1].get("options") and len(out[-1]["path"]) == len(prefix) + 1:
                out[-1]["options"] = True                            # the option box icon (a box beside the item) opens "<item> Options"
            continue
        p = prefix + (label,)
        if it.get("items"):
            out.append({"path": list(p), "submenu": True})
            out.extend(paths(it["items"], p))
        else:
            out.append({"path": list(p)})
    return out


def build(survey: dict, menus: dict) -> dict:
    # "commonMenuSet" is not one a learner can pick (setMenuMode leaves the bar as it was), so it is left out
    sets = {k: v["label"] for k, v in menus["menus"].items() if k != "commonMenuSet"}
    by_menu: dict[str, dict] = {}
    for set_id, v in menus["menus"].items():
        if set_id not in sets:
            continue
        for position, m in enumerate(v["menus"]):
            entry = by_menu.setdefault(m["label"], {"sets": [], "items": {}})
            entry["sets"].append(set_id)
            for p in paths(m["items"]):
                entry["items"].setdefault(" > ".join(p["path"]), p)
    menus_out = {label: {"sets": e["sets"], "items": [dict(path=v["path"], **{k: x for k, x in v.items() if k != "path"}) for v in e["items"].values()]}
                 for label, e in by_menu.items()}
    shelves = {tab: [{"title": b["annotation"].split(":")[0].strip() if b.get("annotation") else b.get("label", ""), "annotation": b.get("annotation", "")}
                     for b in buttons if b.get("annotation") or b.get("label")]
               for tab, buttons in survey["shelves"]["tabs"].items()}
    labels = dict(zip(survey["shelves"]["tabs"], survey["shelves"]["tab_labels"], strict=True))        # Maya's name for a tab (Polygons) -> what the tab bar shows (Poly Modeling)
    return {"app": "maya", "shelf_tab_labels": labels, "version": survey["maya"] + " (2027.2 UI)", "source": "scripts/maya_ui_survey.py on Maya 2027.2 education",
            "menu_sets": sets, "menus": menus_out, "shelf_tabs": shelves}


if __name__ == "__main__":
    survey = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    menus = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    OUT.write_text(json.dumps(build(survey, menus), indent=0, ensure_ascii=False), encoding="utf-8")
    print("wrote", OUT, OUT.stat().st_size, "bytes")
