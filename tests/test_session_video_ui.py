"""The session screen shows honest times and the video follows the step (audit V-1, V-2). Needs Qt; the lean CI install skips it."""
import pytest

pytest.importorskip("PyQt6")                    # the lean CI install has no Qt

from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402

from app.db import Database  # noqa: E402
from app.step_editor import StepEditor  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402

SAMPLE = "shared/examples/blender_cube_extrude.json"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp):
    w = MainWindow(Database(":memory:"), sync=True)
    w.login.email.setText("a@x.com")
    w.login.password.setText("correct horse")
    w.login.name.setText("A")
    w.login.do_register()
    yield w
    w.close()
    w.db.close()


def _tutorial(win, times):
    ed = StepEditor.from_json_file(SAMPLE)
    for st, (a, b, flags) in zip(ed.steps.steps, times):
        st.video_start_s, st.video_end_s, st.flags = a, b, list(flags)
    tid = win.db.save_tutorial(win.user.id, "Cube", ed.steps, source_type="manual", source_url="https://www.youtube.com/watch?v=abcdefghijk")
    win.show_home()
    return tid


def test_the_session_shows_honest_times_and_never_seeks_to_a_doubtful_one(win):
    tid = _tutorial(win, [(10, 20, ()), (75, 90, ()), (None, None, ()), (100, 110, ["starts at 100s, before step 3 ends (130s)"])])
    opened = []
    win.session.open_url = opened.append
    win.open_session(tid)
    s = win.session
    s.start_button.click()
    assert "00:10-00:20" in s.video_button.text() and "In the video: 00:10-00:20" in s.detail.text()
    s.done_button.click()
    assert "01:15-01:30" in s.video_button.text()
    s.done_button.click()                                                # step 3 has no time at all
    assert "no reliable time" in s.video_button.text() and "In the video" not in s.detail.text()
    s.video_button.click()
    assert opened[-1] == "https://www.youtube.com/watch?v=abcdefghijk"        # from the start, not an invented moment
    s.done_button.click()                                                # step 4: its time is flagged
    assert "no reliable time" in s.video_button.text()
    s.video_button.click()
    assert "&t=" not in opened[-1]


def test_reading_another_step_points_the_video_at_that_step(win):
    tid = _tutorial(win, [(10, 20, ()), (75, 90, ()), (130, 140, ()), (200, 210, ())])
    opened = []
    win.session.open_url = opened.append
    win.open_session(tid)
    s = win.session
    s.start_button.click()
    s._view(3)
    assert "02:10" in s.video_button.text()
    s.video_button.click()
    assert opened[-1].endswith("&t=130s")


class FakePlayer(QWidget):
    """Stands in for the embedded player: records what the session asks of it."""
    def __init__(self, web=True):
        super().__init__()
        self.calls, self.showing_video = [], True

    def set_video(self, vid, url, start=0.0):
        self.calls.append(("set", vid, start))
        self.showing_video = vid is not None

    def seek(self, s):
        self.calls.append(("seek", s))


def test_the_embedded_video_follows_the_step_and_stops_when_leaving(win, monkeypatch):
    import app.ui.player as player_module
    monkeypatch.setattr(player_module, "VideoPlayer", FakePlayer)
    tid = _tutorial(win, [(10, 20, ()), (75, 90, ()), (None, None, ()), (200, 210, ())])
    win.open_session(tid)
    s = win.session
    s.start_button.click()
    s._player_probed(None)                                               # this computer passed the probe
    p = s.player
    assert isinstance(p, FakePlayer) and p.calls[0] == ("set", "abcdefghijk", 10.0) and s.video_tile.isVisibleTo(s)
    s.done_button.click()
    assert p.calls[-1] == ("seek", 75.0)
    s.done_button.click()                                                # no trustworthy time: the video stays where it is
    assert p.calls[-1] == ("seek", 75.0)
    s.back_button.click()
    assert p.calls[-1] == ("set", None, 0.0) or p.calls[-1][1] is None


def test_when_the_probe_fails_a_card_says_why_and_the_browser_button_remains(win):
    tid = _tutorial(win, [(10, 20, ())] * 4)
    win.open_session(tid)
    s = win.session
    s.start_button.click()
    s._player_probed("Qt WebEngine stops the program on this computer.")
    assert s.player is not None and not s.player.showing_video and s.video_tile.isVisibleTo(s) and s.video_button.isVisibleTo(s)
    assert "Qt WebEngine stops the program" in s.player.note.text() and s.player.open_button.isVisibleTo(s.player)     # a card that says why, and a way to watch
    s.done_button.click()
    opened = []
    s.player.open_url = opened.append
    s.player.open_button.click()
    assert opened and "&t=" in opened[0]                                       # the card opens the video at the step now being read


def test_when_the_player_cannot_run_the_card_opens_a_browser_page_that_follows_the_step(win):
    import json
    import urllib.request
    tid = _tutorial(win, [(10, 20, ()), (75, 90, ()), (130, 140, ()), (200, 210, ())])
    win.open_session(tid)
    s = win.session
    opened = []
    s.open_url = opened.append
    s.start_button.click()
    s._player_probed("Qt WebEngine stops the program on this computer.")
    assert "beside GuideWire" in s.player.open_button.text()
    s.player.open_button.click()
    assert len(opened) == 1 and opened[0].startswith("http://127.0.0.1:")

    def state():
        return json.loads(urllib.request.urlopen(opened[0] + "state", timeout=5).read())
    assert state()["video"] == "abcdefghijk" and state()["seek"] == 10.0
    s.done_button.click()
    assert state()["seek"] == 75.0                                           # the page jumps to the new step's exact time
    s._view(3)
    assert state()["seek"] == 130.0                                          # and to a step the learner reads without moving
    s.back_button.click()
    assert s.companion is None                                               # leaving the session ends it
