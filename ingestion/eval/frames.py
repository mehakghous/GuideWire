"""Frame and OCR checks: does the SCREEN of a tutorial video agree with the steps extracted from it? Needs the video file locally and the Windows OCR (vision/ocr.py).

All four are PROXIES (never accuracy). They measure agreement with an independent signal, the pixels, and can be fooled: OCR misreads small compressed text, a creator
may narrate what is not on screen, and a theme or scale this code has not seen may hide the words.

  frame_text            of steps that name a UI element or value, the share whose words OCR finds on a frame inside the step's time span
  frame_mode            Blender only: of steps with a `mode` end state, the share whose viewport header shows that mode at the end of the step
  frame_change          of timed steps, the share where the picture is visibly different between the start and the end of the span (a step over a frozen screen is suspect)
  visual_claim_supported  of steps that say they are SHOWN (support demonstrated/both), the share with text on a frame or a visible change: a claim of "shown" with nothing on screen

Read each rate with `steps_checked`. A rate is None when no step could be checked, never 0.
"""
from __future__ import annotations

import difflib
import re
from pathlib import Path

from shared.step_record import Step, StepList

CHANGE_MIN = 2.0         # mean absolute grey-level difference (0-255) between two small frames that counts as "the picture changed"
TEXT_MIN = 0.7           # share of a step's label words that must be found on screen
WORD_CUTOFF = 0.8        # OCR drops and swaps letters: a word matches at this difflib ratio or better
VIDEO_EXT = (".mp4", ".mkv", ".webm", ".mov")


def find_video(video_dir: Path | None, video_id: str | None) -> Path | None:
    if not video_dir or not video_id:
        return None
    return next((p for e in VIDEO_EXT if (p := video_dir / f"{video_id}{e}").exists()), None)


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2 or t.isdigit()]


def label_tokens(step: Step) -> list[list[str]]:
    """One word list per action that names something: the last part of its UI path ("Add > Mesh > Cube" -> cube) plus its typed value."""
    out = []
    for a in step.actions:
        leaf = re.split(r"\s*(?:>|->)\s*", a.ui_element or "")[-1]
        t = _tokens(leaf) + _tokens(a.value or "")
        if t:
            out.append(t)
    return out


def _seen(tokens: list[str], screen: set[str]) -> bool:
    got = sum(t in screen or bool(difflib.get_close_matches(t, screen, n=1, cutoff=WORD_CUTOFF)) for t in tokens)
    return got / len(tokens) >= TEXT_MIN


def _grab(cap, t: float):
    import cv2
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000)
    ok, frame = cap.read()
    return frame if ok else None


def _small_grey(frame):
    import cv2
    return cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (96, 54), interpolation=cv2.INTER_AREA).astype("float32")


def _mode_seen(words, target: str) -> bool | None:
    """Blender's viewport header mode against a `mode` target such as OBJECT or EDIT_MESH. None when the header was not found (cannot say)."""
    from vision.locate import find_phrase
    from vision.observe import header_row, observe_mode
    hdr = header_row(words)
    if hdr is None:
        return None
    got = observe_mode(words, hdr) or ("EDIT" if find_phrase(words, "Edit Mode", hdr, min_score=0.9) else None)
    if got is None:
        return None
    return got == "EDIT" if target.upper().startswith("EDIT") else got == target.upper()


def frame_checks(sl: StepList, video: Path, read=None) -> dict | None:
    """Run the four checks on the video file. `read(bgr) -> list[Word]` is the OCR (default vision.ocr.read_text; tests pass a fake). None if the video cannot be opened."""
    import cv2
    if read is None:
        from vision.ocr import read_text as read
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return None
    dur = sl.video_duration_s or 1e9
    text_hit, text_n, mode_hit, mode_n, change_hit, change_n, claim_hit, claim_n, checked = 0, 0, 0, 0, 0, 0, 0, 0, 0
    try:
        for s in sl.steps:
            if s.video_start_s is None or s.video_end_s is None:
                continue
            a, b = s.video_start_s, min(s.video_end_s, dur)
            labels, want_mode = label_tokens(s), next((p.target for p in s.expected_state if p.kind == "mode"), None) if sl.app == "blender" else None
            f0, f1 = _grab(cap, a), _grab(cap, min(b + 1.0, dur))
            if f0 is None or f1 is None:
                continue
            checked += 1
            changed = float(abs(_small_grey(f0) - _small_grey(f1)).mean()) >= CHANGE_MIN
            change_n += 1
            change_hit += changed
            seen_text = None
            if labels:
                mid = _grab(cap, (a + b) / 2)
                screen = {t for f in (f0, mid, f1) if f is not None for w in read(f) for t in _tokens(w.text)}
                seen_text = any(_seen(t, screen) for t in labels)
                text_n += 1
                text_hit += seen_text
            if want_mode:
                m = _mode_seen(read(f1), want_mode)
                if m is not None:
                    mode_n += 1
                    mode_hit += m
            if s.support in ("demonstrated", "both"):
                claim_n += 1
                claim_hit += bool(seen_text) or changed
    finally:
        cap.release()

    def rate(k, n):
        return round(k / n, 3) if n else None
    return {"frame_text": rate(text_hit, text_n), "frame_mode": rate(mode_hit, mode_n), "frame_change": rate(change_hit, change_n),
            "visual_claim_supported": rate(claim_hit, claim_n), "steps_checked": checked}
