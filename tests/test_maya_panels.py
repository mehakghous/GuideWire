"""Part B of docs/maya_highlights_plan.md: Channel Box rows, Attribute Editor frames, open option windows and open menus, from the rectangles Maya itself reports (shapes taken from a real Maya 2027.2 read)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from ingestion import targets_maya as tm
from shared.step_record import Action
from vision.grounders import GroundContext, ground_target
from vision.mayaui import MayaUi
from vision.verify import gate

FIX = Path(__file__).parent / "fixtures" / "vision"


def R(x, y, w, h):
    return {"x": x, "y": y, "w": w, "h": h}


PANELS = {
    "channel_box": {"node": "surveyCube", "rect": R(1093, 200, 248, 172), "rows": [
        {"label": "Translate X", "rect": R(1093, 216, 160, 15), "value": "0", "value_rect": R(1254, 216, 74, 15)},
        {"label": "Rotate Y", "rect": R(1093, 280, 160, 15), "value": "0", "value_rect": R(1254, 280, 74, 15)}]},
    "attribute_editor": {"rect": R(887, 153, 460, 447), "rows": [{"label": "Tessellation Attributes", "kind": "frameLayout", "name": "frameLayout46", "rect": R(897, 307, 428, 24)},
                                                                  {"label": "Focus", "kind": "button", "name": "AEfocusButton", "rect": R(1241, 227, 70, 20)}]},
    "dialogs": [{"title": "Mirror Joint Options", "rect": R(455, 273, 546, 350), "controls": [
        {"label": "Search for:", "kind": "text", "rects": [R(633, 300, 80, 21)], "label_rect": R(466, 303, 160, 15)},
        {"label": "Replace with:", "kind": "text", "rects": [R(633, 323, 80, 21)], "label_rect": R(466, 326, 160, 15)}], "buttons": [{"name": "Mirror", "rect": R(460, 590, 120, 26)}]}],
    "open_menus": [{"title": "Skeleton", "rect": R(359, 51, 292, 300), "items": [{"text": "Mirror Joints", "submenu": False, "rect": R(360, 120, 290, 20)}, {"text": "Joint Labelling", "submenu": True, "rect": R(360, 160, 290, 20)}]}],
}


@pytest.fixture()
def state():
    d = json.loads((FIX / "maya_2027_state.json").read_text(encoding="utf-8"))
    d["interface"]["panels"] = copy.deepcopy(PANELS)
    return d


def ground(state, text, verb="click"):
    t = tm.resolve_action(Action(verb=verb, ui_element=text))
    assert t is not None, text
    return ground_target(GroundContext(None, None, None, None, [], None, None, None, 0, True, MayaUi.parse(state)), t)


def test_a_channel_box_row_points_at_its_value_cell(state):
    g = ground(state, "Channel Box > Translate X", "set_value")
    assert g.state == "visible" and (g.rect.x, g.rect.y, g.rect.w) == (1254, 216, 74) and gate(g).ok


def test_a_channel_box_row_that_is_not_there_or_a_hidden_channel_box_is_words(state):
    assert ground(state, "Channel Box > Name").state == "not_found"
    del state["interface"]["panels"]["channel_box"]
    g = ground(state, "Channel Box > Translate X")
    assert g.state == "words_only" and "right-hand column" in g.note and not gate(g).ok


def test_an_open_option_window_points_at_the_field_and_a_closed_one_says_to_open_it(state):
    g = ground(state, "Mirror Joint Options > Search For", "set_value")
    assert g.state == "visible" and (g.rect.x, g.rect.y) == (633, 300)                          # the input, not the label; "Search for:" matches "Search For"
    assert ground(state, "Mirror Joint Options > Mirror").rect.x == 460                          # a button of the window
    assert ground(state, "Mirror Joint Options > Nothing here").state == "not_found"
    del state["interface"]["panels"]["dialogs"]
    g = ground(state, "Mirror Joint Options > Search For")
    assert g.state == "not_open" and "Open Mirror Joint Options first" in g.note


def test_attribute_editor_frames_and_panes(state):
    assert ground(state, "Attribute Editor > Tessellation Attributes").rect.y == 307
    assert ground(state, "Attribute Editor > Focus").state == "visible"
    out = ground(state, "Attribute Editor > Nothing")
    assert out.state == "not_found"
    pane = ground(state, "Outliner")
    assert pane.state == "container_hidden" and pane.rect is not None and gate(pane).ok          # a region to act in, drawn as a region hint
    assert ground(state, "Channel Box").rect.x == state["interface"]["regions"]["channelbox"]["x"]      # the form Maya names ChannelBoxForm


def test_an_open_menu_is_read_from_mayas_own_rows_and_the_deepest_open_menu_wins(state):
    g = ground(state, "Skeleton > Mirror Joints")
    assert g.state == "visible" and g.complete and g.rect.y == 120 and g.confidence >= 0.95
    sub = ground(state, "Skeleton > Joint Labelling > Add Joint Labels")
    assert sub.state == "visible" and not sub.complete and sub.rect.y == 160 and sub.matched == "Joint Labelling"


def test_a_stale_snapshot_gives_no_panels(state):
    from shared.grounding import Rect
    ui = MayaUi.parse(state)
    assert not ui.valid_for(Rect(0, 0, 100, 100))                                                  # a moved window refuses the whole model, panels included (vision/service.py)
