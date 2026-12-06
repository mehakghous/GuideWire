"""Part D: an object behind another object is pointed at where it is, with the blocker named; anything the probe could not test is never called hidden."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from ingestion import targets_maya as tm
from shared.step_record import Action
from vision.grounders import GroundContext, ground_target
from vision.mayaui import MayaUi
from vision.verify import gate

sys.path.insert(0, str(Path(__file__).parents[1] / "vision" / "probes"))
import maya_probe  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "vision"
VIEW = {"x": 316, "y": 196, "w": 563, "h": 402}


def ground(occlusion):
    d = json.loads((FIX / "maya_2027_state.json").read_text(encoding="utf-8"))
    node = {"pivot": [597, 397], "inside": True, "box": {"x": 577, "y": 372, "w": 44, "h": 50}}
    if occlusion is not None:
        node["occlusion"] = occlusion
    d["scene"] = {"viewport": VIEW, "nodes": {"inner1": node}}
    t = tm.resolve_action(Action(verb="select", ui_element="inner1"))
    return ground_target(GroundContext(None, None, None, None, [], None, None, None, 0, True, MayaUi.parse(d)), t)


def test_a_blocked_node_is_shown_where_it_is_and_the_blocker_is_named():
    g = ground({"state": "blocked", "by": ["outerShell"]})
    assert g.state == "container_hidden" and (g.rect.x, g.rect.w) == (577, 44) and "behind outerShell" in g.note and gate(g).ok


def test_clear_unknown_or_untested_nodes_are_never_called_hidden():
    for occ in ({"state": "clear", "by": []}, {"state": "unknown", "why": "wireframe"}, {"state": "blocked", "by": []}, None):
        g = ground(occ)
        assert g.state == "visible" and "behind" not in g.note, occ


class FakeCmds:
    def __init__(self, **q):
        self.q = dict(q, activeView=True)

    def getPanel(self, visiblePanels=False, typeOf=None):
        return ["modelPanel4"] if visiblePanels else "modelPanel"

    def modelEditor(self, panel, q=True, **flag):
        return self.q.get(next(iter(flag)), False)

    def nodeType(self, n):
        return "transform"

    def listRelatives(self, *a, **k):
        return []


def test_wireframe_or_xray_display_is_unknown_because_everything_shows_through():
    api = maya_probe.QtApi.__new__(maya_probe.QtApi)
    for flags in ({"displayAppearance": "wireframe"}, {"xray": True}):
        r = api.occlusion(FakeCmds(**flags), None, "|ball", [0] * 6)
        assert r["state"] == "unknown" and "through" in r["why"]
    assert api.occlusion(FakeCmds(displayAppearance="smoothShaded"), None, "|ball", [0] * 6)["state"] == "unknown"     # (no Maya here: an error is "unknown", never "blocked")


def test_a_slow_panel_read_waits_ten_times_as_long_before_the_next_one(monkeypatch):
    """Maya's main thread is the user's: the panels are never read more than about a tenth of the time, however big the scene."""
    from test_vision_maya import _FakeApi, _fake_cmds
    reads = []
    api = _FakeApi()
    api.channel_box = lambda: reads.append(1) or []
    cmds = _fake_cmds()
    clock = [100.0]
    monkeypatch.setattr("time.monotonic", lambda: clock[0])
    maya_probe._PANELS_CACHE.update(t=0.0, v=None, cost=0.0)
    maya_probe.interface_snapshot(api, cmds)
    maya_probe._PANELS_CACHE["cost"] = 0.5                       # as if that read had taken half a second
    clock[0] += 3
    maya_probe.interface_snapshot(api, cmds)
    assert len(reads) == 1                                      # 3 s < 10 x 0.5 s: the cached panels are served
    clock[0] += 3
    maya_probe.interface_snapshot(api, cmds)
    assert len(reads) == 2
