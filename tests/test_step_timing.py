"""Times in the video are shown and used only when they can be trusted (audit V-2); the video follows the step being read (audit V-1)."""
import pytest
from PyQt6.QtWidgets import QApplication, QWidget

from app.db import Database
from app.step_editor import StepEditor
from app.step_timing import clock, range_text, trusted_range
from app.ui.main_window import MainWindow
from shared.step_record import Step

SAMPLE = "shared/examples/blender_cube_extrude.json"


def step(start=None, end=None, flags=()):
    return Step(id="s1", order=1, goal="Do it", video_start_s=start, video_end_s=end, flags=list(flags))


def test_a_normal_time_is_shown_and_used():
    assert trusted_range(step(134, 151)) == (134.0, 151.0) and range_text(step(134, 151)) == "02:14-02:31"
    assert range_text(step(75)) == "01:15" and range_text(step(3725, 3740)) == "1:02:05-1:02:20"


def test_a_missing_or_doubtful_time_is_not_shown():
    assert trusted_range(step()) is None and range_text(step()) is None
    assert trusted_range(step(60, 70, ["no video time range: cannot seek the player to this step"])) is None
    assert trusted_range(step(60, 70, ["starts at 60s, before step 2 ends (65s)"])) is None
    assert trusted_range(step(60, 70, ["some other note"])) == (60.0, 70.0)           # an unrelated note does not hide a good time


def test_an_end_before_the_start_is_dropped_not_shown():
    s = step(60, 70)
    s.video_end_s = 50.0                                  # (the model validates this on creation; a stored step might still be odd)
    assert trusted_range(s) == (60.0, None)


def test_clock():
    assert clock(0) == "00:00" and clock(59.9) == "00:59" and clock(3600) == "1:00:00"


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


def test_when_the_probe_fails_there_is_no_player_and_the_browser_button_remains(win):
    tid = _tutorial(win, [(10, 20, ())] * 4)
    win.open_session(tid)
    s = win.session
    s.start_button.click()
    s._player_probed("Qt WebEngine stops the program on this computer.")
    assert s.player is None and not s.video_tile.isVisibleTo(s) and s.video_button.isVisibleTo(s)
    s._player_probed(RuntimeError("probe crashed"))
    assert s.player is None
