"""Automatic health check: is GuideWire working well on these runs, with no human in the loop?

    python -m ingestion.eval.health runs/phase1/*.json [--captions-dir local_data/captions] [--record] [--json]

Every check says what KIND of evidence it is, and the kinds are never mixed:
  accuracy   measured against a human gold file (eval_data/gold). Reported as INFO: no pass mark is set because none has been calibrated.
  proxy      measured on the output alone or against an independent signal (captions, the real interface catalog). Can be fooled; it flags, it does not prove.
  proxy (frames)  with --video-dir: whether the picture agrees with the steps (ingestion/eval/frames.py): text on screen, Blender's mode, a visible change, "shown" claims
  proxy (walk)    with --walk: whether the guide drew a rectangle in a real Blender for the steps that name something it can find (highlight_drawn, and highlight_right = OCR finds the target's label inside each exact box, with its chance rate; no pass marks yet)
  agreement  how much repeated runs of the same video agree with each other. Stable is not the same as right.
Status: PASS, WARN or FAIL against THRESHOLDS below (bracketed against the gold-backed runs, see the comment on THRESHOLDS; not statistically calibrated), or INFO (no threshold).
A run is FAIL if any check fails, WARN if any warns, else OK. Exit code 1 when any run is FAIL.

--record appends one row per run to runs/health/history.jsonl and later runs are compared with the previous row for the same video and application: a drop of
more than REGRESSION_DROP (the run-to-run spread measured in docs/evaluation_report_2026-11-09.md is 3 to 7 points) is a WARN. The row also carries the spend
logged for that video (runs/budget/cost_log.jsonl), which is the total over all runs of the video, not of this run alone.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

from shared.step_record import StepList

from ..targets import resolve_steplist
from ..transcript import Cue
from ..transcript_ingest import clean_cues, parse_timed_text
from .metrics import similarity
from .phase1 import _step_text, accuracy, load_gold, structure

# (warn_below, fail_below) for rates where more is better; (warn_above, fail_above) for the two marked "max".
# BRACKETED on 2026-12-05, NOT statistically calibrated. The 10 step lists that have human gold (6 videos, prompts v7, v9, v10-preds; eval_data/gold) show
# video_covered 0.30-0.78, guidable 0.31-0.81, flags_per_step 0.6-2.1, target_resolved 0.85-0.97, steps 10-36, with_time 1.0, and none of them is a known failure. The known
# failures (found by reading, docs/phase1_v7_results_2026-11-07.md) had 1-2 steps and 0.03-0.10 of the video covered. A WARN mark sits just outside the good range,
# a FAIL mark between the failures and the good range. Rank correlation of these proxies with gold recall and step support on those 10 runs was between -0.6 and +0.5,
# i.e. no proxy is shown to track accuracy (n = 10, not significant), so a PASS means "no known failure pattern", never "accurate".
# caption_alignment, frame_* and repeat_agreement had no gold-backed data to bracket with: their marks are still guesses.
THRESHOLDS = {
    "steps": (4, 2), "video_covered": (0.25, 0.15), "with_time": (0.9, 0.5), "guidable": (0.25, 0.1), "target_resolved": (0.8, 0.5),
    "caption_alignment": (0.6, 0.3), "frame_text": (0.5, 0.25), "frame_mode": (0.7, 0.4), "frame_change": (0.5, 0.25), "visual_claim_supported": (0.6, 0.3),
    "repeat_agreement": (0.6, 0.3), "flags_per_step": (2.5, 4.0), "past_end": (0, 0),
}
MAX_IS_BAD = {"flags_per_step", "past_end"}      # for these a HIGHER value is worse
REGRESSION_DROP = 0.07
TRACKED = ("highlight_drawn", "video_covered", "guidable", "with_time", "target_resolved", "caption_alignment", "frame_text", "visual_claim_supported", "text_recall_core", "step_support")
ALIGN_PAD_S, ALIGN_MIN, SAME_MIN = 5.0, 0.3, 0.5


def _status(name: str, value: float | None) -> str:
    if value is None or name not in THRESHOLDS:
        return "INFO"
    warn, fail = THRESHOLDS[name]
    if name in MAX_IS_BAD:
        return "FAIL" if value > fail else "WARN" if value > warn else "PASS"
    return "FAIL" if value < fail else "WARN" if value < warn else "PASS"


def _check(name: str, value, kind: str, note: str = "") -> dict:
    return {"check": name, "value": value, "kind": kind, "status": _status(name, value), "note": note}


def load_cues(captions_dir: Path | None, video_id: str | None) -> list[Cue] | None:
    """Captions for a video from `<id>.json` (snippets with start, duration, text) or `<id>.transcript.txt` / `.vtt` / `.srt`; None when there are none."""
    if not captions_dir or not video_id:
        return None
    j = captions_dir / f"{video_id}.json"
    if j.exists():
        sn = json.loads(j.read_text(encoding="utf-8")).get("snippets") or []
        return [Cue(s["start"], s["start"] + s.get("duration", 0), s["text"]) for s in sn] or None
    for ext in (".transcript.txt", ".vtt", ".srt"):
        p = captions_dir / f"{video_id}{ext}"
        if p.exists():
            return clean_cues(parse_timed_text(p.read_text(encoding="utf-8")))[0] or None
    return None


def caption_alignment(sl: StepList, cues: list[Cue]) -> float | None:
    """Share of timed steps whose words appear in the captions around their time. A step about something only SHOWN may legitimately fail this: it is a proxy."""
    timed = [s for s in sl.steps if s.video_start_s is not None and s.video_end_s is not None]
    if not timed:
        return None
    hit = 0
    for s in timed:
        window = " ".join(c.text for c in cues if c.end_s >= s.video_start_s - ALIGN_PAD_S and c.start_s <= s.video_end_s + ALIGN_PAD_S)
        hit += similarity(_step_text(s), window) >= ALIGN_MIN
    return round(hit / len(timed), 3)


def _recurs(a: StepList, b: StepList) -> float:
    """Share of a's timed steps that have a step in b at about the same time saying about the same thing."""
    ta = [s for s in a.steps if s.video_start_s is not None and s.video_end_s is not None]
    tb = [s for s in b.steps if s.video_start_s is not None and s.video_end_s is not None]
    if not ta:
        return 0.0
    return sum(any(t.video_start_s - ALIGN_PAD_S <= s.video_end_s and s.video_start_s - ALIGN_PAD_S <= t.video_end_s
                   and similarity(_step_text(s), _step_text(t)) >= SAME_MIN for t in tb) for s in ta) / len(ta)


def repeat_agreement(runs: list[StepList]) -> float | None:
    """Mean over ordered pairs of repeated runs of the same video of the share of steps that recur in the other run."""
    pairs = [(a, b) for i, a in enumerate(runs) for j, b in enumerate(runs) if i != j]
    return round(sum(_recurs(a, b) for a, b in pairs) / len(pairs), 3) if pairs else None


def target_resolved(sl: StepList) -> float | None:
    """Blender only (the catalog is Blender's): resolved actions over actions that name something."""
    if sl.app != "blender":
        return None
    r = resolve_steplist(sl)[1]
    return round(r.resolved / r.with_text, 3) if r.with_text else None


def spend(video_id: str | None, log: Path) -> dict:
    out = {"usd": 0.0, "calls": 0, "cache_hits": 0, "errors": 0}
    if not video_id or not log.exists():
        return out
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("video") == video_id:
            out["usd"] = round(out["usd"] + float(r.get("usd") or 0), 4)
            out["cache_hits"] += r.get("cache") == "hit"
            out["errors"] += r.get("status") not in ("ok", None)
            out["calls"] += r.get("cache") != "hit"
    return out


def walk_rate(path: Path) -> dict:
    """From a scripts/live_guidance_walk.py result file: of the steps that name something the guide can find, the share where a rectangle was drawn in a real Blender
    (at either look). It says the guide POINTED somewhere, not that the place was right (that needs ground truth, as scripts/vision_live_suite.py has for toolbar tools)."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    need = {r["step"] for r in rows if r["needs"]}
    drawn = {r["step"] for r in rows if r["rect"]} & need
    out = {"highlight_drawn": round(len(drawn) / len(need), 3) if need else None}
    checked = {r["step"] for r in rows if (r.get("right_place") or {}).get("ok") is not None}
    right = {r["step"] for r in rows if (r.get("right_place") or {}).get("ok")}
    chances = [r["right_place"]["chance"] for r in rows if (r.get("right_place") or {}).get("chance") is not None]
    if checked:                    # OCR of each exact box (rightplace.py): of the steps whose box could be read, the share with the target's label inside it
        out["highlight_right"] = round(len(right & checked) / len(checked), 3)
        out["highlight_right_chance"] = round(sum(chances) / len(chances), 3) if chances else None
    return out


def _git_rev() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _previous(history: Path, video_id: str | None, app: str) -> dict | None:
    if not history.exists() or not video_id:
        return None
    rows = [json.loads(x) for x in history.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = [r for r in rows if r.get("video_id") == video_id and r.get("app") == app]
    return rows[-1] if rows else None


def health(sl: StepList, name: str, *, gold_dir: Path, cues: list[Cue] | None = None, siblings: list[StepList] | None = None,
           previous: dict | None = None, frames: dict | None = None, walk: dict | None = None) -> dict:
    s = structure(sl)
    gold = load_gold(gold_dir, sl.video_id)
    acc = accuracy(sl, gold)
    values = {"steps": s["steps"], "video_covered": s["video_covered"], "with_time": s["with_time"], "guidable": s["guidable"],
              "flags_per_step": s["flags_per_step"], "past_end": s["past_end"], "target_resolved": target_resolved(sl),
              "caption_alignment": caption_alignment(sl, cues) if cues else None,
              "repeat_agreement": repeat_agreement(siblings) if siblings and len(siblings) > 1 else None}
    values.update({k: v for k, v in (frames or {}).items() if k != "steps_checked"})
    values.update(walk or {})
    checks = [_check(k, v, "proxy") for k, v in values.items() if v is not None]
    checks = [dict(c, kind="agreement") if c["check"] == "repeat_agreement" else c for c in checks]
    if acc["gold"]:
        checks += [_check(k, acc[k], "accuracy", "against one labeller's gold, words matching") for k in ("text_recall_core", "step_support", "timestamp_accuracy", "precision")
                   if acc.get(k) is not None]
    now = {c["check"]: c["value"] for c in checks}
    if previous:
        for k in TRACKED:
            old, new = previous["values"].get(k), now.get(k)
            if old is not None and new is not None and old - new > REGRESSION_DROP:
                checks.append(_check(f"regression:{k}", round(new - old, 3), "proxy", f"fell from {old} (prompt {previous.get('prompt')}, model {previous.get('model')})")
                               | {"status": "WARN"})
    st = {c["status"] for c in checks}
    return {"file": name, "video_id": sl.video_id, "app": sl.app, "model": sl.model_id, "prompt": sl.prompt_version,
            "verdict": "FAIL" if "FAIL" in st else "WARN" if "WARN" in st else "OK", "checks": checks, "values": now,
            "has_gold": acc["gold"], "has_captions": bool(cues), "has_frames": frames is not None}


def _frames(sl: StepList, video_dir: Path | None) -> dict | None:
    """Frame checks when the video file and the OCR are both here; otherwise None (the run is simply not checked that way, never failed for it)."""
    from .frames import find_video, frame_checks
    video = find_video(video_dir, sl.video_id)
    if video is None:
        return None
    try:
        return frame_checks(sl, video)
    except Exception as e:                                      # OcrUnavailable or a codec problem: say so instead of hiding it
        print(f"frame checks skipped for {sl.video_id}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def run(paths: list[Path], gold_dir: Path, captions_dir: Path | None, history: Path, cost_log: Path, record: bool, video_dir: Path | None = None, walks: dict[str, Path] | None = None) -> list[dict]:
    loaded = [(p, StepList.model_validate_json(p.read_text(encoding="utf-8"))) for p in paths]
    groups = defaultdict(list)
    for _, sl in loaded:
        groups[(sl.video_id, sl.app, sl.prompt_version, sl.model_id)].append(sl)
    rows = []
    for p, sl in loaded:
        sib = groups[(sl.video_id, sl.app, sl.prompt_version, sl.model_id)]
        rows.append(health(sl, p.name, gold_dir=gold_dir, cues=load_cues(captions_dir, sl.video_id), siblings=sib, previous=_previous(history, sl.video_id, sl.app), frames=_frames(sl, video_dir),
                           walk=walk_rate(walks[sl.video_id]) if walks and sl.video_id in walks else None))
    if record:
        history.parent.mkdir(parents=True, exist_ok=True)
        rev = _git_rev()
        with history.open("a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps({"ts": round(time.time()), "git": rev, **{k: r[k] for k in ("file", "video_id", "app", "model", "prompt", "verdict", "values")},
                                    "spend_for_video": spend(r["video_id"], cost_log)}) + "\n")
    return rows


def render(rows: list[dict]) -> str:
    out = []
    for r in rows:
        out.append(f"{r['verdict']:4}  {r['file']}  ({r['app']}, prompt {r['prompt']}, gold {'yes' if r['has_gold'] else 'no'}, captions {'yes' if r['has_captions'] else 'no'}, frames {'yes' if r['has_frames'] else 'no'})")
        out += [f"        {c['status']:4} {c['kind']:9} {c['check']:22} {c['value']}  {c['note']}".rstrip() for c in r["checks"] if c["status"] != "PASS" or c["kind"] == "accuracy"]
    n = {v: sum(r["verdict"] == v for r in rows) for v in ("OK", "WARN", "FAIL")}
    out.append(f"{len(rows)} runs: {n['OK']} OK, {n['WARN']} WARN, {n['FAIL']} FAIL. Thresholds are bracketed on 10 gold-backed runs (see THRESHOLDS), not statistically calibrated: PASS means no known failure pattern, not accurate. Accuracy lines exist only where a human gold file does.")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ingestion.eval.health", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--gold-dir", type=Path, default=Path("eval_data") / "gold")
    ap.add_argument("--captions-dir", type=Path, help="directory with <video id>.json or .transcript.txt captions (enables caption alignment)")
    ap.add_argument("--video-dir", type=Path, help="directory with <video id>.mp4 (or .mkv/.webm/.mov) files you are allowed to use (enables the frame and OCR checks)")
    ap.add_argument("--walk", action="append", default=[], metavar="VIDEO_ID=FILE", help="a live_guidance_walk result for that video (runs/results/live_walk_*.json): adds highlight_drawn")
    ap.add_argument("--history", type=Path, default=Path("runs") / "health" / "history.jsonl")
    ap.add_argument("--cost-log", type=Path, default=Path("runs") / "budget" / "cost_log.jsonl")
    ap.add_argument("--record", action="store_true", help="append a row per run to the history file")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = run(a.files, a.gold_dir, a.captions_dir, a.history, a.cost_log, a.record, a.video_dir, dict((k, Path(v)) for k, v in (w.split("=", 1) for w in a.walk)))
    print(json.dumps(rows, indent=1) if a.json else render(rows))
    return 1 if any(r["verdict"] == "FAIL" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
