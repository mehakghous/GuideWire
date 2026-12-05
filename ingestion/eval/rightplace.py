"""Right-place check: is the box the guide drew actually ON the control the step names? Measured from the pixels, with no person looking.

Crop the drawn rectangle out of a clean screenshot (taken before anything is drawn on it), read the text in the crop with OCR, and test whether the target's label is there.

  * a menu, tool, property or pop-up choice: the box passes if ANY part of the target path ("Add > Armature > Single Bone") is found in the crop. The guide points at the deepest
    part that is visible, which is the first part while the menu is closed;
  * a mode (the guide points at the mode DROPDOWN, which shows the CURRENT mode, not the one the step asks for): the box passes if the crop reads "Mode".

Honest limits: only boxes on controls that carry text can be checked (icon-only controls and region hints are skipped, not failed); OCR on a crop a few pixels tall can miss; and a crop
padded by a few pixels can catch a neighbour's word. That last risk is measured, not guessed: each box is also tested at four displaced places on the same screenshot, and the share of
displaced crops that "contain the label" by luck is the CHANCE rate. A hit rate is only meaningful far above it.
"""
from __future__ import annotations

import re

from .frames import _seen, _tokens

PAD_X, MIN_PAD_Y, MIN_SIDE = 4, 4, 6


def segments(target: str | None) -> list[list[str]]:
    return [t for seg in re.split(r"\s*(?:>|->)\s*", target or "") if (t := _tokens(seg))]


def _crop(bgr, rect, dx=0, dy=0):
    x, y, w, h = (int(v) for v in rect)
    py = max(MIN_PAD_Y, h // 2)
    x0, y0 = max(0, x + dx - PAD_X), max(0, y + dy - py)
    x1, y1 = min(bgr.shape[1], x + dx + w + PAD_X), min(bgr.shape[0], y + dy + h + py)
    return bgr[y0:y1, x0:x1] if x1 - x0 >= MIN_SIDE and y1 - y0 >= MIN_SIDE else None


def _default_read(crop):
    from vision.ocr import read_text
    return read_text(crop, scale=4 if crop.shape[0] < 40 else 2)


def _found(crop, target: str | None, kind: str | None, read) -> bool | None:
    """True/False whether the crop shows the label; None when there is nothing to look for or the crop is too small."""
    if crop is None:
        return None
    screen = {t for w in read(crop) for t in _tokens(w.text)}
    if kind == "mode":
        return "mode" in screen or any(_seen(["mode"], {t}) for t in screen)
    segs = segments(target)
    return any(_seen(s, screen) for s in segs) if segs else None


def check_box(bgr, rect, target: str | None, kind: str | None = None, read=None) -> dict:
    """{"ok": True/False/None, "chance": share of four displaced crops that also contain the label (None when not checked)}. `bgr` is a clean screenshot in the same pixel space as `rect`."""
    read = read or _default_read
    if min(rect[2], rect[3]) < MIN_SIDE:                       # too small to hold readable text, whatever the padding
        return {"ok": None, "chance": None}
    ok = _found(_crop(bgr, rect), target, kind, read)
    if ok is None:
        return {"ok": None, "chance": None}
    w, h = rect[2], rect[3]
    far = [_found(_crop(bgr, rect, dx, dy), target, kind, read) for dx, dy in ((w + 60, 0), (-(w + 60), 0), (0, h + 40), (0, -(h + 40)))]
    far = [f for f in far if f is not None]
    return {"ok": ok, "chance": round(sum(far) / len(far), 3) if far else None}
