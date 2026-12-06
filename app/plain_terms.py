"""Plain-language help for a step, added when the step is SHOWN. The saved steps and their checks are never changed.

A tutorial's speaker says "click the output" while the video shows a small circle on a node; the extracted step keeps the words, and a beginner has no picture. This adds one line per unfamiliar
term the step uses, and the one thing a step often leaves out: the toolbar it points at only exists while a tool is active. Closed lists only, so a tip is never a guess about the step.
"""
from __future__ import annotations

import re

_TERMS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(?:output (?:dot|node|connector)s?|node output|outputs)\b", re.I),
     "Output dot: the small circle at the bottom of a node. Dragging from it wires the node into the next one."),
    (re.compile(r"\bdisplay flag\b", re.I),
     "Display flag: the blue circle on the right of a node. The node whose flag is on is the one the 3D view shows."),
    (re.compile(r"\bparameter(?:s)? (?:editor|pane|panel)\b", re.I),
     "Parameters panel: the panel with the settings of the selected node. Click the node first, or the panel shows nothing for it."),
    (re.compile(r"\bnetwork (?:view|editor)\b", re.I),
     "Network view: the area with the node boxes and the wires between them."),
    (re.compile(r"\bnull\b", re.I),
     "Null node: an empty node that does nothing. It is only used as a named marker."),
]
_TAB_MENU = re.compile(r"\btab menu\b", re.I)
_TAB_TIP = "Tab menu: put the mouse over the network view, press Tab, type the node's name and press Enter. If a node is selected, the new one connects to it."
# The instructor only points ("this bone", "the same thing with this one"): the picture, not the words, says which one. The step is shown with the video paused on that moment.
_POINTS_AT = re.compile(r"\b(?:this|that|these|those|the other|another)\s+(?:one|ones|bone|joint|node|object|control|controller|curve|layer|point|handle|mesh|part)\b|\b(?:same|similar)\s+(?:thing|way)\b", re.I)
_POINTING_TIP = "The instructor only points at this without naming it. The video is paused on that moment: the highlighted one is the one he means, so check it there before you pick."
_SKELETON_TOOLBAR = re.compile(r"\b(?:joint placement|tweak mode|child compensate|scale inheritance)\b", re.I)
_SKELETON_TIP = ("This control is in the Skeleton toolbar above the 3D view, and that toolbar only shows while the Skeleton node is active: select the Skeleton node, "
                 "turn its display flag on, hover over the 3D view and press Enter. Another node with its flag on (a Merge, for example) hides it.")


def points_at(step) -> bool:
    """True when what the instructor SAID about this step only points at its target. Only quotes of speech count: the model's own description of the picture does not."""
    heard = " ".join([*(getattr(step, "evidence", None) or []), *((h.evidence or "") for h in getattr(step, "how_to", []) if getattr(h, "support", "") == "said")])
    return bool(_POINTS_AT.search(heard))


def tips(step) -> list[str]:
    """Plain lines for the terms this step uses, in a fixed order, each at most once. Empty when it uses none."""
    text = " ".join([getattr(step, "goal", "") or "", *(getattr(a, "ui_element", "") or "" for a in getattr(step, "actions", [])), *(h.text for h in getattr(step, "how_to", []))])
    out = [t for rx, t in _TERMS if rx.search(text)]
    if _TAB_MENU.search(text):
        out.append(_TAB_TIP)
    if _SKELETON_TOOLBAR.search(text):
        out.append(_SKELETON_TIP)
    if points_at(step):
        out.append(_POINTING_TIP)
    return out
