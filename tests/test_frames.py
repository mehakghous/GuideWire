"""Frame and OCR checks on a small synthetic video: a fake OCR for the logic, the real Windows OCR once (skipped where it is not available)."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2", reason="OpenCV is not in the CI requirements (video frames need it)")

from ingestion.eval.frames import _seen, find_video, frame_checks, label_tokens
from shared.grounding import Rect
from shared.step_record import Action, StatePredicate, Step, StepList
from vision.ocr import Word

FPS, DARK_UNTIL = 5, 6.0
ROOT = Path(__file__).resolve().parents[1]


def _video(path, seconds=12, text=None):
    """Dark frames until 6 s, light frames after; `text` is drawn on the light ones."""
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (640, 360))
    for i in range(seconds * FPS):
        light = i / FPS >= DARK_UNTIL
        f = np.full((360, 640, 3), 200 if light else 30, np.uint8)
        if light and text:
            cv2.putText(f, text, (20, 180), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3)
        w.write(f)
    w.release()
    return path


def _fake_ocr(frame):
    """Light frames 'contain' Roll and a Blender header in Object Mode; dark frames contain nothing."""
    if frame.mean() < 100:
        return []
    return [Word("Roll", Rect(300, 200, 40, 12), 5), Word("Object", Rect(10, 10, 50, 12), 0), Word("Mode", Rect(65, 10, 40, 12), 0),
            Word("View", Rect(120, 10, 30, 12), 0), Word("Select", Rect(160, 10, 40, 12), 0)]


def _step(i, a, b, ui=None, mode=None, support="unknown"):
    return Step(id=f"s{i:02d}", order=i, goal=f"step {i}", video_start_s=a, video_end_s=b, support=support,
                actions=[Action(verb="click", ui_element=ui)] if ui else [],
                expected_state=[StatePredicate(kind="mode", target=mode)] if mode else [])


def _sl(steps, app="blender"):
    return StepList(source_type="youtube", app=app, video_id="v", steps=steps, video_duration_s=12)


def test_label_tokens_use_the_leaf_of_the_path_and_the_value():
    s = Step(id="s01", order=1, goal="g", actions=[Action(verb="set_value", ui_element="Bone > Roll", value="90"), Action(verb="click")])
    assert label_tokens(s) == [["roll", "90"]]


def test_ocr_misreads_are_tolerated_but_other_words_are_not():
    assert _seen(["armature"], {"armaturo", "add"}) and not _seen(["armature"], {"cube", "add"})


def test_text_change_and_visual_claims(tmp_path):
    sl = _sl([_step(1, 0, 3, ui="Panel > Roll"), _step(2, 5, 8, ui="Panel > Roll", support="demonstrated")])
    r = frame_checks(sl, _video(tmp_path / "v.avi"), read=_fake_ocr)
    assert r["frame_text"] == 0.5                   # step 1 is all dark: no text; step 2 reaches light frames
    assert r["frame_change"] == 0.5                 # only step 2 spans dark to light
    assert r["visual_claim_supported"] == 1.0 and r["steps_checked"] == 2


def test_a_shown_claim_over_a_frozen_blank_screen_is_unsupported(tmp_path):
    r = frame_checks(_sl([_step(1, 0, 3, ui="Panel > Roll", support="demonstrated")]), _video(tmp_path / "v.avi"), read=_fake_ocr)
    assert r["visual_claim_supported"] == 0.0


def test_mode_is_read_from_the_header_at_the_end_of_the_step(tmp_path):
    v = _video(tmp_path / "v.avi")
    ok = frame_checks(_sl([_step(1, 5, 8, mode="OBJECT")]), v, read=_fake_ocr)
    bad = frame_checks(_sl([_step(1, 5, 8, mode="EDIT_MESH")]), v, read=_fake_ocr)
    assert (ok["frame_mode"], bad["frame_mode"]) == (1.0, 0.0)
    assert frame_checks(_sl([_step(1, 5, 8, mode="OBJECT")], app="maya"), v, read=_fake_ocr)["frame_mode"] is None     # Blender's header only


def test_nothing_to_check_is_none_not_zero(tmp_path):
    r = frame_checks(_sl([_step(1, 5, 8)]), _video(tmp_path / "v.avi"), read=_fake_ocr)
    assert r["frame_text"] is None and r["frame_mode"] is None and r["visual_claim_supported"] is None


def test_unreadable_video_is_none_and_find_video_looks_by_id(tmp_path):
    assert frame_checks(_sl([_step(1, 0, 3)]), tmp_path / "missing.avi", read=_fake_ocr) is None
    (tmp_path / "abc.mp4").write_bytes(b"x")
    assert find_video(tmp_path, "abc").name == "abc.mp4" and find_video(tmp_path, "zzz") is None and find_video(None, "abc") is None


def test_real_windows_ocr_finds_text_drawn_on_the_video(tmp_path):
    """The Windows OCR hangs when run inside this pytest process (the vision docs warn it hangs next to a Qt event loop), so it runs in its own process with a time limit."""
    code = ("import sys; sys.path.insert(0, 'tests'); from test_frames import _video, _sl, _step; from ingestion.eval.frames import frame_checks; "
            f"v = _video(__import__('pathlib').Path(r'{tmp_path}') / 'v.avi', text='Viewport Display  In Front'); "
            "print(frame_checks(_sl([_step(1, 7, 9, ui='Display > In Front', support='demonstrated')]), v)['frame_text'])")
    try:
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=ROOT)
    except subprocess.TimeoutExpired:
        pytest.skip("Windows OCR did not answer in 60 s")
    if "OcrUnavailable" in out.stderr:
        pytest.skip("Windows OCR is not available here")
    assert out.stdout.strip() == "1.0", out.stderr[-300:]
