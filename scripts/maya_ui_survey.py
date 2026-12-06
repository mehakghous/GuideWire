"""Dev-time survey of Maya's interface: what Maya itself can say about each part of its window (Part A of docs/maya_highlights_plan.md).

Run it inside a THROW-AWAY Maya (never the learner's): it builds every menu (so Maya fills in the lazy ones), switches menu sets and shelf tabs and restores them, and makes a cube and a joint in
a new scene so the Channel Box, Attribute Editor, Outliner and viewport have something to show. The shipped probe (vision/probes/maya_probe.py) never does any of this: it only reads.

    python scripts/maya_ui_survey.py            # starts Maya 2027, waits, prints where the report is
Inside Maya:  import sys; sys.path.append(r"<GuideWire>/scripts"); sys.path.append(r"<GuideWire>/vision/probes"); import maya_ui_survey; maya_ui_survey.run()

Writes %TEMP%/guidewire_maya/survey.json. Every section is separate: a failing one records its error and the rest still run.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback

OUT = os.path.join(tempfile.gettempdir(), "guidewire_maya", "survey.json")
MAX_ITEMS = 400


def _section(report: dict, name: str, fn) -> None:
    try:
        report[name] = fn()
    except Exception as e:                                           # one broken section must not hide the others
        report[name] = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-600:]}


def _rect(api, w) -> dict:
    return api._rect(w)


def _menu_items(api, menu, depth=0) -> list[dict]:
    """The actions of one QMenu, recursing into submenus. aboutToShow builds Maya's lazy menus."""
    if depth > 4:
        return []
    try:
        menu.aboutToShow.emit()
    except Exception:
        pass
    out = []
    for a in menu.actions()[:MAX_ITEMS]:
        item = {"text": a.text().replace("&", "").strip(), "separator": a.isSeparator(), "checkable": a.isCheckable(), "enabled": a.isEnabled(),
                "tooltip": a.toolTip() if a.toolTip() != a.text() else ""}
        sub = a.menu()
        if sub is not None:
            item["items"] = _menu_items(api, sub, depth + 1)
        out.append(item)
    return out


def menus(api, cmds) -> dict:
    """Every menu of every menu set: the menu-bar labels and all their items. The menu bar changes with the menu set, so it is read per set."""
    from PySide6 import QtWidgets
    original = cmds.menuSet(q=True, currentMenuSet=True)
    sets = {}
    for ms in cmds.menuSet(q=True, allMenuSets=True) or []:
        from maya import mel
        mel.eval('setMenuMode "%s"' % ms)                            # what the dropdown calls: cmds.menuSet alone does not rebuild the menu bar
        for _ in range(5):                                            # the menu bar is rebuilt on later events, not inside this call
            QtWidgets.QApplication.processEvents()
        cmds.refresh()
        bar = max((b for b in api.main.findChildren(QtWidgets.QMenuBar) if b.isVisible() and b.parent() is api.main or b.isVisible() and b.objectName() == "MayaWindow|MainMayaWindow"),
                  key=lambda b: b.width(), default=api.main.findChild(QtWidgets.QMenuBar))
        entries = []
        for a in bar.actions():
            if not a.isVisible():
                continue
            r = bar.actionGeometry(a)
            if a.text().strip() and r.width() > 0:
                entries.append({"label": a.text().replace("&", "").strip(), "rect": api._rect_of(bar, r), "items": _menu_items(api, a.menu()) if a.menu() else []})
        sets[ms] = {"bar": bar.objectName(), "label": cmds.menuSet(ms, q=True, label=True), "menus": entries}
    mel.eval('setMenuMode "%s"' % original)
    return sets


def shelves(api, cmds) -> dict:
    tabs = cmds.shelfTabLayout("ShelfLayout", q=True, tabLabelIndex=True) or []
    names = cmds.shelfTabLayout("ShelfLayout", q=True, childArray=True) or []
    original = cmds.shelfTabLayout("ShelfLayout", q=True, selectTab=True)
    out = {}
    for name in names:
        cmds.shelfTabLayout("ShelfLayout", e=True, selectTab=name)
        cmds.refresh()
        buttons = []
        for b in cmds.shelfLayout(name, q=True, childArray=True) or []:
            if not cmds.shelfButton(b, exists=True):
                continue
            r = api.control_rect(b)
            buttons.append({"name": b, "label": cmds.shelfButton(b, q=True, label=True), "annotation": cmds.shelfButton(b, q=True, annotation=True),
                            "image": cmds.shelfButton(b, q=True, image=True), "visible": r is not None, "rect": r})
        out[name] = buttons
    cmds.shelfTabLayout("ShelfLayout", e=True, selectTab=original)
    return {"tab_labels": tabs, "tabs": out}


def widget_tree(api, root, depth=3, limit=80) -> list[dict]:
    from PySide6 import QtWidgets
    rows = []

    def walk(w, d):
        if len(rows) >= limit or d > depth:
            return
        rows.append({"depth": d, "class": type(w).__name__, "qt_class": w.metaObject().className(), "name": w.objectName(), "visible": w.isVisible(),
                     "rect": api._rect(w) if w.isVisible() else None})
        for c in w.children():
            if isinstance(c, QtWidgets.QWidget):
                walk(c, d + 1)
    walk(root, 0)
    return rows


def panels(api, cmds) -> dict:
    """Channel Box, Attribute Editor, Outliner, Time Slider, viewport: where each is, what Qt class draws it, and whether its ROWS are real widgets or model rows with a rectangle."""
    from PySide6 import QtWidgets
    out = {}
    if cmds.file(q=True, modified=True):                              # never throw away someone's work: the survey needs a clean scene
        raise RuntimeError("the open scene has unsaved changes; save it or open a new scene first")
    cmds.file(new=True)
    cube = cmds.polyCube(name="surveyCube")[0]
    cmds.select(clear=True)
    j = cmds.joint(p=(0, 0, 0), name="surveyJoint")
    cmds.select(cube)
    cmds.refresh()
    for key, ctrl in (("channelbox", "ChannelBoxForm"), ("timeslider", "TimeSlider"), ("rangeslider", "RangeSlider"), ("commandline", "CommandLine"), ("statusline", "StatusLine")):
        w = api.widget(ctrl)
        out[key] = {"control": ctrl, "found": w is not None, "rect": api.control_rect(ctrl), "tree": widget_tree(api, w, 3, 60) if w is not None else []}
    try:
        cb = cmds.channelBox("mainChannelBox", q=True, exists=True)
        w = api.widget("mainChannelBox")
        info = {"exists": bool(cb), "class": type(w).__name__ if w is not None else None, "qt_class": w.metaObject().className() if w is not None else None}
        info["selected_attrs_api"] = cmds.listAttr(cube, keyable=True)[:12]
        for v in w.findChildren(QtWidgets.QAbstractItemView) if w is not None else []:
            m = v.model()
            if m is not None:
                rows = []
                for r in range(min(m.rowCount(), 30)):
                    idx = m.index(r, 0)
                    vr = v.visualRect(idx)
                    p = v.viewport().mapToGlobal(vr.topLeft())
                    rows.append({"row": r, "text": m.data(idx), "rect": {"x": round(p.x() * v.devicePixelRatioF()), "y": round(p.y() * v.devicePixelRatioF()),
                                                                           "w": round(vr.width() * v.devicePixelRatioF()), "h": round(vr.height() * v.devicePixelRatioF())}})
                info.setdefault("views", []).append({"class": type(v).__name__, "name": v.objectName(), "rows": rows})
        out["channelbox_rows"] = info
    except Exception as e:
        out["channelbox_rows"] = {"error": f"{type(e).__name__}: {e}"}
    outl = {}
    for p in cmds.getPanel(type="outlinerPanel") or []:
        w = api.widget(p)
        outl[p] = {"rect": api.control_rect(p), "tree": widget_tree(api, w, 3, 40) if w is not None else []}
        if w is not None:
            for v in w.findChildren(QtWidgets.QAbstractItemView):
                m = v.model()
                if m is not None:
                    rows = []
                    for r in range(min(m.rowCount(), 30)):
                        idx = m.index(r, 0)
                        vr = v.visualRect(idx)
                        pt = v.viewport().mapToGlobal(vr.topLeft())
                        k = v.devicePixelRatioF()
                        rows.append({"text": m.data(idx), "rect": {"x": round(pt.x() * k), "y": round(pt.y() * k), "w": round(vr.width() * k), "h": round(vr.height() * k)}})
                    outl[p].setdefault("views", []).append({"class": type(v).__name__, "rows": rows})
    out["outliner"] = outl
    out["attribute_editor"] = {}
    try:
        from maya import mel
        mel.eval("openAEWindow")
        cmds.refresh()
        for name in ("AttributeEditor", "AttributeEditorWorkspaceControl"):
            w = api.widget(name)
            if w is not None:
                out["attribute_editor"][name] = {"rect": api.control_rect(name), "tree": widget_tree(api, w, 4, 120)}
        out["attribute_editor"]["controls_api"] = [c for c in (cmds.lsUI(controls=True) or []) if "AttrFld" in c or "attrControlGrp" in c.lower()][:40]
    except Exception as e:
        out["attribute_editor"]["error"] = f"{type(e).__name__}: {e}"
    out["_scene"] = {"cube": cube, "joint": j}
    return out


def viewport(api, cmds) -> dict:
    """Where Maya's own projection puts the selected cube's pivot and bounding-box corners, in screen pixels (compare with a capture to prove or kill worldToView as a viewport signal)."""
    from maya import OpenMayaUI as omui
    out = {"panels": {}}
    view = omui.M3dView.active3dView()
    panel = cmds.getPanel(withFocus=True)
    wrap = api.widget(panel) if panel else None
    out["focus_panel"] = panel
    out["view_widget_rect"] = api.control_rect(panel) if panel else None
    pts = {}
    for name, node in (("cube", "surveyCube"), ("joint", "surveyJoint")):
        if cmds.objExists(node):
            pts[name] = {"pivot": cmds.xform(node, q=True, ws=True, rotatePivot=True), "bbox": cmds.exactWorldBoundingBox(node)}
    out["objects"] = pts
    out["view_size"] = [view.portWidth(), view.portHeight()]
    # worldToView needs the legacy MPoint of maya.OpenMaya (api 1)
    from maya import OpenMaya as om1
    projected = {}
    for name in pts:
        pivot = pts[name]["pivot"]
        xp, yp = om1.MScriptUtil().asShortPtr(), om1.MScriptUtil().asShortPtr()
        ok = view.worldToView(om1.MPoint(*pivot), xp, yp)
        projected[name] = {"in_view": bool(ok), "x": om1.MScriptUtil.getShort(xp), "y": om1.MScriptUtil.getShort(yp)}
    out["pivot_view_xy"] = projected
    # the widget that holds the 3D port, to turn view coordinates into screen pixels
    from PySide6 import QtWidgets
    port = wrap.findChildren(QtWidgets.QWidget) if wrap is not None else []
    out["port_candidates"] = [{"class": type(c).__name__, "name": c.objectName(), "rect": api._rect(c)} for c in port if c.isVisible() and c.width() > 200][:8]
    return out


def popups_and_dialogs(api, cmds) -> dict:
    """Top-level windows now, then again with an option-box dialog open (Create > Polygon Primitives > Cube Options): are dialogs and their fields Qt widgets with names and rectangles?"""
    from PySide6 import QtWidgets
    from maya import mel

    def tops():
        return [{"class": type(w).__name__, "qt_class": w.metaObject().className(), "name": w.objectName(), "title": w.windowTitle(), "rect": api._rect(w)}
                for w in QtWidgets.QApplication.topLevelWidgets() if w.isVisible()]
    out = {"before": tops()}
    mel.eval("CreatePolygonCubeOptions")
    cmds.refresh()
    out["after"] = tops()
    for w in QtWidgets.QApplication.topLevelWidgets():
        if w.isVisible() and "ption" in w.windowTitle():
            out["dialog_a11y"] = [a for a in a11y(api, w, 8, 400) if a["rect"]["w"] > 0 and (a["name"] or a["value"])]
            out["dialog_tree"] = widget_tree(api, w, 5, 200)
            out["dialog_labels"] = [(c.text(), api._rect(c)) for c in w.findChildren(QtWidgets.QLabel) if c.isVisible() and c.text()][:40]
            out["dialog_fields"] = [(type(c).__name__, c.objectName(), api._rect(c)) for c in w.findChildren(QtWidgets.QAbstractSpinBox) + w.findChildren(QtWidgets.QLineEdit) if c.isVisible()][:40]
            w.close()
    return out


# ---------------------------------------------------------------------------------- Part B / C: the panels, open menus and the viewport, in more depth
def view_rows(api, view, limit=40) -> dict:
    """An item view's rows as text and screen rectangle (every role that holds text, since Maya's models do not always answer DisplayRole)."""
    if not hasattr(view, "model"):                                   # findControl hands back a plain QWidget even for a table view: wrap it as what it is
        import shiboken6
        from PySide6 import QtWidgets
        view = shiboken6.wrapInstance(int(shiboken6.getCppPointer(view)[0]), QtWidgets.QAbstractItemView)
    m = view.model()
    k = view.devicePixelRatioF()
    out = {"class": view.metaObject().className(), "name": view.objectName(), "rows": m.rowCount() if m else None, "cols": m.columnCount() if m else None, "cells": []}
    if m is None:
        return out
    for r in range(min(m.rowCount(), limit)):
        for c in range(min(m.columnCount(), 3)):
            idx = m.index(r, c)
            vr = view.visualRect(idx)
            p = view.viewport().mapToGlobal(vr.topLeft())
            roles = {str(role): m.data(idx, role) for role in (0, 1, 2, 3, 8, 13) if m.data(idx, role) not in (None, "")}
            out["cells"].append({"r": r, "c": c, "roles": roles, "rect": {"x": round(p.x() * k), "y": round(p.y() * k), "w": round(vr.width() * k), "h": round(vr.height() * k)}})
    return out


def a11y(api, w, depth=3, limit=80) -> list[dict]:
    """Qt accessibility: item views and Maya's own controls answer with a name and a rectangle for each child even when the model cannot be reached from Python."""
    from PySide6 import QtGui
    out = []

    def walk(iface, d, path):
        if iface is None or len(out) >= limit:
            return
        r = iface.rect()
        k = w.devicePixelRatioF()
        out.append({"path": path, "role": int(iface.role().value) if hasattr(iface.role(), "value") else int(iface.role()), "name": iface.text(QtGui.QAccessible.Text.Name), "value": iface.text(QtGui.QAccessible.Text.Value),
                    "rect": {"x": round(r.x() * k), "y": round(r.y() * k), "w": round(r.width() * k), "h": round(r.height() * k)}})
        if d < depth:
            for i in range(iface.childCount()):
                walk(iface.child(i), d + 1, path + [i])
    walk(QtGui.QAccessible.queryAccessibleInterface(w), 0, [])
    return out


def big_widgets(api, root, min_area=3000, limit=60) -> list[dict]:
    from PySide6 import QtWidgets
    out = []
    for w in root.findChildren(QtWidgets.QWidget):
        if w.isVisible() and w.width() * w.height() >= min_area and len(out) < limit:
            out.append({"qt_class": w.metaObject().className(), "name": w.objectName(), "item_view": w.inherits("QAbstractItemView"), "rect": api._rect(w)})
    return out


def text_widgets(api, root, limit=200) -> list[dict]:
    """Every visible label, field, button and check box under `root` with its text and rectangle."""
    from PySide6 import QtWidgets
    out = []
    for w in root.findChildren(QtWidgets.QWidget):
        if not w.isVisible() or len(out) >= limit:
            continue
        text = None
        for getter in ("text", "title"):
            if hasattr(w, getter):
                try:
                    text = getattr(w, getter)()
                    break
                except Exception:
                    pass
        if text is None and not w.metaObject().className().startswith(("Qmaya", "Qadsk", "QLine", "QAbstract", "QSpin", "QCombo", "QCheck")):
            continue
        out.append({"qt_class": w.metaObject().className(), "name": w.objectName(), "text": text if isinstance(text, str) else None, "rect": api._rect(w)})
    return out


def channelbox_deep(api, cmds) -> dict:
    """Needs the Channel Box tab showing (the Attribute Editor shares its column). Rows of the channel box, by Qt and by Maya's own query."""
    from PySide6 import QtWidgets
    w = api.widget("mainChannelBox")
    out = {"visible": bool(w is not None and w.isVisible()), "rect": api.control_rect("mainChannelBox"), "selected": cmds.ls(selection=True)}
    if w is None:
        return out
    out["maya_names"] = {"main": cmds.channelBox("mainChannelBox", q=True, mainObjectList=True), "shape": cmds.channelBox("mainChannelBox", q=True, shapeObjectList=True)}
    out["views"] = [view_rows(api, v) for v in w.findChildren(QtWidgets.QAbstractItemView)]
    out["big"] = big_widgets(api, w, 400)
    out["widget_is_view"] = w.inherits("QAbstractItemView")
    out["a11y"] = a11y(api, w, 3, 120)
    return out


def outliner_deep(api, cmds) -> dict:
    out = {}
    for p in cmds.getPanel(type="outlinerPanel") or []:
        w = api.widget(p)
        if w is None:
            continue
        out[p] = {"a11y": a11y(api, w, 4, 150), "rect": api.control_rect(p), "big": big_widgets(api, w, 800), "views": [view_rows(api, v) for v in w.findChildren(__import__("PySide6.QtWidgets", fromlist=["x"]).QAbstractItemView)],
                  "maya": {"editor": cmds.outlinerPanel(p, q=True, outlinerEditor=True)}}
        try:
            out[p]["maya"]["nodes"] = cmds.outlinerEditor(out[p]["maya"]["editor"], q=True, selectionConnection=True)
        except Exception as e:
            out[p]["maya"]["error"] = str(e)[:80]
    return out


def attribute_editor_deep(api, cmds) -> dict:
    from maya import mel
    cmds.select("surveyCube")
    mel.eval("openAEWindow")
    for _ in range(5):
        __import__("PySide6.QtWidgets", fromlist=["x"]).QApplication.processEvents()
    w = api.widget("AttributeEditor")
    out = {"rect": api.control_rect("AttributeEditor")}
    if w is not None:
        out["a11y"] = [a for a in a11y(api, w, 9, 900) if a["rect"]["w"] > 0 and (a["name"] or a["value"])]
        out["texts"] = text_widgets(api, w, 250)
        out["big"] = big_widgets(api, w, 1500, 30)
    out["maya_ctrls"] = [c for c in (cmds.lsUI(controls=True, long=True) or []) if "AEStackLayout" in c or "AttrFld" in c or "attrControlGrp" in c][:40]
    return out


def viewport_deep(api, cmds) -> dict:
    """worldToView against the 3D widget's own screen rectangle, for three objects at different places (the earlier read projected two objects at the same point to different pixels)."""
    from maya import OpenMaya as om1
    from maya import OpenMayaUI as omui
    from shiboken6 import wrapInstance
    from PySide6 import QtWidgets
    for n, pos in (("surveyA", (3, 0, 0)), ("surveyB", (0, 2, 0)), ("surveyC", (0, 0, -3))):
        if not cmds.objExists(n):
            cmds.spaceLocator(name=n)
            cmds.xform(n, ws=True, translation=pos)
    view = omui.M3dView.active3dView()
    widget = wrapInstance(int(view.widget()), QtWidgets.QWidget)
    k = widget.devicePixelRatioF()
    origin = widget.mapToGlobal(widget.rect().topLeft())
    out = {"widget": {"class": widget.metaObject().className(), "rect": api._rect(widget)}, "port": [view.portWidth(), view.portHeight()], "objects": {}}
    for n in ("surveyCube", "surveyA", "surveyB", "surveyC"):
        piv = cmds.xform(n, q=True, ws=True, rotatePivot=True)
        x, y = om1.MScriptUtil(), om1.MScriptUtil()
        x.createFromInt(0)
        y.createFromInt(0)
        xp, yp = x.asShortPtr(), y.asShortPtr()
        inside = view.worldToView(om1.MPoint(piv[0], piv[1], piv[2]), xp, yp)
        vx, vy = om1.MScriptUtil.getShort(xp), om1.MScriptUtil.getShort(yp)
        out["objects"][n] = {"pivot": piv, "view_xy": [vx, vy], "inside": bool(inside),
                             "screen_xy": [round(origin.x() * k + vx), round(origin.y() * k + (view.portHeight() - vy))]}   # worldToView counts y from the BOTTOM of the port
    return out


def open_menu_deep(api, cmds) -> dict:
    """An open menu is a top-level QMenu: pop one up (the survey does; the probe never would), read it as a learner's probe would, close it."""
    from PySide6 import QtCore, QtWidgets
    bar = max((b for b in api.main.findChildren(QtWidgets.QMenuBar) if b.isVisible()), key=lambda b: b.width())
    act = next(a for a in bar.actions() if a.text().replace("&", "") == "Create")
    r = bar.actionGeometry(act)
    bar.setActiveAction(act)                                         # opens the menu the way hovering it does
    for _ in range(8):
        QtWidgets.QApplication.processEvents()
    opened = []
    for w in QtWidgets.QApplication.topLevelWidgets():
        try:
            is_menu = w.isVisible() and isinstance(w, QtWidgets.QMenu)
        except RuntimeError:                                         # a top-level whose C++ side is already gone
            continue
        if is_menu:
            acts = []
            for a in w.actions()[:60]:
                g = w.actionGeometry(a)
                p, k = w.mapToGlobal(g.topLeft()), w.devicePixelRatioF()
                acts.append({"text": a.text().replace("&", ""), "separator": a.isSeparator(), "submenu": a.menu() is not None,
                             "rect": {"x": round(p.x() * k), "y": round(p.y() * k), "w": round(g.width() * k), "h": round(g.height() * k)}})
            opened.append({"title": w.title(), "rect": api._rect(w), "actions": acts})
    bar.setActiveAction(None)
    for _ in range(3):
        QtWidgets.QApplication.processEvents()
    return {"open_menus": opened}



def run(out_path: str = OUT, sections: tuple = ("menus", "shelves", "panels", "viewport", "dialogs", "channelbox", "outliner", "attribute_editor", "viewport2", "open_menu")) -> str:
    from maya import cmds
    import maya_probe
    api = maya_probe.QtApi()
    if not hasattr(api, "_rect_of"):                                  # a small helper the survey needs: a QRect inside a widget -> screen pixels
        def _rect_of(bar, r):
            p, k = bar.mapToGlobal(r.topLeft()), bar.devicePixelRatioF()
            return {"x": round(p.x() * k), "y": round(p.y() * k), "w": round(r.width() * k), "h": round(r.height() * k)}
        api._rect_of = _rect_of
    report: dict = {"maya": cmds.about(version=True), "api": cmds.about(apiVersion=True), "python": sys.version.split()[0], "window": api.main_rect(),
                    "dpr": api.main.devicePixelRatioF(), "layout": cmds.workspaceLayoutManager(q=True, current=True) if hasattr(cmds, "workspaceLayoutManager") else None}
    for name, fn in (("menus", menus), ("shelves", shelves), ("panels", panels), ("viewport", viewport), ("dialogs", popups_and_dialogs), ("channelbox", channelbox_deep), ("outliner", outliner_deep), ("attribute_editor", attribute_editor_deep), ("viewport2", viewport_deep), ("open_menu", open_menu_deep)):
        if name not in sections:
            continue
        _section(report, name, lambda fn=fn: fn(api, cmds))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)
    return out_path


if __name__ == "__main__":
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/")
    d = os.path.dirname(OUT)
    os.makedirs(d, exist_ok=True)
    py = os.path.join(d, "gw_survey_start.py")
    with open(py, "w", encoding="ascii") as f:
        f.write(f'import sys\nsys.path.insert(0, "{root}/scripts")\nsys.path.insert(0, "{root}/vision/probes")\nsys.path.insert(0, "{root}")\nimport maya.utils\n'
                f'def go():\n    import maya_ui_survey\n    maya_ui_survey.run()\nmaya.utils.executeDeferred(go)\n')
    mel = os.path.join(d, "gw_survey_start.mel")
    with open(mel, "w", encoding="ascii") as f:
        f.write('evalDeferred("python(\\"exec(open(r\'' + py.replace("\\", "/") + '\').read())\\")");')
    exe = r"C:\Program Files\Autodesk\Maya2027\bin\maya.exe"
    if os.path.exists(OUT):
        os.remove(OUT)
    subprocess.Popen([exe, "-script", mel.replace("\\", "/")])
    print("Maya is starting (1-2 minutes); the report goes to", OUT)
