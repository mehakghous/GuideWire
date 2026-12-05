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


def test_widened_phrasings_are_read_and_descriptions_still_are_not():
    from ingestion.transcript_ingest import choose_ops
    ids = lambda t: [o.id for o, _ in choose_ops(t)]       # noqa: E731
    assert ids("press ctrl j to join these selected objects into one") == ["object.join"]
    assert ids("let's redo that last action using shift ctrl z") == ["history.redo"]
    assert ids("tab back into edit mode so we can tweak it") == ["mode.enter_edit"]
    assert ids("head back into object mode once again") == ["mode.enter_object"]
    assert ids("because these two vertices belong to separate objects blender restricts me") == []


def test_rigging_apps_use_feature_ids_and_the_route_returns_them():
    from ingestion.eval.scripted import describe, ops_for
    ids = ops_for("maya")
    assert len(ids) > 100 and ids == sorted(ids) and describe("maya", ids[0])
    text, dur = layout(["Let's create an IK handle on the leg.", "Okay."])
    assert all(isinstance(o, str) and o.split("-")[0].isalpha() for o, _ in produced(text, dur, "maya"))


def test_author_phrases_name_real_features_and_route_without_stealing_sourced_ones():
    import json
    from pathlib import Path
    from ingestion.features import load_catalog
    from ingestion.terms import _author_phrases, suggest_feature
    data = json.loads((Path(__file__).resolve().parents[1] / "knowledge" / "feature_phrases.json").read_text(encoding="utf-8"))
    assert data["tier"] == "author" and all(load_catalog().get(f) for f in data["features"])
    assert set(_author_phrases()) == set(data["features"]) and all(_author_phrases().values())
    assert suggest_feature("do the reverse foot setup on the leg", "maya") == "IKFK-08"
    assert suggest_feature("apply an euler filter", "maya") is None          # two features share this phrase: no guess
    assert suggest_feature("pick the second one", "maya") is None
