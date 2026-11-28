"""Times in the video are shown and used only when they can be trusted (audit V-2); the video follows the step being read (audit V-1)."""

from app.step_timing import clock, range_text, trusted_range
from shared.step_record import Step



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
