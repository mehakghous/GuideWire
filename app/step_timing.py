"""Times in the video, shown only when they can be trusted (audit V-2).

A step's `video_start_s` and `video_end_s` come from the video model (or from caption cues). The validator flags a step whose time is missing or overlaps the previous step. A flagged or missing time is NOT shown
and not used to seek: the learner is told nothing rather than something invented, and the video opens from the start (or the step's neighbours) instead.
"""
from __future__ import annotations

from shared.step_record import Step

_DOUBTFUL = ("no video time range", "starts at", "before step")        # the validator's own flag texts (ingestion/validate.py: missing_time, overlap)


def trusted_range(step: Step | None) -> tuple[float, float | None] | None:
    """(start, end) in seconds for a step whose time can be shown and used to seek; end is None when the video gave only a start. None when there is nothing trustworthy."""
    if step is None or step.video_start_s is None or step.video_start_s < 0:
        return None
    if any(any(w in f for w in _DOUBTFUL) for f in step.flags):
        return None
    end = step.video_end_s
    if end is not None and end < step.video_start_s:
        end = None
    return float(step.video_start_s), None if end is None else float(end)


def clock(seconds: float) -> str:
    s = int(seconds)
    h, rest = divmod(s, 3600)
    m, sec = divmod(rest, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def range_text(step: Step | None) -> str | None:
    """"02:14-02:31" (or "02:14" with only a start), or None when the step has no trustworthy time."""
    r = trusted_range(step)
    if r is None:
        return None
    return clock(r[0]) if r[1] is None else f"{clock(r[0])}-{clock(r[1])}"
