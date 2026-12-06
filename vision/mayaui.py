"""Maya's interface as Maya itself reports it (the `interface` block of the Maya probe's state), and how to find a tool, shelf button or menu in it.

Maya draws its tool box and shelf as icons with no text, so the screen alone cannot say which icon is "Move". Maya's own widgets can: the probe lists every tool-box
button (with its name, tooltip, on-screen rectangle and whether it is the active tool), the buttons of the current shelf tab (with their tooltips) and the menu-bar items,
all in SCREEN pixels. They match the real screen to within a pixel (checked on Maya 2027.3 against OCR of the same menu words), so a highlight needs no pixel guessing.

Pure: no Windows calls, no capture, no Maya. `MayaUi.valid_for(client)` refuses a snapshot that describes a different window size than the one on screen (the learner moved or
resized Maya since the probe looked), so a rectangle that no longer means anything is never used to point at something.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from shared.grounding import Rect

POINT_SIZE = 28            # px: the square drawn at a node's pivot when it has no size of its own (a joint, a locator)
SIZE_TOLERANCE = 3          # px: Maya's window client area may differ from the snapshot's by a border rounding

# What a request calls each tool-box tool -> the button's object name in Maya.
TOOL_ALIASES = {
    "select": "selectTool", "selection": "selectTool", "select tool": "selectTool",
    "lasso": "lassoTool", "lasso select": "lassoTool", "lasso selection": "lassoTool",
    "paint selection": "paintSelectTool", "paint select": "paintSelectTool", "paint": "paintSelectTool",
    "move": "moveTool", "translate": "moveTool",
    "rotate": "rotateTool", "rotation": "rotateTool",
    "scale": "scaleTool", "scaling": "scaleTool",
}
_TOOLBOX_WORDS = {"toolbox", "tool box", "toolbar", "tools", "tool"}
_SHELF_WORDS = {"shelf", "shelves"}
_SPLIT = re.compile(r"\s*(?:>|›|→)\s*")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", text.lower())).strip()


QUICK_RIG_REPEATED = {"create update": (2, 4, 5)}          # a Quick Rig button name used once in each of these numbered sections


def _rect(d: dict[str, Any] | None) -> Rect | None:
    if not d:
        return None
    try:
        return Rect(int(d["x"]), int(d["y"]), int(d["w"]), int(d["h"]))
    except (KeyError, TypeError, ValueError):
        return None


@dataclass(frozen=True)
class MayaTool:
    name: str                 # selectTool, moveTool, ...
    tip: str                  # "Move Tool"
    context: str              # the Maya tool context it selects: moveSuperContext, ...
    rect: Rect
    active: bool


@dataclass(frozen=True)
class MayaShelfButton:
    name: str
    title: str                # the part of the tooltip before the colon: "Polygon Cube"
    annotation: str           # the whole tooltip
    rect: Rect


@dataclass(frozen=True)
class MayaShelfTab:
    label: str                # what the tab bar shows: "Poly Modeling"
    rect: Rect
    selected: bool
    name: str = ""            # Maya's own name for it: "Polygons"


@dataclass(frozen=True)
class MayaHit:
    kind: str                 # tool | shelf | menu | menu_set | region
    name: str                 # what was matched: "Move Tool", "Polygon Cube", "Create"
    rect: Rect                # screen pixels
    complete: bool            # True when this is the thing to click now; False for the first part of a longer menu path
    active: bool | None = None
    label_rect: Rect | None = None   # rows: where the label is (rect is the field or value)


@dataclass(frozen=True)
class MayaUi:
    window: Rect
    tools: tuple[MayaTool, ...] = ()
    shelf_tab: str = ""
    shelf: tuple[MayaShelfButton, ...] = ()
    menubar: tuple[tuple[str, Rect], ...] = ()
    shelf_tabs: tuple[MayaShelfTab, ...] = ()
    menu_set: tuple[str, str, Rect] | None = None             # (label, id, dropdown rect)
    regions: dict[str, Rect] = field(default_factory=dict)
    scene: dict[str, Any] = field(default_factory=dict)       # the probe's `scene` block: where requested nodes are in the 3D view
    panels: dict[str, Any] = field(default_factory=dict)      # Channel Box rows, Attribute Editor frames, open dialogs, open menus (the probe's `panels` block, screen pixels)

    # ---- reading
    @classmethod
    def parse(cls, state: dict[str, Any] | None) -> MayaUi | None:
        """From a Maya probe state, or None when it has no usable interface block."""
        ui = (state or {}).get("interface")
        window = _rect(ui.get("window")) if isinstance(ui, dict) else None
        if window is None or ui is None:
            return None
        tools = tuple(MayaTool(t["name"], t.get("tip", ""), t.get("context", ""), r, bool(t.get("checked")))
                      for t in ui.get("toolbox", []) if (r := _rect(t.get("rect"))) is not None and t.get("name"))
        shelf = []
        for b in (ui.get("shelf") or {}).get("buttons", []):
            r, note = _rect(b.get("rect")), (b.get("annotation") or "").strip()
            if r is None or not (note or b.get("label")):
                continue                                          # a separator
            shelf.append(MayaShelfButton(b.get("name", ""), (note.split(":")[0] if note else b.get("label", "")).strip(), note, r))
        menubar = tuple((m["label"], r) for m in ui.get("menubar", []) if m.get("label") and (r := _rect(m.get("rect"))) is not None)
        ms = ui.get("menu_set")
        menu_set = (ms.get("label", ""), ms.get("id", ""), r) if ms and (r := _rect(ms.get("rect"))) is not None else None
        regions = {k: r for k, v in (ui.get("regions") or {}).items() if (r := _rect(v)) is not None}
        tabs = tuple(MayaShelfTab(t["label"], r, bool(t.get("selected")), t.get("name", "")) for t in (ui.get("shelf") or {}).get("tabs", []) if t.get("label") and (r := _rect(t.get("rect"))) is not None)
        return cls(window, tools, (ui.get("shelf") or {}).get("tab", ""), tuple(shelf), menubar, tabs, menu_set, regions, (state or {}).get("scene") or {}, ui.get("panels") or {})

    def valid_for(self, client: Rect | None) -> bool:
        """True when the snapshot describes the window as it is now (same place and size, within a border's rounding)."""
        if client is None:
            return False
        w = self.window
        return (abs(w.x - client.x) <= SIZE_TOLERANCE and abs(w.y - client.y) <= SIZE_TOLERANCE
                and abs(w.w - client.w) <= SIZE_TOLERANCE and abs(w.h - client.h) <= SIZE_TOLERANCE)

    @property
    def active_tool(self) -> MayaTool | None:
        return next((t for t in self.tools if t.active), None)

    @property
    def current_menu_set(self) -> str | None:
        return self.menu_set[1] if self.menu_set else None

    # ---- finding
    def find(self, ui_element: str) -> MayaHit | None:
        """The tool, shelf button or menu-bar item a UI path names, or None. Deeper menu items are not here (they exist only while the menu is open: the
        screen text finds those); for a path like "Create > Polygon Primitives > Cube" this returns the "Create" menu with `complete` False."""
        parts = [p.strip() for p in _SPLIT.split(ui_element.strip()) if p.strip()]
        if not parts:
            return None
        if "menu set" in _norm(ui_element):
            return self.menu_set_dropdown()                           # "Rigging menu set": the dropdown that switches it
        head = _norm(parts[0])
        if head in _TOOLBOX_WORDS and len(parts) > 1:
            return self._tool(parts[-1])
        if head in _SHELF_WORDS and len(parts) > 1:
            return self._shelf(parts[-1])
        if len(parts) == 1:
            if "tool" not in _norm(parts[0]).split():                 # a bare word that is exactly a menu's name ("Select", "Create") means the menu; "Select Tool" the tool
                menu = self._menu(parts[0], complete=True)
                if menu is not None:
                    return menu
            return self._tool(parts[0]) or self._shelf(parts[0]) or self._menu(parts[0], complete=True)
        menu = self._menu(parts[0], complete=False)
        return menu

    def _tool(self, text: str) -> MayaHit | None:
        words = _norm(text)
        words = re.sub(r"\btool\b", "", words).strip()
        name = TOOL_ALIASES.get(words) or TOOL_ALIASES.get(words + " tool")
        for t in self.tools:
            if t.name == name or _norm(t.tip) == _norm(text):
                return MayaHit("tool", t.tip or t.name, t.rect, True, t.active)
        return None

    def _shelf(self, text: str) -> MayaHit | None:
        want = _norm(text)
        if not want:
            return None
        exact = [b for b in self.shelf if _norm(b.title) == want]
        if len(exact) == 1:
            return MayaHit("shelf", exact[0].title, exact[0].rect, True)
        if exact:
            return None                                           # several buttons with this name: not a clear target
        tokens = set(want.split())
        loose = [b for b in self.shelf if len(tokens) >= 2 and tokens <= set(_norm(b.title).split())]
        return MayaHit("shelf", loose[0].title, loose[0].rect, True) if len(loose) == 1 else None

    def _menu(self, text: str, complete: bool) -> MayaHit | None:
        want = _norm(text)
        for label, r in self.menubar:
            if _norm(label) == want:
                return MayaHit("menu", label, r, complete)
        return None

    def tab_named(self, label: str) -> MayaHit | None:
        """A shelf tab by its name ("Rigging"); `active` says whether it is the one showing now."""
        want = _norm(label).replace(" ", "")                      # "UV Editing" on screen, "UVEditing" in Maya's own name
        for t in self.shelf_tabs:
            if want in (_norm(t.label).replace(" ", ""), _norm(t.name).replace(" ", "")):
                return MayaHit("shelf_tab", t.label, t.rect, True, t.selected)
        return None

    def menu_set_dropdown(self) -> MayaHit | None:
        if self.menu_set is None:
            return None
        return MayaHit("menu_set", self.menu_set[0], self.menu_set[2], True)

    # ---- the 3D view (Part C)
    def viewport_node(self, name: str) -> MayaHit | None:
        """A requested node's place in the 3D view: the projected box when it has a real size, else a small square at its pivot. None when the probe was not asked, the name is ambiguous, or it does not exist.
        `complete` False means the node exists but its point is outside the view."""
        entry = (self.scene.get("nodes") or {}).get(name)
        if not entry or entry.get("ambiguous"):
            return None
        view = _rect(self.scene.get("viewport"))
        if view is None:
            return None
        x, y = entry["pivot"]
        if not entry.get("inside") or not (view.x <= x <= view.x + view.w and view.y <= y <= view.y + view.h):
            return MayaHit("viewport_node", name, Rect(x, y, 1, 1), False)
        box = _rect(entry.get("box"))
        if box is not None and 24 <= box.w <= view.w * 0.6 and 24 <= box.h <= view.h * 0.6:
            return MayaHit("viewport_node", name, box, True)
        half = POINT_SIZE // 2
        return MayaHit("viewport_node", name, Rect(x - half, y - half, POINT_SIZE, POINT_SIZE), True)

    def node_occlusion(self, name: str) -> dict:
        """What the probe found out about the node being hidden behind another object: {"state": "clear" | "blocked" | "unknown", "by": [...]}. Empty (unknown) when it was not tested."""
        return ((self.scene.get("nodes") or {}).get(name) or {}).get("occlusion") or {}

    # ---- panels (Part B): rows of the Channel Box and Attribute Editor, dialogs and open menus
    @staticmethod
    def _key(text: str) -> str:
        return _norm(text.rstrip(": ").removesuffix("..."))

    def channel_box(self) -> dict | None:
        return self.panels.get("channel_box")

    def attribute_editor(self) -> dict | None:
        return self.panels.get("attribute_editor")

    def channel_row(self, label: str) -> MayaHit | None:
        """An attribute row of the Channel Box by its label ("Translate X"): the VALUE cell is the hit, the label's rectangle comes with it."""
        cb = self.channel_box()
        rows = [r for r in (cb or {}).get("rows", []) if self._key(r["label"]) == self._key(label)]
        if len(rows) != 1 or (value := _rect(rows[0].get("value_rect"))) is None:
            return None
        return MayaHit("channel_box", rows[0]["label"], value, True, label_rect=_rect(rows[0].get("rect")))

    def attribute_row(self, label: str) -> MayaHit | None:
        """A frame, button or labelled control of the Attribute Editor by its label ("Tessellation Attributes", "Focus")."""
        ae = self.attribute_editor()
        rows = [r for r in (ae or {}).get("rows", []) if self._key(r["label"]) == self._key(label)]
        if len(rows) != 1 or (rect := _rect(rows[0].get("rect"))) is None:
            return None
        return MayaHit("attribute_editor", rows[0]["label"], rect, True)

    def dialog(self, title: str) -> dict | None:
        """An open window by its title ("Mirror Joint Options"); None unless exactly one open window has it."""
        hits = [d for d in self.panels.get("dialogs", []) if self._key(d.get("title", "")) == self._key(title)]
        return hits[0] if len(hits) == 1 else None

    def dialog_field(self, title: str, label: str) -> MayaHit | None:
        """A labelled control of an open window ("Mirror Joint Options" > "Search for"): the input's rectangle, or the label's when it has no input of its own. None unless exactly one control has the label."""
        d = self.dialog(title)
        found = [c for c in (d or {}).get("controls", []) if self._key(c["label"]) == self._key(label)]
        if len(found) != 1:
            return None
        c = found[0]
        rect = _rect(c["rects"][0]) if c.get("rects") else _rect(c.get("label_rect"))
        return MayaHit("dialog_field", c["label"], rect, True, label_rect=_rect(c.get("label_rect"))) if rect is not None else None

    def dialog_button(self, title: str, name: str, section: str | None = None) -> MayaHit | None:
        """A button of an open window by its name. Quick Rig repeats "Create / Update" in sections 2, 4 and 5: with the step's section number the one at that place (top to bottom) is meant, when all of them are showing."""
        d = self.dialog(title)
        found = [b for b in (d or {}).get("buttons", []) if self._key(b["name"]) == self._key(name)]
        order = QUICK_RIG_REPEATED.get(self._key(name))
        if len(found) > 1 and section and order and section.isdigit() and int(section) in order and len(found) == len(order):
            found = [sorted(found, key=lambda b: b["rect"]["y"])[order.index(int(section))]]
        return MayaHit("dialog_button", found[0]["name"], r, True) if len(found) == 1 and (r := _rect(found[0]["rect"])) is not None else None

    def open_menu_item(self, path: list[str]) -> MayaHit | None:
        """The row of an OPEN menu that a menu path names, read from Maya's own menu window: the deepest open menu on the path wins ("Create" open, path Create > Polygon Primitives > Cube: the Polygon Primitives row,
        `complete` False; with that submenu open too: the Cube row, `complete`)."""
        menus = self.panels.get("open_menus", [])
        for i in range(len(path) - 1, 0, -1):
            for m in menus:
                if self._key(m.get("title", "")) != self._key(path[i - 1]):
                    continue
                rows = [r for r in m.get("items", []) if self._key(r["text"]) == self._key(path[i])]
                if len(rows) == 1 and (rect := _rect(rows[0]["rect"])) is not None:
                    return MayaHit("menu_item", rows[0]["text"], rect, i == len(path) - 1)
        return None

    def region(self, name: str) -> Rect | None:
        return self.regions.get(name)
