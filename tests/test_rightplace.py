"""Right-place check: crop a drawn box, read it, look for the target's label, and measure the chance rate (fake OCR, no screen)."""
import numpy as np

from ingestion.eval.rightplace import check_box, segments
from shared.grounding import Rect
from vision.ocr import Word


def _shot():
    img = np.full((400, 600, 3), 30, np.uint8)
    img[100:120, 200:260] = 220                      # the "Add" button: the only light area
    return img


def _fake(label="Add"):
    return lambda crop: [Word(label, Rect(0, 0, 10, 10), 0)] if crop.mean() > 90 else []


def test_segments_split_the_path_and_drop_short_noise():
    assert segments("Add > Armature > Single Bone") == [["add"], ["armature"], ["single", "bone"]]
    assert segments(None) == []


def test_box_on_the_control_passes_and_a_box_elsewhere_fails():
    on = check_box(_shot(), [200, 100, 60, 20], "Add > Armature > Single Bone", "menu", read=_fake())
    off = check_box(_shot(), [400, 300, 60, 20], "Add > Armature > Single Bone", "menu", read=_fake())
    assert on["ok"] is True and off["ok"] is False


def test_chance_rate_is_zero_when_neighbouring_places_show_nothing():
    assert check_box(_shot(), [200, 100, 60, 20], "Add", "menu", read=_fake())["chance"] == 0.0


def test_chance_rate_shows_when_the_check_is_too_easy():
    always = lambda crop: [Word("Add", Rect(0, 0, 1, 1), 0)]           # an OCR that "sees" the label everywhere
    r = check_box(_shot(), [200, 100, 60, 20], "Add", "menu", read=always)
    assert r["ok"] is True and r["chance"] == 1.0                      # a hit rate of 100% would mean nothing here


def test_mode_dropdown_passes_on_the_word_mode_not_the_wanted_mode():
    r = check_box(_shot(), [200, 100, 60, 20], "Edit Mode", "mode", read=_fake("Mode"))
    assert r["ok"] is True                                             # the dropdown shows the CURRENT mode


def test_tiny_or_unlabelled_boxes_are_skipped_not_failed():
    assert check_box(_shot(), [10, 10, 2, 2], "Add", "menu", read=_fake())["ok"] is None
    assert check_box(_shot(), [200, 100, 60, 20], None, "menu", read=_fake())["ok"] is None
