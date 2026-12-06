"""Part A of docs/maya_highlights_plan.md: what a Maya step's words mean (ingestion/targets_maya.py, from the catalogue dumped out of a real Maya 2027.2), pointing at a shelf tab, a shelf button or a menu
that is in another menu set (vision/grounders.py), and Connect Maya (vision/maya_connect.py)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from shared.step_record import Action, StepList
from ingestion import targets_maya as tm
from vision.grounders import GroundContext, ground_target
from vision.mayaui import MayaUi

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures" / "vision"


def target(text: str, verb: str = "click"):
    return tm.resolve_action(Action(verb=verb, ui_element=text))


def test_a_menu_path_resolves_to_maya_s_own_names_and_the_menu_sets_that_have_it():
    t = target("Skeleton > Mirror Joints")
    assert t.kind == "menu" and t.path == ["Skeleton", "Mirror Joints"] and t.candidates == ["riggingMenuSet"]
    assert target("Create > Polygon Primitives > Cube").candidates == []                       # in every menu set: nothing to switch
    assert target("Skeleton > IK Handle Tool").path == ["Skeleton", "Create IK Handle"]        # a tutorial's name for Maya's "Create IK Handle"


def test_shelf_tabs_and_buttons_resolve_and_a_wrong_tab_is_marked_less_sure():
    assert target("Rigging Shelf Tab").path == ["Shelf", "Rigging"]
    assert target("UV Editing shelf").tab == "UVEditing" and target("Poly Modeling shelf tab").tab == "Polygons"       # the tab bar's word and Maya's own name
    b = target("Rigging > Create Joints")
    assert b.path == ["Shelf", "Rigging", "Create Joints"] and b.confidence == 1.0
    wrong = target("Animation > Joint Tool")                                                    # the tutorial said Animation, the button is on Rigging
    assert wrong.tab == "Rigging" and wrong.confidence < 1.0


def test_things_that_are_not_in_mayas_lists_are_never_guessed():
    t = target("Mirror Joint Options > Mirror")
    assert t.kind == "parm" and t.panel == "Mirror Joint Options"                              # the window's own button, never the Polygons shelf's "Mirror"
    assert target("Viewport > Right Wrist Control Effector") is None and target("Skeleton > Flatten the horizon") is None and target("Outliner > LeftUpLeg Guide") is None
    assert target("Skeleton > Mirror Joints", verb="press_keys") is None


def test_every_alias_names_something_maya_really_has():
    menus = {n for m in tm._menu_items().values() for n in m}
    titles = set(tm._shelf()[1])
    for said, real in tm.ALIASES.items():
        assert real in titles or any(k.endswith(real) for k in menus), (said, real)


def test_the_demo_tutorials_resolve_what_maya_can_be_asked_about():
    got = []
    for f in sorted((ROOT / "demo" / "data").glob("maya_*.json")):
        for s in tm.resolve_steps(StepList.model_validate(json.loads(f.read_text(encoding="utf-8"))).steps):
            got += [a.target.path for a in s.actions if a.target]
    assert len(got) == 39                                                                          # of 53 phrases: menus, shelf, Channel Box rows, option-window and Quick Rig controls, the Outliner pane, objects by name
    assert ["Skeleton", "Mirror Joints"] in got and ["Shelf", "Rigging", "Quick Rig"] in got and ["Mirror Joint Options", "Search For"] in got


# ---------------------------------------------------------------------------------- pointing
@pytest.fixture()
def state():
    d = json.loads((FIX / "maya_2027_state.json").read_text(encoding="utf-8"))
    ui = d["interface"]
    ui["shelf"]["tabs"] = [{"label": "Poly Modeling", "name": "Polygons", "selected": True, "rect": {"x": 300, "y": 120, "w": 80, "h": 20}}, {"label": "Rigging", "name": "Rigging", "selected": False, "rect": {"x": 390, "y": 120, "w": 70, "h": 20}}]
    return d


def ctx_of(state) -> GroundContext:
    return GroundContext(None, None, None, None, [], None, None, None, 0, True, MayaUi.parse(state))


def test_a_menu_from_another_menu_set_points_at_the_menu_set_dropdown(state):
    g = ground_target(ctx_of(state), tm.resolve_action(Action(verb="open_menu", ui_element="Skeleton > Mirror Joints")))
    assert g.state == "wrong_context" and g.rect is not None and "Rigging" in g.note and "Switch the menu set" in g.note


def test_a_shelf_tab_is_pointed_at_and_a_button_on_another_tab_points_at_its_tab(state):
    c = ctx_of(state)
    tab = ground_target(c, target("Rigging Shelf Tab"))
    assert tab.state == "visible" and (tab.rect.x, tab.rect.w) == (390, 70) and "Click the Rigging shelf tab" in tab.note
    btn = ground_target(c, target("Rigging > Create Joints"))
    assert btn.state == "wrong_context" and btn.rect.x == 390 and "Open the Rigging shelf tab first" in btn.note
    here = ground_target(c, target("Polygons > Polygon Cube"))
    assert here.state == "visible" and here.matched == "Polygon Cube" and here.confidence >= 0.75


def test_a_button_the_tutorial_put_on_another_tab_is_words_only(state):
    from vision.verify import gate
    s = copy.deepcopy(state)
    s["interface"]["shelf"]["tab"] = "Rigging"
    s["interface"]["shelf"]["buttons"][0]["annotation"] = "Create Joints: Click to place joint"
    g = ground_target(ctx_of(s), target("Animation > Joint Tool"))
    assert g.state == "visible" and not gate(g).ok


# ---------------------------------------------------------------------------------- Connect Maya
def test_connect_writes_one_module_file_and_disconnect_removes_it(tmp_path, monkeypatch):
    from vision import maya_connect as mc
    monkeypatch.setattr("vision.probe_client.read_probe", lambda **k: None)
    monkeypatch.setattr("vision.probe_client.probe_info", lambda app: None)
    assert mc.status(tmp_path).state == mc.NOT_CONNECTED and mc.status(tmp_path).can_connect
    p = mc.connect(tmp_path)
    assert p == tmp_path / "modules" / "guidewire.mod" and p.read_text().startswith("+ GuideWire 1.0 ") and "GUIDEWIRE_ROOT = " in p.read_text()
    assert (ROOT / "vision" / "maya_pkg" / "scripts" / "userSetup.py").exists()
    monkeypatch.setattr(mc, "installed", lambda base=None: True)
    assert mc.status(tmp_path).state == mc.RESTART
    monkeypatch.setattr("vision.probe_client.read_probe", lambda **k: {"x": 1})
    assert mc.status(tmp_path).state == mc.LIVE
    assert mc.disconnect(tmp_path) and not p.exists() and not mc.disconnect(tmp_path)


def test_the_probe_never_changes_the_scene():
    """The shipped probe only reads: no Maya command that creates, sets, deletes or runs anything on the user's behalf."""
    import re
    src = (ROOT / "vision" / "probes" / "maya_probe.py").read_text(encoding="utf-8")
    assert not re.search(r"cmds\.(setAttr|delete|select|file|createNode|parent|rename|setToolTo)\(|mel\.eval", src)


def test_quick_rig_controls_resolve_to_the_open_window_with_the_names_maya_carries():
    from shared.step_record import Action
    from ingestion.targets_maya import resolve_action
    add = resolve_action(Action(verb="click", ui_element="Quick Rig > Add Character Button"))
    assert (add.kind, add.panel, add.prop) == ("parm", "Quick Rig", "Create a new character")          # Maya's button carries its tooltip as its name
    mode = resolve_action(Action(verb="click", ui_element="Quick Rig > Step-by-Step Radio Button"))
    assert (mode.panel, mode.prop) == ("Quick Rig", "Step-by-Step")                                      # "Radio Button" is the tutorial's word, not Maya's


def test_quick_rig_sections_pick_the_right_create_update_and_use_mayas_names():
    from shared.grounding import Rect
    from shared.step_record import Action
    from ingestion.targets_maya import resolve_action
    from vision.mayaui import MayaUi
    guides = resolve_action(Action(verb="click", ui_element="Quick Rig > 2) Guides > Create / Update"))
    skel = resolve_action(Action(verb="click", ui_element="Quick Rig > 4) Skeleton and Control Rig > Create / Update"))
    assert (guides.prop, guides.id, skel.id) == ("Create / Update", "2", "4")
    assert resolve_action(Action(verb="click", ui_element="Quick Rig > 1) Geometry > Add Selected Geometry (+)")).prop == "Add selected meshes"
    assert resolve_action(Action(verb="click", ui_element="Quick Rig > 5) Binding > Settings Dropdown")).prop == "Binding Method"
    btn = lambda y: {"name": "Create / Update", "rect": {"x": 586, "y": y, "w": 253, "h": 25}}
    ui = MayaUi.parse({"interface": {"window": {"x": 0, "y": 0, "w": 1366, "h": 728}, "panels": {"dialogs": [{"title": "Quick Rig", "rect": {"x": 556, "y": 45, "w": 350, "h": 610}, "controls": [], "buttons": [btn(556), btn(350), btn(642)]}]}}})
    assert ui.dialog_button("Quick Rig", "Create / Update") is None                                   # three of them and no section: not a clear target
    assert [ui.dialog_button("Quick Rig", "Create / Update", n).rect.y for n in ("2", "4", "5")] == [350, 556, 642]
