"""Automatic health check: verdicts, the kinds of evidence kept apart, repeat agreement, caption alignment and the regression flag (no model, no network)."""
import json

from ingestion.eval.health import _status, caption_alignment, health, repeat_agreement, run, spend
from ingestion.transcript import Cue
from shared.step_record import Action, HowTo, StatePredicate, Step, StepList


def _step(i, goal, a, b, state=True):
    return Step(id=f"s{i:02d}", order=i, goal=goal, video_start_s=a, video_end_s=b, actions=[Action(verb="click", ui_element="Skeleton > Create Joints")],
                expected_state=[StatePredicate(kind="node_exists", target="joint")] if state else [],
                how_to=[HowTo(text="do it", support="shown", evidence="x")])


def _sl(steps, dur=100.0, vid="vid", prompt="v1"):
    return StepList(source_type="youtube", app="maya", video_id=vid, steps=steps, video_duration_s=dur, prompt_version=prompt)


GOOD = [_step(i, f"create joint chain number {i}", i * 10, i * 10 + 9) for i in range(1, 10)]


def test_status_direction():
    assert _status("video_covered", 0.1) == "FAIL" and _status("video_covered", 0.2) == "WARN" and _status("video_covered", 0.9) == "PASS"
    assert _status("flags_per_step", 5) == "FAIL" and _status("flags_per_step", 0.2) == "PASS"
    assert _status("text_recall_core", 0.1) == "INFO"          # accuracy has no pass mark


def test_healthy_run_is_ok_and_needs_no_gold(tmp_path):
    r = health(_sl(GOOD), "a.json", gold_dir=tmp_path)
    assert r["verdict"] == "OK" and not r["has_gold"]
    assert all(c["kind"] != "accuracy" for c in r["checks"])     # no gold, so no accuracy number is made up


def test_one_step_for_a_whole_video_fails(tmp_path):
    r = health(_sl([_step(1, "only step", 0, 3)], dur=520), "b.json", gold_dir=tmp_path)
    assert r["verdict"] == "FAIL"
    assert {c["check"] for c in r["checks"] if c["status"] == "FAIL"} >= {"steps", "video_covered"}


def test_caption_alignment_counts_steps_whose_words_are_spoken():
    steps = [_step(1, "create joint chain", 0, 10), _step(2, "bind the skin cluster", 20, 30)]
    cues = [Cue(0, 9, "now we create a joint chain here"), Cue(20, 29, "completely unrelated chatter about music")]
    assert caption_alignment(_sl(steps), cues) == 0.5


def test_repeat_agreement_same_runs_high_different_runs_low():
    a = _sl(GOOD)
    other = _sl([_step(i, f"paint weights on mesh part {i}", i * 10 + 500, i * 10 + 509) for i in range(1, 4)])
    assert repeat_agreement([a, _sl(GOOD)]) == 1.0
    assert repeat_agreement([a, other]) == 0.0
    assert repeat_agreement([a]) is None


def test_regression_against_previous_row_is_a_warning(tmp_path):
    prev = {"values": {"video_covered": 0.9}, "prompt": "v7", "model": "m"}
    r = health(_sl(GOOD[:7]), "c.json", gold_dir=tmp_path, previous=prev)        # covers 0.63: fell 0.27 from 0.9
    reg = [c for c in r["checks"] if c["check"] == "regression:video_covered"]
    assert reg and reg[0]["status"] == "WARN" and "v7" in reg[0]["note"]


def test_record_appends_history_and_the_next_run_is_compared(tmp_path):
    p = tmp_path / "run.json"
    p.write_text(_sl(GOOD).model_dump_json(), encoding="utf-8")
    hist, log = tmp_path / "h.jsonl", tmp_path / "cost.jsonl"
    log.write_text(json.dumps({"video": "vid", "usd": 0.02, "cache": "miss", "status": "ok"}) + "\n" + json.dumps({"video": "vid", "usd": 0.0, "cache": "hit"}) + "\n", encoding="utf-8")
    run([p], tmp_path, None, hist, log, record=True)
    row = json.loads(hist.read_text(encoding="utf-8").splitlines()[0])
    assert row["values"]["video_covered"] == 0.81 and row["spend_for_video"] == {"usd": 0.02, "calls": 1, "cache_hits": 1, "errors": 0}
    worse = tmp_path / "worse.json"
    worse.write_text(_sl(GOOD[:5]).model_dump_json(), encoding="utf-8")
    assert any(c["check"].startswith("regression") for c in run([worse], tmp_path, None, hist, log, record=False)[0]["checks"])


def test_spend_without_a_log_is_zero(tmp_path):
    assert spend("vid", tmp_path / "none.jsonl")["usd"] == 0.0


def test_thresholds_keep_every_gold_backed_run_off_FAIL_and_catch_the_known_failure_shape():
    """The calibration pin: the tracked step lists that have human gold (demo/data, qa_suite fixtures) are not failures; one step for a 520 s video is."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    gold = root / "eval_data" / "gold"
    files = [*(root / "demo" / "data").glob("*.json"), *(root / "tests" / "fixtures" / "qa_suite").glob("steps_*.json")]
    checked = 0
    for f in files:
        if f.name == "manifest.json":
            continue
        sl = StepList.model_validate_json(f.read_text(encoding="utf-8"))
        if not (gold / f"{sl.video_id}.gold.json").exists():
            continue
        r = health(sl, f.name, gold_dir=gold)
        checked += 1
        assert r["verdict"] != "FAIL", (f.name, [c for c in r["checks"] if c["status"] == "FAIL"])
    assert checked >= 6
    assert health(_sl([_step(1, "only step", 0, 3)], dur=520), "bad.json", gold_dir=gold)["verdict"] == "FAIL"


def test_walk_rate_counts_steps_that_got_a_rectangle(tmp_path):
    from ingestion.eval.health import walk_rate
    rows = [{"step": 1, "needs": ["tool:Move"], "rect": [1, 2, 3, 4]}, {"step": 1, "needs": ["tool:Move"], "rect": None},          # two looks at one step: drawn at one is enough
            {"step": 2, "needs": ["menu:Add"], "rect": None}, {"step": 3, "needs": [], "rect": [1, 1, 1, 1]}]                       # step 3 has nothing findable: not counted
    p = tmp_path / "walk.json"
    p.write_text(json.dumps(rows), encoding="utf-8")
    assert walk_rate(p) == {"highlight_drawn": 0.5}
    r = health(_sl(GOOD), "w.json", gold_dir=tmp_path, walk=walk_rate(p))
    assert any(c["check"] == "highlight_drawn" and c["status"] == "INFO" for c in r["checks"])


def test_walk_rate_reports_right_place_with_its_chance_rate(tmp_path):
    from ingestion.eval.health import walk_rate
    rows = [{"step": 1, "needs": ["menu:Add"], "rect": [1, 1, 1, 1], "right_place": {"ok": True, "chance": 0.0}},
            {"step": 2, "needs": ["menu:Add"], "rect": [1, 1, 1, 1], "right_place": {"ok": False, "chance": 0.25}},
            {"step": 3, "needs": ["tab:Data"], "rect": [1, 1, 1, 1], "right_place": None}]               # a region hint: not checked
    p = tmp_path / "w.json"
    p.write_text(json.dumps(rows), encoding="utf-8")
    assert walk_rate(p) == {"highlight_drawn": 1.0, "highlight_right": 0.5, "highlight_right_chance": 0.125}
