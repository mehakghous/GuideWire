"""Part C of docs/maya_highlights_plan.md: an object of the scene pointed at in the 3D view from Maya's own projection (probe `scene` block)."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from ingestion import targets_maya as tm
from shared.step_record import Action
from vision.grounders import GroundContext, ground_target
from vision.mayaui import MayaUi
from vision.verify import gate

FIX = Path(__file__).parent / "fixtures" / "vision"
VIEW = {"x": 316, "y": 196, "w": 563, "h": 402}                      # the 3D port of the real Maya read


@pytest.fixture()
def state():
    d = json.loads((FIX / "maya_2027_state.json").read_text(encoding="utf-8"))
    d["scene"] = {"viewport": VIEW, "nodes": {
        "surveyCube": {"pivot": [597, 397], "inside": True, "box": {"x": 577, "y": 372, "w": 44, "h": 50}},          # a cube: its projected box
        "joint1": {"pivot": [597, 397], "inside": True, "box": None},                                              # a joint has no size: a square at the pivot
        "farAway": {"pivot": [2400, 500], "inside": False, "box": None},
        "twin1": {"ambiguous": True}}}
    return d


def ground(state, text, verb="select"):
    t = tm.resolve_action(Action(verb=verb, ui_element=text))
    assert t is not None and t.kind == "node", text
    return ground_target(GroundContext(None, None, None, None, [], None, None, None, 0, True, MayaUi.parse(state)), t)


def test_names_that_read_as_names_resolve_and_plain_words_do_not():
    assert tm.resolve_action(Action(verb="select", ui_element="joint1")).kind == "node"
    assert tm.resolve_action(Action(verb="select", ui_element="Viewport > leftThigh")).label == "leftThigh"
    assert tm.resolve_action(Action(verb="select", ui_element="L_arm")).kind == "node"
    for words in ("Mesh", "hip", "Viewport > Mesh", "Outliner > joint1", "Rename Character"):
        t = tm.resolve_action(Action(verb="select", ui_element=words))
        assert t is None or t.kind != "node", words


def test_a_node_with_a_size_gets_its_projected_box_and_one_without_gets_a_small_square(state):
    cube = ground(state, "surveyCube")
    assert cube.state == "visible" and (cube.rect.x, cube.rect.y, cube.rect.w, cube.rect.h) == (577, 372, 44, 50) and gate(cube).ok
    joint = ground(state, "joint1")
    assert (joint.rect.w, joint.rect.h) == (28, 28) and (joint.rect.x + 14, joint.rect.y + 14) == (597, 397) and gate(joint).ok


def test_a_missing_ambiguous_or_out_of_view_node_is_never_boxed_as_found(state):
    missing = ground(state, "leftKnee")
    assert missing.state == "not_found" and "not" not in missing.note[:1] and not gate(missing).ok
    assert ground(state, "twin1").state == "ambiguous" and not gate(ground(state, "twin1")).ok
    far = ground(state, "farAway")
    assert far.state == "container_hidden" and far.rect.w == VIEW["w"] and "press F" in far.note        # the view, not a guess at the node


def test_the_bridge_asks_the_probe_for_the_nodes_a_step_points_at():
    from app.vision_bridge import scene_nodes_of
    from shared.step_record import Step, TargetRef
    a = Action(verb="select", ui_element="joint1", target=TargetRef(kind="node", label="joint1", id="joint1"))
    b = Action(verb="click", ui_element="Create > Polygon Primitives > Cube")
    assert scene_nodes_of(Step(id="s", order=1, goal="g", actions=[a, b])) == ["joint1"]


def test_the_probe_projects_only_node_names_that_exist_and_never_the_dotted_attributes():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "vision" / "probes"))      # the probe imports its sibling probe_core the way Maya does
    import maya_probe
    asked = []

    class Api:
        def project_nodes(self, cmds, names):
            asked.append(names)
            return {"viewport": VIEW, "nodes": {n: {"pivot": [1, 2], "inside": True, "box": None} for n in names}}
    cmds = NS(ls=lambda *a, **k: [], objExists=lambda n: n != "ghost1", currentCtx=lambda: "selectSuperContext", getAttr=lambda p: 0)
    out = maya_probe.gather(cmds, attributes=["joint1", "joint1.tx", "ghost1"], api=Api())
    assert asked == [["joint1"]] and list(out["scene"]["nodes"]) == ["joint1"]                      # ghost1 does not exist; joint1.tx is an attribute, not a node
    assert "scene" not in maya_probe.gather(cmds, attributes=["joint1.tx"], api=Api())
