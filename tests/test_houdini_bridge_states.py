"""What the session says for Houdini when the probe is not answering: the reason, never a guess from the pixels."""
from __future__ import annotations

from types import SimpleNamespace

from app.vision_bridge import VisionBridge
from shared.step_record import Action, Step
from vision import houdini_connect as hc


class _Service:
    def __init__(self, ctx):
        self.ctx = ctx

    def look(self, *a, **k):
        return {}, self.ctx

    def reset(self):
        pass


def _step():
    return Step(id="s01", order=1, goal="Select the Pack Folder node", actions=[Action(verb="select", ui_element="Pack Folder")])


def _look(monkeypatch, ctx, status):
    monkeypatch.setattr(hc, "status", lambda **kw: status)
    bridge = VisionBridge(lambda app: _Service(ctx), window_finder=lambda app: (0, 0, 800, 600))
    return bridge.look(_step(), "houdini")


def test_not_connected_offers_connect(monkeypatch):
    look = _look(monkeypatch, SimpleNamespace(houdini=None), hc.Status(hc.NOT_CONNECTED, "Press Connect Houdini.", True, False))
    assert look.problem == "Press Connect Houdini." and look.problem_state == "not_connected" and look.rect is None


def test_installed_but_not_running_does_not_offer_connect_again(monkeypatch):
    look = _look(monkeypatch, SimpleNamespace(houdini=None), hc.Status(hc.RESTART, "Start Houdini.", False, True))
    assert look.problem_state == "connecting"


def test_blender_only_message_is_not_used_for_houdini(monkeypatch):
    look = _look(monkeypatch, None, hc.Status(hc.LIVE, "", False, True))
    assert "Blender only" not in (look.problem or "") and look.problem_state == "no_window" and "Open Houdini in front" in look.problem
