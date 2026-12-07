"""What a Maya step's words mean on screen: a menu item, a shelf tab or shelf button, a tool-box tool, the menu-set selector. The Maya counterpart of ingestion/targets.py (Blender) and
ingestion/targets_houdini.py. Pure: reads knowledge/app_vocab/maya_ui.json (every menu of every menu set and every shelf button, dumped from Maya 2027.2 by scripts/maya_ui_survey.py), never a model.

Resolved kinds (what a grounder can find from Maya's own widgets):
  menu   path = [menu, ..., item]; candidates = the menu sets that show this menu (Skeleton exists only in the Rigging set), so guidance can say "switch the menu set first";
  tool   a shelf button: tab = its shelf tab, path = ["Shelf", tab, button]; a shelf tab itself: label = tab, path = ["Shelf", tab]; a tool-box tool: id = Maya's object name (moveTool);
         the menu-set dropdown: label "Menu Set Selector".
  pane   a part of Maya's window: id = ChannelBox | AttributeEditor | Outliner | TimeSlider | RangeSlider | StatusLine | CommandLine;
  node   an object named in the scene ("joint1", "Viewport > leftKnee"): label = its name; found in the 3D view only when the scene really has exactly one node with that name;
  parm   a row of the Channel Box or Attribute Editor, or a control of an open window ("Mirror Joint Options > Search For"): panel = the window's title or panel name, prop = the control's label.
Anything else (viewport objects, items in the Outliner, a window Maya has no title for) stays unresolved: guidance then says the step's words and points at nothing.
A name that is not in Maya's own list is never guessed: it stays unresolved. The few ALIASES are tutorial names for things Maya calls differently, each checked against the dumped list.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from shared.step_record import Action, Step, TargetRef
from vision.mayaui import TOOL_ALIASES

CATALOG = Path(__file__).resolve().parent.parent / "knowledge" / "app_vocab" / "maya_ui.json"
_SEP = re.compile(r"\s*(?:>|›|→|‣|->)\s*")
# What tutorials call a thing -> the name Maya shows. Every right-hand side must exist in the catalogue (a test checks it).
ALIASES = {"joint tool": "create joints", "ik handle tool": "create ik handle", "ik spline handle tool": "create ik spline handle", "mirror joint": "mirror joints",
           "bind skin": "bind skin", "smooth bind": "bind skin"}
_NOISE_SUFFIX = ("icon", "button", "shelf tab", "tab", "shelf", "menu")
PANES = {"channel box": ("ChannelBox", "Channel Box"), "channelbox": ("ChannelBox", "Channel Box"), "channel box layer editor": ("ChannelBox", "Channel Box"),
         "attribute editor": ("AttributeEditor", "Attribute Editor"), "attributes editor": ("AttributeEditor", "Attribute Editor"), "outliner": ("Outliner", "Outliner"),
         "time slider": ("TimeSlider", "Time Slider"), "timeslider": ("TimeSlider", "Time Slider"), "timeline": ("TimeSlider", "Time Slider"), "range slider": ("RangeSlider", "Range Slider"),
         "status line": ("StatusLine", "Status Line"), "command line": ("CommandLine", "Command Line")}
_WINDOW_TITLE = re.compile(r"(options?|settings|dialog|window)$")          # "Mirror Joint Options", "Tool Settings": an open window with a title
WINDOWS = ("quick rig",)                                                     # windows whose title says nothing about being one
_CONTROL_NOISE = re.compile(r"\s+(?:radio button|button|drop ?down|check ?box)$", re.I)       # what a tutorial adds to a control's name: "Step-by-Step Radio Button"
CONTROL_ALIASES = {"add character": "Create a new character"}               # what the tutorial says -> the name Maya's own widget carries (its tooltip)
_SECTION = re.compile(r"^(\d)\)")                                              # Quick Rig's numbered sections: "2) Guides"
QUICK_RIG_NAMES = {("1", "add selected geometry"): "Add selected meshes", ("5", "settings"): "Binding Method",
                   ("3", "mirror left to right guides"): "Use selected guides as source for mirroring left guides to right guides (when facing the character)."}   # (section, what the tutorial says) -> Maya's name


def _n(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", s.lower())).strip()


def _strip(s: str) -> str:
    """'Rigging Shelf Tab' -> 'rigging', 'Quick Rig Icon' -> 'quick rig'."""
    t = _n(s)
    for w in _NOISE_SUFFIX:
        if t.endswith(" " + w):
            t = t[: -len(w) - 1]
    return t


@lru_cache(maxsize=1)
def catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _menu_items() -> dict[str, dict[str, tuple[list[str], list[str]]]]:
    """menu name (normalised) -> item path (normalised, joined) -> (the path as Maya writes it, the menu sets). The menu itself is the empty path."""
    out: dict[str, dict[str, tuple[list[str], list[str]]]] = {}
    for label, m in catalog()["menus"].items():
        items = {"": ([label], m["sets"])}
        for it in m["items"]:
            items[" > ".join(_n(p) for p in it["path"])] = ([label] + it["path"], m["sets"])
        out[_n(label)] = items
    return out


@lru_cache(maxsize=1)
def _shelf() -> tuple[dict[str, str], dict[str, list[tuple[str, str]]]]:
    """(normalised tab -> tab name, normalised button title -> [(tab, title)])."""
    flat = lambda t: _n(t).replace(" ", "")                                  # "UV Editing" and "UVEditing" are one tab
    tabs = {flat(t): t for t in catalog()["shelf_tabs"]}
    tabs.update({flat(label): name for name, label in catalog().get("shelf_tab_labels", {}).items()})     # a tutorial says what the tab bar shows ("Poly Modeling"), Maya's name is "Polygons"
    buttons: dict[str, list[tuple[str, str]]] = {}
    for tab, items in catalog()["shelf_tabs"].items():
        for b in items:
            buttons.setdefault(_n(b["title"]), []).append((tab, b["title"]))
    return tabs, buttons


def _alias(part: str) -> str:
    return ALIASES.get(_n(part), _n(part))


def menu_target(parts: list[str]) -> TargetRef | None:
    menu = _menu_items().get(_n(parts[0]).removesuffix(" menu"))
    if menu is None:
        return None
    key = " > ".join(_alias(p) for p in parts[1:])
    hit = menu.get(key)
    if hit is None:
        return None
    path, sets = hit
    return TargetRef(kind="menu", label=path[-1], path=list(path), candidates=list(sets) if len(sets) < len(catalog()["menu_sets"]) else [], confidence=1.0)


def shelf_target(parts: list[str]) -> TargetRef | None:
    tabs, buttons = _shelf()
    if len(parts) == 1:
        tab = tabs.get(_strip(parts[0]).replace(" ", ""))
        if tab is not None and not buttons.get(_n(parts[0])):                # "Rigging Shelf Tab", "Animation shelf": the tab itself
            return TargetRef(kind="tool", label=tab, path=["Shelf", tab], tab=tab, confidence=1.0)
        found = buttons.get(_alias(_strip(parts[0]))) or buttons.get(_alias(parts[0]))
        return _button(found, None)
    said = tabs.get(_strip(parts[0]).replace(" ", ""))
    if said is None:                                                   # "Mirror Joint Options > Mirror" is a dialog's button, not the shelf's: only a path that starts at a shelf tab names a shelf button
        return None
    found = buttons.get(_alias(_strip(parts[-1]))) or buttons.get(_alias(parts[-1]))
    return _button(found, said)


def _button(found: list[tuple[str, str]] | None, said_tab: str | None) -> TargetRef | None:
    if not found:
        return None
    in_tab = [f for f in found if f[0] == said_tab] if said_tab else []
    pick = in_tab[0] if len(in_tab) == 1 else (found[0] if len(found) == 1 else None)
    if pick is None:
        return None                                                    # the same name on several tabs and the step names none of them: not a clear target
    tab, title = pick
    exact = said_tab is None or said_tab == tab
    return TargetRef(kind="tool", label=title, path=["Shelf", tab, title], tab=tab, confidence=1.0 if exact else 0.8)   # 0.8: the tutorial named another tab than the one Maya has the button on


def toolbox_target(parts: list[str]) -> TargetRef | None:
    leaf = _n(parts[-1]).removesuffix(" tool").strip()
    name = TOOL_ALIASES.get(leaf) or TOOL_ALIASES.get(leaf + " tool")
    if name is None or (len(parts) > 1 and _n(parts[0]) not in ("toolbox", "tool box", "toolbar", "tools")):
        return None
    return TargetRef(kind="tool", label=parts[-1], id=name, path=["Tool Box", parts[-1]], confidence=1.0)


def panel_target(parts: list[str]) -> TargetRef | None:
    head = _strip(parts[0]).removesuffix(" panel").removesuffix(" window").strip()
    pane = PANES.get(head)
    if pane is not None and len(parts) == 1:
        return TargetRef(kind="pane", label=pane[1], id=pane[0], confidence=1.0)
    if pane is not None and pane[0] in ("ChannelBox", "AttributeEditor"):
        return TargetRef(kind="parm", label=parts[-1], prop=parts[-1], panel=pane[1], id=pane[0], path=[pane[1], *parts[1:]], confidence=1.0)
    if pane is None and len(parts) >= 2 and (_WINDOW_TITLE.search(_n(parts[0])) or _n(parts[0]) in WINDOWS):
        label = _CONTROL_NOISE.sub("", parts[-1]).strip() or parts[-1]
        sec = _SECTION.match(parts[-2]) if len(parts) >= 3 else None
        section = sec.group(1) if sec else None                      # the section tells apart the three "Create / Update" buttons
        label = QUICK_RIG_NAMES.get((section, _n(label))) or CONTROL_ALIASES.get(_n(label), label)
        return TargetRef(kind="parm", label=label, prop=label, panel=parts[0], path=[*parts[:-1], label], id=section, confidence=0.9)    # found only if a window with this title is open and has a control with this label
    return None


_NODE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_:|]*$")
_VIEW_WORDS = ("viewport", "scene view", "perspective view", "persp", "3d view", "view panel")


def node_target(parts: list[str]) -> TargetRef | None:
    """An object by its name: a bare identifier that reads as a name, not a word ("joint1", "leftThigh", "L_arm"; "Mesh" and "hip" are left to the words) or one under a viewport word. Whether the scene has it is the grounder's question, answered from Maya itself."""
    leaf = parts[-1].strip()
    if not _NODE_NAME.match(leaf) or not re.search(r"\d|_|[a-z][A-Z]", leaf) or (len(parts) > 1 and (len(parts) != 2 or _n(parts[0]) not in _VIEW_WORDS)):
        return None
    return TargetRef(kind="node", label=leaf, id=leaf, path=[leaf], confidence=0.9)


def viewport_target(parts: list[str]) -> TargetRef | None:
    """"Viewport > Mesh", "Viewport > Right Wrist Control Effector": something in the 3D view that is not an object Maya can name (node_target took those): the 3D view itself is what to point at."""
    if len(parts) >= 2 and _n(parts[0]) in _VIEW_WORDS:
        return TargetRef(kind="pane", label="3D view", id="Viewport", path=list(parts), confidence=0.9)
    return None


def resolve_action(a: Action) -> TargetRef | None:
    text = (a.ui_element or "").strip()
    if not text or a.verb in ("press_keys", "drag"):
        return None
    if "menu set" in _n(text):
        return TargetRef(kind="menu", label="Menu Set Selector", path=["Menu Set Selector"], confidence=1.0)
    parts = [p.strip() for p in _SEP.split(text) if p.strip()]
    if not parts:
        return None
    return menu_target(parts) or shelf_target(parts) or toolbox_target(parts) or panel_target(parts) or node_target(parts) or viewport_target(parts)


def resolve_step(step: Step) -> Step:
    actions = []
    for a in step.actions:
        t = resolve_action(a)
        actions.append(a.model_copy(update={"target": t}) if t is not None else a)
    return step.model_copy(update={"actions": actions})


def resolve_steps(steps: list[Step]) -> list[Step]:
    return [resolve_step(s) for s in steps]
