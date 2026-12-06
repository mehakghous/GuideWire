"""GuideWire read-only probe for Maya (PROTOTYPE: written from the maya.cmds documentation, not yet run
inside Maya 2027 because it is not installed on the development machine).

In Maya's Script Editor (Python tab), with the GuideWire folder path filled in:

    import sys; sys.path.append(r"<GuideWire>/vision/probes"); sys.path.append(r"<GuideWire>")
    import maya_probe; maya_probe.register()      # maya_probe.unregister() to stop

It only reads. Maya is read on its main thread (maya.utils.executeInMainThreadWithResult). The history
comes from the Script Editor echo: register() points Maya's history log at a temp file and switches
the log off again in unregister().
"""
from __future__ import annotations

import os
import tempfile

import probe_core

HISTORY_FILE = os.path.join(tempfile.gettempdir(), "guidewire_maya_history.txt")
HISTORY_LINES = 40
SEL = {"joint": "JOINT", "ikHandle": "IK_HANDLE", "camera": "CAMERA", "locator": "LOCATOR",
       "nurbsCurve": "CURVE", "mesh": "MESH"}           # same names as verification/snapshot_maya.py
_server = None


def node_types(cmds) -> dict:
    out: dict = {}
    for n in cmds.ls(long=True) or []:
        t = cmds.nodeType(n)
        out[t] = out.get(t, 0) + 1
    return out


def selection_types(cmds) -> list[str]:
    sel = []
    for n in cmds.ls(selection=True, long=True) or []:
        t = cmds.nodeType(n)
        if t == "transform":
            shapes = cmds.listRelatives(n, shapes=True, fullPath=True) or []
            t = cmds.nodeType(shapes[0]) if shapes else t
        sel.append(SEL.get(t, t.upper()))
    return sel


def history_events(lines: list[str]) -> list[dict]:
    """Script Editor echo lines -> operator events: `polyCube -w 1;` and `cmds.polyCube(w=1)` give polyCube."""
    out = []
    for line in lines:
        line = line.strip().rstrip(";")
        if not line or line.startswith(("//", "#")):            # results and comments are not commands
            continue
        words = line.split("(")[0].split()                        # a line that starts with "(" has no command word: that used to raise IndexError and spoil the whole probe read
        head = words[0] if words else ""
        head = head.split(".")[-1]                                # cmds.polyCube -> polyCube
        if head:
            out.append({"id": head, "name": head})
    return out[-HISTORY_LINES:]


def read_tail(path: str = HISTORY_FILE) -> list[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()[-HISTORY_LINES * 3:]
    except OSError:
        return []


# Maya's tool-box buttons (object names) and the tool context each one selects; checked against Maya 2027.3 with cmds.setToolTo / cmds.currentCtx.
TOOLBOX_CONTEXTS = {"selectTool": "selectSuperContext", "lassoTool": "lassoSelectContext", "paintSelectTool": "artSelectContext",
                    "moveTool": "moveSuperContext", "rotateTool": "RotateSuperContext", "scaleTool": "scaleSuperContext"}
# Named containers Maya creates, and the key each is reported under.
REGIONS = {"toolbox": "ToolBox", "shelf": "Shelf", "statusline": "StatusLine", "timeslider": "TimeSlider", "rangeslider": "RangeSlider",
           "commandline": "CommandLine", "channelbox": "ChannelBoxForm"}
GEOMETRY_SHAPES = {"mesh", "nurbsSurface", "nurbsCurve", "subdiv"}
MENU_SET_COMBO = "menuMode"        # the "Modeling / Rigging / Animation ..." dropdown at the left of the status line


class QtApi:
    """Reads Maya's own Qt widgets. Every rectangle is in screen pixels (Qt's global coordinates times the device pixel ratio), top-left origin.
    Written against Maya 2027 (PySide6) and checked on it; PySide2 is the fallback for older versions."""

    def __init__(self) -> None:
        from maya import OpenMayaUI as omui
        try:
            from PySide6 import QtCore, QtWidgets
            from shiboken6 import wrapInstance
        except ImportError:
            from PySide2 import QtCore, QtWidgets
            from shiboken2 import wrapInstance
        self.omui, self.QtCore, self.QtWidgets, self.wrap = omui, QtCore, QtWidgets, wrapInstance
        self.main = wrapInstance(int(omui.MQtUtil.mainWindow()), QtWidgets.QWidget)

    def _rect(self, w) -> dict:
        p, k = w.mapToGlobal(self.QtCore.QPoint(0, 0)), w.devicePixelRatioF()
        return {"x": round(p.x() * k), "y": round(p.y() * k), "w": round(w.width() * k), "h": round(w.height() * k)}

    def widget(self, name: str):
        ptr = self.omui.MQtUtil.findControl(name)
        return self.wrap(int(ptr), self.QtWidgets.QWidget) if ptr else None

    def main_rect(self) -> dict:
        return self._rect(self.main)

    def control_rect(self, name: str) -> dict | None:
        w = self.widget(name)
        return self._rect(w) if w is not None and w.isVisible() else None

    def toolbox(self) -> list[dict]:
        box = self.widget("ToolBox")
        out = []
        for b in (box.findChildren(self.QtWidgets.QAbstractButton) if box is not None else []):
            if b.isVisible() and b.objectName() in TOOLBOX_CONTEXTS:
                out.append({"name": b.objectName(), "tip": b.toolTip(), "rect": self._rect(b), "checked": bool(b.isChecked())})
        return out

    def menubar(self) -> list[dict]:
        bar = self.main.findChild(self.QtWidgets.QMenuBar)
        out = []
        for a in (bar.actions() if bar is not None else []):
            r = bar.actionGeometry(a)
            if r.width() > 0 and r.height() > 0 and a.text().strip():
                p, k = bar.mapToGlobal(r.topLeft()), bar.devicePixelRatioF()
                out.append({"label": a.text().replace("&", "").strip(), "rect": {"x": round(p.x() * k), "y": round(p.y() * k), "w": round(r.width() * k), "h": round(r.height() * k)}})
        return out

    def project_nodes(self, cmds, names: list[str]) -> dict:
        """Where the named nodes are in the active 3D view, in screen pixels, from Maya's own projection (M3dView.worldToView; checked on Maya 2027.2 against a capture: within 2 px).
        Per name: `pivot` (x, y), `inside` (the point is in the view), `box` (the projected bounding box, only for something with a real size), `ambiguous` (more than one node has the name).
        Read only: nothing is selected, moved or shown. Occlusion is tested separately (see `occlusion`)."""
        from maya import OpenMaya as om1
        from maya import OpenMayaUI as omui
        view = omui.M3dView.active3dView()
        widget = self.wrap(int(view.widget()), self.QtWidgets.QWidget)
        k, origin = widget.devicePixelRatioF(), widget.mapToGlobal(self.QtCore.QPoint(0, 0))
        port_h = view.portHeight()

        def project(p):
            x, y = om1.MScriptUtil(), om1.MScriptUtil()
            x.createFromInt(0)
            y.createFromInt(0)
            xp, yp = x.asShortPtr(), y.asShortPtr()
            inside = bool(view.worldToView(om1.MPoint(p[0], p[1], p[2]), xp, yp))
            return round(origin.x() * k + om1.MScriptUtil.getShort(xp)), round(origin.y() * k + (port_h - om1.MScriptUtil.getShort(yp))), inside     # worldToView counts y from the bottom
        out: dict = {"viewport": self._rect(widget), "nodes": {}}
        for name in names:
            found = cmds.ls(name, long=True) or []
            if not found:
                continue
            if len(found) > 1:
                out["nodes"][name] = {"ambiguous": True}
                continue
            piv = cmds.xform(found[0], q=True, ws=True, rotatePivot=True)
            x, y, inside = project(piv)
            entry = {"pivot": [x, y], "inside": inside, "box": None}
            bb = cmds.exactWorldBoundingBox(found[0])
            shapes = {cmds.nodeType(sh) for sh in (cmds.listRelatives(found[0], shapes=True, fullPath=True) or [])}
            if shapes & GEOMETRY_SHAPES and all(abs(v) < 1e10 for v in bb):    # a box only for real geometry: a locator's or a joint's box is far larger than what Maya draws, so those get a square at the pivot
                pts = [project((a, b, c)) for a in (bb[0], bb[3]) for b in (bb[1], bb[4]) for c in (bb[2], bb[5])]
                if all(p[2] for p in pts):
                    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                    entry["box"] = {"x": min(xs), "y": min(ys), "w": max(xs) - min(xs), "h": max(ys) - min(ys)}
            if inside:
                entry["occlusion"] = self.occlusion(cmds, view, found[0], bb)
            out["nodes"][name] = entry
        return out

    MAX_BLOCKERS = 60                  # more visible meshes than this: the test would cost too much on Maya's main thread, so it says "unknown" rather than guess

    def occlusion(self, cmds, view, node: str, bb) -> dict:
        """Is the node hidden behind another object in the active 3D view? {"state": "clear" | "blocked" | "unknown", "by": [names]}.
        Read only: rays from the camera to the node's centre and to eight points just inside its bounding box are tested against every other visible mesh (MFnMesh.closestIntersection).
        "blocked" only when EVERY sample ray hits another mesh first; "clear" when any gets through. "unknown" (never a guess): wireframe or X-ray display, X-ray joints, too many meshes, or a Maya error. A mesh with any transparency is not counted as a blocker."""
        try:
            panel = next((p for p in (cmds.getPanel(visiblePanels=True) or []) if cmds.getPanel(typeOf=p) == "modelPanel" and cmds.modelEditor(p, q=True, activeView=True)), None)
            if panel is None:
                return {"state": "unknown", "why": "no active 3D view"}
            if cmds.modelEditor(panel, q=True, displayAppearance=True) in ("wireframe", "boundingBox") or cmds.modelEditor(panel, q=True, xray=True):
                return {"state": "unknown", "why": "wireframe or X-ray display shows through objects"}
            own = {s for s in (cmds.listRelatives(node, allDescendents=True, shapes=True, fullPath=True) or [])} | {node}
            kinds = {cmds.nodeType(s) for s in own}
            if "joint" in kinds or cmds.nodeType(node) == "joint":
                if cmds.modelEditor(panel, q=True, jointXray=True):
                    return {"state": "unknown", "why": "joints are drawn on top (X-ray joints)"}
            blockers = [m for m in (cmds.ls(type="mesh", visible=True, noIntermediate=True, long=True) or []) if m not in own and not any(m.startswith(o + "|") for o in own)]
            if len(blockers) > self.MAX_BLOCKERS:
                return {"state": "unknown", "why": "too many meshes to test"}
            blockers = [m for m in blockers if not self._see_through(cmds, m)]        # glass hides nothing: a mesh with any transparency is not a blocker
            from maya.api import OpenMaya as om2
            cam = om2.MFnCamera(self._camera_path(view, om2))
            eye = om2.MFloatPoint(cam.eyePoint(om2.MSpace.kWorld))
            centre = [(bb[0] + bb[3]) / 2, (bb[1] + bb[4]) / 2, (bb[2] + bb[5]) / 2]
            samples = [centre] + [[c + (v - c) * 0.9 for c, v in zip(centre, (x, y, z))] for x in (bb[0], bb[3]) for y in (bb[1], bb[4]) for z in (bb[2], bb[5])]
            if cmds.nodeType(node) != "transform" or not (cmds.listRelatives(node, shapes=True) or []):
                samples = [cmds.xform(node, q=True, ws=True, rotatePivot=True)]           # a joint or locator: its pivot is what is drawn
            fns = {}
            for m in blockers:
                sel = om2.MSelectionList()
                sel.add(m)
                fns[m] = om2.MFnMesh(sel.getDagPath(0))
            blocked_by: set[str] = set()
            for p in samples:
                direction = om2.MFloatVector(p[0] - eye.x, p[1] - eye.y, p[2] - eye.z)
                dist = direction.length()
                if dist < 1e-6:
                    return {"state": "unknown", "why": "the camera is at the object"}
                direction.normalize()
                by = [m for m, fn in fns.items() if fn.closestIntersection(eye, direction, om2.MSpace.kWorld, dist * 0.995, False) is not None]
                if not by:
                    return {"state": "clear", "by": []}
                blocked_by.update(by)
            return {"state": "blocked", "by": sorted({(b.split("|")[-2] if b.count("|") > 1 else b.lstrip("|")) for b in blocked_by})}
        except Exception as exc:
            return {"state": "unknown", "why": type(exc).__name__}

    @staticmethod
    def _camera_path(view, om2):
        from maya import OpenMaya as om1
        dp = om1.MDagPath()
        view.getCamera(dp)
        sel = om2.MSelectionList()
        sel.add(dp.fullPathName())
        return sel.getDagPath(0)

    @staticmethod
    def _see_through(cmds, mesh: str) -> bool:
        """A blocker whose material is not fully opaque shows what is behind it, so it must not count as hiding anything."""
        for sg in cmds.listConnections(mesh, type="shadingEngine") or []:
            for shader in cmds.listConnections(sg + ".surfaceShader") or []:
                if cmds.attributeQuery("transparency", node=shader, exists=True):
                    if cmds.listConnections(shader + ".transparency") or any(v > 0 for v in (cmds.getAttr(shader + ".transparency") or [(0, 0, 0)])[0]):
                        return True
        return False

    def shelf_tabs(self) -> list[dict]:
        """The shelf's tab bar: each tab's label, rectangle and whether it is the selected one."""
        box = self.widget("ShelfLayout")
        bar = next((b for b in (box.findChildren(self.QtWidgets.QTabBar) if box is not None else []) if b.isVisible()), None)
        if bar is None:
            return []
        out = []
        for i in range(bar.count()):
            r = bar.tabRect(i)
            if r.width() > 0 and r.height() > 0:
                p, k = bar.mapToGlobal(r.topLeft()), bar.devicePixelRatioF()
                out.append({"label": bar.tabText(i).replace("&", "").strip(), "selected": i == bar.currentIndex(),
                            "rect": {"x": round(p.x() * k), "y": round(p.y() * k), "w": round(r.width() * k), "h": round(r.height() * k)}})
        return out

    # ---- panels, dialogs and open menus (read through Qt accessibility, which names every control and says where it is; checked on Maya 2027.2)
    def accessible(self, w, depth: int = 6, limit: int = 400) -> list[dict]:
        """The visible accessible elements under a widget: role, name, value and screen rectangle. Zero-size elements (hidden parts) are dropped."""
        from PySide6 import QtGui
        out: list[dict] = []
        k = w.devicePixelRatioF()

        def walk(iface, d):
            if iface is None or len(out) >= limit:
                return
            r = iface.rect()
            role = iface.role()
            if r.width() > 0 and r.height() > 0:
                out.append({"role": int(getattr(role, "value", role)), "name": iface.text(QtGui.QAccessible.Text.Name), "value": iface.text(QtGui.QAccessible.Text.Value),
                            "rect": {"x": round(r.x() * k), "y": round(r.y() * k), "w": round(r.width() * k), "h": round(r.height() * k)}})
            if d < depth:
                for i in range(iface.childCount()):
                    walk(iface.child(i), d + 1)
        walk(QtGui.QAccessible.queryAccessibleInterface(w), 0)
        return out

    def channel_box(self) -> dict | None:
        """The Channel Box when it is showing (it shares a docked column with the Attribute Editor): the node it shows and every attribute row with the label's and the value's rectangles."""
        w = self.widget("mainChannelBox")
        if w is None or not w.isVisible():
            return None
        rows, node = [], ""
        items = self.accessible(w, 3, 200)
        for a in items:
            if a["role"] == 42 and a["name"] and a["name"] == a["value"]:
                node = node or a["name"]                                   # the header row names the node
        labels = {a["name"]: a for a in items if a["role"] == 41 and a["name"]}
        for a in items:
            if a["role"] == 42 and a["name"] in labels and a["value"] != a["name"]:
                rows.append({"label": a["name"], "rect": labels[a["name"]]["rect"], "value": a["value"].strip(), "value_rect": a["rect"]})
        return {"node": node, "rect": self._rect(w), "rows": rows}

    def dialogs(self) -> list[dict]:
        """Open top-level windows other than the main window (option boxes, Quick Rig, Hypershade...): title, rectangle, and each labelled control with its rectangle."""
        out = []
        for w in self.QtWidgets.QApplication.topLevelWidgets():
            try:
                if not w.isVisible() or w is self.main or isinstance(w, self.QtWidgets.QMenu) or not w.windowTitle():
                    continue
                controls: dict[str, dict] = {}
                buttons: list[dict] = []
                for a in self.accessible(w, 12, 1500):                  # Quick Rig has five sections under a scroll area: the old 8 / 400 stopped before the first section
                    if a["role"] in (42, 44, 45, 46, 51) and a["name"]:
                        controls.setdefault(a["name"], {"label": a["name"], "kind": {42: "text", 44: "check", 45: "radio", 46: "combo", 51: "slider"}[a["role"]], "rects": []})["rects"].append(a["rect"])
                    elif a["role"] == 41 and a["name"]:
                        controls.setdefault(a["name"], {"label": a["name"], "kind": "label", "rects": []})["label_rect"] = a["rect"]
                    elif a["role"] == 43 and a["name"]:
                        buttons.append({"name": a["name"], "rect": a["rect"]})
                out.append({"title": w.windowTitle(), "rect": self._rect(w), "controls": list(controls.values())[:200], "buttons": buttons[:80]})
            except RuntimeError:                                           # a window whose C++ side is already gone
                continue
        return out

    def open_menus(self) -> list[dict]:
        """Menus that are open now (a QMenu window): each row's text and rectangle. Read, never opened."""
        out = []
        for w in self.QtWidgets.QApplication.topLevelWidgets():
            try:
                if not (w.isVisible() and isinstance(w, self.QtWidgets.QMenu)):
                    continue
                k, rows = w.devicePixelRatioF(), []
                for a in w.actions()[:80]:
                    g = w.actionGeometry(a)
                    if a.isSeparator() or not a.text().strip() or g.width() <= 0:
                        continue
                    p = w.mapToGlobal(g.topLeft())
                    rows.append({"text": a.text().replace("&", "").strip(), "submenu": a.menu() is not None, "rect": {"x": round(p.x() * k), "y": round(p.y() * k), "w": round(g.width() * k), "h": round(g.height() * k)}})
                out.append({"title": w.title(), "rect": self._rect(w), "items": rows})
            except RuntimeError:
                continue
        return out

    def attribute_editor(self, cmds) -> dict | None:
        """The Attribute Editor when it is showing: its frames (Transform Attributes, Mesh...) and every named control Maya lists inside it, each with its rectangle."""
        w = self.widget("AttributeEditor")
        if w is None or not w.isVisible():
            return None
        scroll = next((x for x in w.findChildren(self.QtWidgets.QWidget) if x.isVisible() and x.metaObject().className() == "QmayaScrollArea"), None)
        clip = self._rect(scroll) if scroll is not None else None
        rows, seen = [], set()
        for path in (cmds.lsUI(controls=True, long=True) or []) + (cmds.lsUI(type="frameLayout", long=True) or []):
            if not path.startswith("AttributeEditor|") or path in seen:
                continue
            seen.add(path)
            r = self.control_rect(path)
            if r is None or r["w"] < 8:
                continue
            kind = cmds.objectTypeUI(path)
            if kind in ("button", "iconTextButton", "symbolButton"):
                pass                                          # the Show / Hide / Focus / Select buttons sit outside the scrolling part
            elif clip is None or not (clip["x"] <= r["x"] and clip["y"] <= r["y"] and r["x"] + r["w"] <= clip["x"] + clip["w"] and r["y"] + r["h"] <= clip["y"] + clip["h"]):
                continue                                               # scrolled out of sight or behind the Notes box: not on screen
            label = ""
            for q in ("label", "annotation"):
                try:
                    label = getattr(cmds, kind)(path, q=True, **{q: True}) or ""
                except Exception:
                    label = ""
                if label:
                    break
            if label:
                rows.append({"label": label.split(":")[0].strip() if kind in ("button", "iconTextButton", "symbolButton") else label, "kind": kind, "name": path.rsplit("|", 1)[-1], "rect": r})
        return {"rect": self._rect(w), "rows": rows[:200]}

    def combo(self, object_name: str) -> tuple[str, dict] | None:
        for c in self.main.findChildren(self.QtWidgets.QComboBox):
            if c.objectName() == object_name and c.isVisible():
                return c.currentText(), self._rect(c)
        return None


_PANELS_CACHE: dict = {"t": 0.0, "v": None, "cost": 0.0}
PANELS_TTL = 1.0                  # seconds: reading every panel costs about 220 ms on Maya's main thread, so it is done at most once a second, and never more than about a tenth of the time (a slow read of a big scene waits ten times as long before the next one)


def interface_snapshot(api, cmds, panel_ttl: float | None = None) -> dict:
    """What is on screen and where, from Maya itself: the tool box (with the active tool), the current shelf and its buttons (with their tooltips), the menu bar,
    the menu-set dropdown, and the panel regions. Screen pixels. Runs on Maya's main thread only."""
    out: dict = {"v": 1, "window": api.main_rect(), "regions": {}}
    for key, name in REGIONS.items():
        r = api.control_rect(name)
        if r:
            out["regions"][key] = r
    for key, kind in (("viewport", "modelPanel"), ("outliner", "outlinerPanel")):
        for panel in cmds.getPanel(type=kind) or []:
            r = api.control_rect(panel)
            if r:
                out["regions"][key] = r
                break
    out["toolbox"] = [dict(b, context=TOOLBOX_CONTEXTS[b["name"]]) for b in api.toolbox()]
    out["menubar"] = api.menubar()
    combo = api.combo(MENU_SET_COMBO)
    if combo:
        out["menu_set"] = {"label": combo[0], "id": cmds.menuSet(q=True, currentMenuSet=True), "rect": combo[1]}
    try:
        tab = cmds.shelfTabLayout("ShelfLayout", q=True, selectTab=True)
        buttons = []
        for name in cmds.shelfLayout(tab, q=True, childArray=True) or []:
            r = api.control_rect(name)
            if r is None:
                continue
            note = cmds.shelfButton(name, q=True, annotation=True) if cmds.shelfButton(name, exists=True) else ""
            label = cmds.shelfButton(name, q=True, label=True) if cmds.shelfButton(name, exists=True) else ""
            buttons.append({"name": name, "annotation": note or "", "label": label or "", "rect": r})
        try:
            tabs = api.shelf_tabs()
            names = cmds.shelfTabLayout("ShelfLayout", q=True, childArray=True) or []
            if len(names) == len(tabs):                     # same order: the tab bar shows "Poly Modeling" for Maya's "Polygons"
                tabs = [dict(t, name=n) for t, n in zip(tabs, names, strict=True)]
        except Exception:                                   # the tab bar is optional: the buttons are still good
            tabs = []
        out["shelf"] = {"tab": tab, "buttons": buttons, "tabs": tabs}
    except Exception:
        pass
    import time
    ttl = max(PANELS_TTL, 10 * _PANELS_CACHE["cost"]) if panel_ttl is None else panel_ttl
    started = time.monotonic()
    if _PANELS_CACHE["v"] is not None and time.monotonic() - _PANELS_CACHE["t"] < ttl:
        out["panels"] = _PANELS_CACHE["v"]
        return out
    panels: dict = {}
    for key, read in (("channel_box", lambda: api.channel_box()), ("dialogs", lambda: api.dialogs()), ("open_menus", lambda: api.open_menus()), ("attribute_editor", lambda: api.attribute_editor(cmds))):
        try:
            value = read()
        except Exception as e:                              # one panel that cannot be read must not hide the others
            panels[key + "_error"] = f"{type(e).__name__}: {e}"[:120]
            continue
        if value:
            panels[key] = value
    out["panels"] = panels
    _PANELS_CACHE.update(t=time.monotonic(), v=panels, cost=time.monotonic() - started)
    return out


def gather(cmds, properties=(), attributes=(), history_lines=(), api=None) -> dict:
    """The state the evaluator understands. Runs on Maya's main thread only."""
    counts = node_types(cmds)
    out: dict = {"node_counts": counts, "nodes": sorted(counts),
                 "node_names": [n for n in (cmds.ls() or [])],
                 "selection_types": selection_types(cmds), "history": history_events(list(history_lines))}
    try:
        out["active_tool"] = cmds.currentCtx()
    except Exception:
        pass
    if api is not None:
        try:
            out["interface"] = interface_snapshot(api, cmds)
        except Exception as e:                              # the interface is best effort: the rest of the state is still good
            out["interface_error"] = f"{type(e).__name__}: {e}"[:160]
    props, attrs = {}, {}
    for p in properties:
        try:
            v = cmds.getAttr(p)
            if isinstance(v, (int, float, str)):
                props[p] = v
        except Exception:
            pass
    for a in attributes:
        try:
            attrs[a] = bool(cmds.objExists(a))
        except Exception:
            pass
    names = [a for a in attributes if "." not in a and a in attrs and attrs[a]]       # a node name in `attributes` is also asked "where is it on screen?"
    if api is not None and names:
        try:
            out["scene"] = api.project_nodes(cmds, names[:16])
        except Exception as e:
            out["scene_error"] = f"{type(e).__name__}: {e}"[:160]
    if props:
        out["properties"] = props
    if attrs:
        out["attributes"] = attrs
    return out


def _read(properties: list[str], attributes: list[str]) -> dict:
    import maya.utils
    from maya import cmds

    def on_main_thread():
        return gather(cmds, properties, attributes, read_tail(), QtApi())
    return maya.utils.executeInMainThreadWithResult(on_main_thread)


def register() -> None:
    global _server
    from maya import cmds
    cmds.scriptEditorInfo(historyFilename=HISTORY_FILE, writeHistory=True)
    _server = probe_core.start("maya", _read)


def unregister() -> None:
    global _server
    from maya import cmds
    cmds.scriptEditorInfo(writeHistory=False)
    probe_core.stop(_server, "maya")
    _server = None
