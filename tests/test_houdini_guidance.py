"""Houdini guidance without Houdini: the resolver (step words -> node, parm, pane), the three Houdini grounders behind the real gate, the guide moving through a create-select-set step, and the
bridge drawing a box. The snapshot uses the numbers measured in a real Houdini 22.0.466 window (docs/houdini_grounding.md)."""
from __future__ import annotations

import pytest

from app import step_state as ss
from app import vision_bridge as vb
from ingestion import targets_houdini as th
from shared.grounding import CaptureGeometry, Rect
from shared.step_record import Action, HowTo, StatePredicate, Step, TargetRef
from vision import grounders as g
from vision.ocr import Word
from vision.verify import gate

pytestmark = pytest.mark.skipif(not th._types()[0], reason="knowledge/app_vocab/houdini.json is missing")

SNAP = {"v": 1, "dpr": 1.0,
        "panes": [{"type": "SceneViewer", "rect": [33, 197, 865, 433], "state": "sopview"}, {"type": "Parm", "rect": [932, 165, 433, 201]},
                  {"type": "NetworkEditor", "rect": [932, 395, 433, 235]}],
        "network": {"path": "/obj/gw_test", "rect": [932, 395, 433, 235],
                    "nodes": [{"name": "skeleton1", "type": "kinefx::skeleton", "label": "Skeleton", "rect": [1110, 445, 87, 22], "selected": False},
                              {"name": "packfolder1", "type": "packfolder", "label": "Pack Folder", "rect": [1110, 532, 87, 21], "selected": True}]},
        "parm": {"node": "/obj/gw_test/packfolder1", "type": "packfolder", "label": "Pack Folder", "rect": [932, 165, 433, 201],
                 "labels": ["Parent Folder", "Replace Method", "Pack Output", "Only Pack Unpacked", "Ignore Empty Inputs", "Reload Names", "Names", "Use Input #", "Name", "Type"]},
        "viewer": {"state": "sopview", "rect": [33, 197, 865, 433]}}
# words as Windows OCR read them in the real capture (frame = window at 0,0, so frame pixels = screen pixels)
WORDS = [Word("Parent", Rect(1005, 207, 40, 14), 1), Word("Folder", Rect(1048, 207, 40, 14), 1), Word("Replace", Rect(992, 232, 50, 14), 2), Word("Method", Rect(1045, 232, 30, 14), 2),
         Word("Pack", Rect(1107, 254, 30, 14), 3), Word("Output", Rect(1140, 254, 40, 14), 3)]


def ctx(snap=SNAP, words=WORDS):
    return g.GroundContext(None, None, CaptureGeometry(Rect(0, 0, 1366, 728), 1366, 728), None, list(words), houdini=snap)


# ---- resolver
def test_resolver_turns_the_usual_houdini_actions_into_targets():
    a = th.resolve_action
    t = a(Action(verb="select", ui_element="packfolder1"))
    assert (t.kind, t.id, t.label, t.path) == ("node", "packfolder", "Pack Folder", ["packfolder1"])
    assert a(Action(verb="press_keys", keys=["Tab"])).id == "NetworkEditor" and a(Action(verb="press_keys", keys=["F"])).id == "SceneViewer"
    assert a(Action(verb="open_menu", ui_element="Network View > Tab Menu")).keys == ["Tab"]
    assert a(Action(verb="click", ui_element="Scene View")).id == "SceneViewer"
    node = TargetRef(kind="node", label="Pack Folder", id="packfolder")
    p = a(Action(verb="set_value", ui_element="Replace Method", value="Add and Replace"), node)
    assert (p.kind, p.prop, p.panel) == ("parm", "Replace Method", "Pack Folder")
    assert a(Action(verb="click", ui_element="+ Add Visualizer")) is None                       # nothing it can point at


def test_the_node_a_parameter_belongs_to_comes_from_the_step_or_is_carried_from_the_one_before():
    s1 = Step(id="s01", order=1, goal="Select the Pack Folder node", actions=[Action(verb="select", ui_element="packfolder1")])
    s2 = Step(id="s02", order=2, goal="Set the method", actions=[Action(verb="set_value", ui_element="Replace Method", value="Add and Replace")])
    r1, r2 = th.resolve_steps([s1, s2])
    assert r2.actions[0].target.panel == "Pack Folder"


# ---- grounders, through the real gate
def test_a_node_is_its_tile():
    gr = gate(g.ground_target(ctx(), TargetRef(kind="node", label="Pack Folder", id="packfolder", path=["packfolder1"])))
    assert gr.ok and gr.result.rect == Rect(1110, 532, 87, 21)


def test_a_node_out_of_view_or_twice_in_view_gets_no_box():
    assert not gate(g.ground_target(ctx(), TargetRef(kind="node", label="Rig Doctor", id="kinefx::rigdoctor"))).ok
    two = {**SNAP, "network": {**SNAP["network"], "nodes": [dict(n, label="Skeleton", selected=False) for n in SNAP["network"]["nodes"]]}}
    r = g.ground_target(ctx(two), TargetRef(kind="node", label="Skeleton"))
    assert r.state == g.AMBIGUOUS and not gate(r).ok


def test_tab_points_at_the_network_editor_as_a_region_with_the_key_in_words():
    r = gate(g.ground_target(ctx(), TargetRef(kind="pane", label="network editor", id="NetworkEditor", keys=["Tab"])))
    assert r.ok and r.result.rect == Rect(932, 395, 433, 235) and r.result.note == "Press Tab with the mouse over the network editor."


def test_a_parameter_is_its_row_in_the_parameter_pane():
    r = gate(g.ground_target(ctx(), TargetRef(kind="parm", label="Replace Method", prop="Replace Method", id="packfolder", panel="Pack Folder")))
    assert r.ok and r.result.rect.x == 992 and r.result.rect.y == 230 and r.result.rect.x + r.result.rect.w == 932 + 433 - 4


def test_a_parameter_of_another_node_first_points_at_that_node():
    shows_skeleton = {**SNAP, "parm": {**SNAP["parm"], "node": "/obj/gw_test/skeleton1", "label": "Skeleton", "type": "kinefx::skeleton"}}
    r = g.ground_target(ctx(shows_skeleton), TargetRef(kind="parm", label="Replace Method", prop="Replace Method", panel="Pack Folder"))
    assert r.state == g.WRONG and r.rect == Rect(1110, 532, 87, 21) and "Select the Pack Folder node first" in r.note


def test_a_label_the_node_does_not_have_or_that_is_not_read_never_gets_a_guessed_box():
    r = g.ground_target(ctx(), TargetRef(kind="parm", label="Target Pattern", prop="Target Pattern", panel="Pack Folder"))
    assert r.state == g.WORDS and r.rect is None
    r = gate(g.ground_target(ctx(words=[]), TargetRef(kind="parm", label="Reload Names", prop="Reload Names", panel="Pack Folder")))
    assert r.result.state == g.NOT_OPEN and r.result.rect is None and not r.ok and "scroll it or open the folder" in r.result.note       # words only: the whole pane is not a stand-in for the row
    twice = WORDS + [Word("Replace", Rect(992, 300, 50, 14), 9), Word("Method", Rect(1045, 300, 30, 14), 9)]
    assert not gate(g.ground_target(ctx(words=twice), TargetRef(kind="parm", label="Replace Method", prop="Replace Method", panel="Pack Folder"))).ok


def test_words_outside_the_parameter_pane_do_not_count():
    outside = [Word("Replace", Rect(100, 300, 50, 14), 1), Word("Method", Rect(153, 300, 30, 14), 1)]
    r = g.ground_target(ctx(words=outside), TargetRef(kind="parm", label="Replace Method", prop="Replace Method", panel="Pack Folder"))
    assert r.state == g.NOT_OPEN


# ---- the guide through one step: Tab (create), select, set
def _step():
    s = Step(id="s03", order=3, goal="Add a Pack Folder node and set its method",
             actions=[Action(verb="press_keys", keys=["Tab"]), Action(verb="select", ui_element="packfolder1"), Action(verb="set_value", ui_element="Replace Method", value="Add and Replace")],
             how_to=[HowTo(text="Press Tab in the network editor and add a Pack Folder.", support="shown", evidence="x")],
             expected_state=[StatePredicate(kind="node_exists", target="packfolder")])
    return th.resolve_steps([s])[0]


def _ground(c):
    return lambda ref: gate(g.ground_target(c, ref))


def test_the_guide_goes_tab_then_the_node_then_the_parameter():
    step = _step()
    empty = {"node_counts": {}, "nodes": []}
    none_selected = {**SNAP, "network": {**SNAP["network"], "nodes": [dict(n, selected=False) for n in SNAP["network"]["nodes"]]}}
    st = ss.assess(step, {**empty, "ui": none_selected}, _ground(ctx(none_selected)), empty)
    assert st.target.kind == "pane" and "Press Tab with the mouse over the network editor" in st.hint
    made = {"node_counts": {"packfolder": 1}, "nodes": ["packfolder"], "ui": none_selected}
    st = ss.assess(step, made, _ground(ctx(none_selected)), empty)
    assert st.target.kind == "node" and st.show_rect and st.grounded.rect == Rect(1110, 532, 87, 21)
    st = ss.assess(step, {**made, "ui": SNAP}, _ground(ctx()), empty)                              # packfolder1 now selected
    assert st.target.kind == "parm" and st.phase == "visible" and st.grounded.rect.y == 230


# ---- the bridge draws it
class HoudiniService:
    def __init__(self, observed, c):
        self.observed, self.c = observed, c

    def look(self, properties=None, attributes=None, keys=None):
        return dict(self.observed), self.c

    def reset(self):
        pass


def test_the_bridge_draws_the_node_box_from_the_houdini_snapshot(tmp_path):
    from app.db import Database
    from app.session_engine import SessionEngine
    from app.step_editor import StepEditor
    from shared.step_record import StepList
    db = Database(":memory:")
    uid = db.add_user("a@x.com", b"h")
    s = Step(id="s01", order=1, goal="Select the Pack Folder node", actions=[Action(verb="select", ui_element="packfolder1")])
    tid = StepEditor(StepList(source_type="manual", app="houdini", steps=[s]), title="t").save(db, uid)
    eng = SessionEngine.create(db, uid, tid)
    eng.start()
    none_selected = {**SNAP, "network": {**SNAP["network"], "nodes": [dict(n, selected=False) for n in SNAP["network"]["nodes"]]}}
    bridge = vb.VisionBridge(lambda app: HoudiniService({"node_counts": {}, "nodes": [], "ui": none_selected, "ui_rev": 1}, ctx(none_selected)),
                             window_finder=lambda app: (0, 0, 1366, 728))
    tick = bridge.tick(eng, "houdini")
    assert tick.rect == (1110, 532, 87, 21) and tick.phase == "visible"
    db.close()


# ---- what blocks pointing at all (Part A of docs/houdini_highlights_plan.md)
NODE = TargetRef(kind="node", label="Pack Folder", id="packfolder", path=["packfolder1"])
PARM = TargetRef(kind="parm", label="Replace Method", prop="Replace Method", id="packfolder", panel="Pack Folder")
PANE = TargetRef(kind="pane", label="network editor", id="NetworkEditor", keys=["Tab"])


def test_a_window_over_the_node_means_words_only_not_a_box_over_that_window():
    covered = dict(SNAP, covered_by=[(753, 479, 606, 242)])                 # Houdini's own Console, measured on 4 Dec 2026, over the lower right of the network editor
    r = gate(g.ground_target(ctx(covered), NODE))
    assert not r.ok and r.result.rect is None and "covers" in r.result.note
    assert gate(g.ground_target(ctx(dict(SNAP, covered_by=[(0, 0, 100, 100)])), NODE)).ok       # a window elsewhere does not matter


@pytest.mark.parametrize("ref", [NODE, PARM, PANE])
def test_the_start_here_window_stops_every_box_and_says_so(ref):
    r = gate(g.ground_target(ctx(dict(SNAP, start_here=True)), ref))
    assert not r.ok and r.result.rect is None and "Start Here" in r.result.note


# ---- the Tab menu (Part B): measured in Houdini 22.0.466 on 5 Dec 2026 after typing "Skeleton"
TAB_ROOT, TAB_RESULTS = (1010, 249, 148, 475), (1152, 270, 211, 122)
TAB_WORDS = [Word("Skeleton", Rect(1029, 277, 43, 8), 1),                                                                         # the text typed in the search field (first window)
             Word("Animation", Rect(1018, 301, 51, 8), 2),
             Word("Skeleton", Rect(1181, 277, 42, 8), 3),                                                                         # results window: whole rows
             Word("Skeleton", Rect(1181, 297, 42, 8), 4), Word("Blend", Rect(1227, 297, 28, 8), 4),
             Word("Skeleton", Rect(1181, 317, 42, 8), 5), Word("Mirror", Rect(1227, 317, 30, 8), 5)]
NO_SKELETON = dict(SNAP, network=dict(SNAP["network"], nodes=[SNAP["network"]["nodes"][1]]), popups=[TAB_ROOT, TAB_RESULTS])


def test_the_tab_menu_row_that_reads_exactly_the_node_is_boxed():
    r = gate(g.ground_target(ctx(NO_SKELETON, TAB_WORDS), TargetRef(kind="node", label="Skeleton", id="kinefx::skeleton")))
    assert r.ok and r.result.rect.y == 273 and r.result.rect.x == 1155 and "Tab menu" in r.result.note       # the "Skeleton" row of the results, not the search field and not "Skeleton Blend"
    b = gate(g.ground_target(ctx(NO_SKELETON, TAB_WORDS), TargetRef(kind="node", label="Skeleton Blend", id="kinefx::skeletonblend")))
    assert b.ok and b.result.rect.y == 293


def test_no_tab_menu_row_means_no_box_and_the_search_field_is_not_an_entry():
    ref = TargetRef(kind="node", label="Skeleton", id="kinefx::skeleton")
    only_root = dict(NO_SKELETON, popups=[TAB_ROOT])                                         # categories only (or the typed text): nothing to click yet
    r = gate(g.ground_target(ctx(only_root, TAB_WORDS), ref))
    assert not r.ok
    none = gate(g.ground_target(ctx(NO_SKELETON, [w for w in TAB_WORDS if w.rect.x < 1100]), ref))
    assert not none.ok


def test_a_parameter_on_another_tab_says_which_tab_and_draws_nothing():
    snap = dict(SNAP, parm=dict(SNAP["parm"], folders={"Reload Names": ["Settings", "Advanced"]}))
    r = gate(g.ground_target(ctx(snap, []), TargetRef(kind="parm", label="Reload Names", prop="Reload Names", id="packfolder", panel="Pack Folder")))
    assert not r.ok and r.result.rect is None and "Open the Settings > Advanced tab" in r.result.note


# ---- display conditions (Part C): the words are read on a frame that is not the screen's size; the box must still be in SCREEN pixels
def test_a_parameter_row_is_in_screen_pixels_when_the_frame_is_smaller():
    for k in (0.5, 1.0, 0.75):                                                           # frame scale (a downscaled capture)
        words = [Word(w.text, Rect(round(w.rect.x * k), round(w.rect.y * k), max(1, round(w.rect.w * k)), max(1, round(w.rect.h * k))), w.line) for w in WORDS]
        geo = CaptureGeometry(Rect(0, 0, 1366, 728), round(1366 * k), round(728 * k))
        c = g.GroundContext(None, None, geo, None, words, houdini=SNAP)
        r = gate(g.ground_target(c, PARM))
        assert r.ok and abs(r.result.rect.x - 992) <= 3 and abs(r.result.rect.y - 230) <= 4, (k, r.result.rect)           # the row of "Replace Method" at (992, 232) on the 1366x728 screen
