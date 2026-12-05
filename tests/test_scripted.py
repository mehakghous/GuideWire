"""Scripted-truth scorer: one-to-one matching by operation and time (no model, no network)."""
from ingestion.eval.scripted import SLOT_S, layout, make_scripts, produced, score, totals


def test_score_is_one_to_one_and_names_the_misses():
    truth = ["transform.move", "transform.move", "mode.enter_edit"]
    r = score(truth, [("transform.move", 0.0), ("mode.enter_edit", 2 * SLOT_S), ("select.object", SLOT_S)])
    assert (r["matched"], r["produced"], r["missed"]) == (2, 3, ["transform.move"])
    assert totals([r]) == {"recall": 0.667, "precision": 0.667, "timing": 1.0, "steps": 3}


def test_a_right_operation_at_the_wrong_time_does_not_match():
    assert score(["transform.move"] + ["history.undo"] * 5, [("transform.move", 5 * SLOT_S)])["matched"] == 0


def test_scripts_are_repeatable_and_never_repeat_an_operation_back_to_back():
    a = make_scripts()
    assert a == make_scripts() and all(x != y for s in a.values() for x, y in zip(s, s[1:]))


def test_the_real_route_reads_a_plain_instruction_at_its_slot():
    text, dur = layout(["Press R to rotate it.", "Okay."])
    assert ("transform.rotate", 0.0) in produced(text, dur)
