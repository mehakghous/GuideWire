"""Scripted-truth benchmark (Blender, text route): the answer is known because the tutorial is built from it, not marked by a person.

  1. a script is a list of Blender operations (ids from ingestion/catalog.py), the TRUTH;
  2. Gemini, which has never seen the matcher's patterns, writes what a tutorial presenter would SAY for each operation (cached in eval_data/scripted/narration.json, so a re-run costs nothing);
  3. the narration is laid out on a timeline, one slot per step, and fed to ingest_transcript, the real rules route;
  4. the steps it returns are matched one-to-one to the truth by operation id and time.

This is ACCURACY against known truth, but only for the 14 operations the Blender route knows, in clean synthetic narration. It says whether the route reads language it
should understand; it does not say how it copes with real, messy tutorials. Read it next to the proxy checks, never as one overall accuracy.
    python -m ingestion.eval.scripted --generate [--key default]   (calls Gemini once per script, through the cost guard)
    python -m ingestion.eval.scripted                          (scores the stored narration, no model)
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from ingestion.catalog import BY_ID
from ingestion.transcript_ingest import ingest_transcript

DIR = Path(__file__).resolve().parents[2] / "eval_data" / "scripted"
SLOT_S, TOLERANCE_S = 12.0, 6.0
OPS = [o for o in BY_ID if not o.startswith("trouble.") and o not in ("mode.toggle", "mode.multi_edit")]     # the ones a plain instruction names


def make_scripts(n: int = 12, length: int = 7, seed: int = 7) -> dict[str, list[str]]:
    rng, out = random.Random(seed), {}
    for i in range(n):
        seq: list[str] = []
        while len(seq) < length:
            op = rng.choice(OPS)
            if not seq or op != seq[-1]:
                seq.append(op)
        out[f"script{i + 1:02d}"] = seq
    return out


def layout(lines: list[str]) -> tuple[str, float]:
    return "\n".join(f"[{i * SLOT_S:g}s] {t}" for i, t in enumerate(lines)), len(lines) * SLOT_S


def produced(text: str, duration: float) -> list[tuple[str, float]]:
    res = ingest_transcript(text, duration_s=duration)
    out = []
    for s in res.steplist.steps if res.steplist else []:
        op = next((r.split(":", 1)[1].split("@")[0] for r in s.source_refs if r.startswith("catalog:")), None)
        if op and s.video_start_s is not None:
            out.append((op, s.video_start_s))
    return out


def score(truth: list[str], got: list[tuple[str, float]]) -> dict:
    """One-to-one: a produced step matches the unused truth step with the same operation whose slot starts within TOLERANCE_S of it."""
    used, hit, timed = set(), 0, 0
    for op, t in got:
        for i, o in enumerate(truth):
            if i not in used and o == op and abs(t - (i * SLOT_S)) <= TOLERANCE_S + SLOT_S / 2:
                used.add(i)
                hit += 1
                timed += abs(t - i * SLOT_S) <= TOLERANCE_S
                break
    return {"truth": len(truth), "produced": len(got), "matched": hit, "timed": timed, "missed": [truth[i] for i in range(len(truth)) if i not in used]}


def totals(rows: list[dict]) -> dict:
    t, p, m, tm = (sum(r[k] for r in rows) for k in ("truth", "produced", "matched", "timed"))
    return {"recall": round(m / t, 3) if t else None, "precision": round(m / p, 3) if p else None, "timing": round(tm / m, 3) if m else None, "steps": t}


def generate(scripts: dict[str, list[str]], key: str = "default") -> dict[str, list[str]]:
    from ingestion.budget import BudgetedProvider, api_key_for
    from ingestion.providers.gemini import GeminiProvider
    prov = BudgetedProvider(GeminiProvider(api_key=api_key_for(key)), label=key)
    out = {}
    for name, ops in scripts.items():
        todo = [{"n": i + 1, "do": BY_ID[o].title + ": " + BY_ID[o].clause.goal} for i, o in enumerate(ops)]
        r = prov.generate_json(
            system="You write the spoken narration of a Blender screen-recording tutorial. Plain, natural speech, as a presenter would say it while doing the action.",
            prompt="For each numbered action write ONE or TWO spoken sentences telling the viewer to do it (or saying what you are doing). Vary the wording like a real presenter; "
                   "you may name keys or menus. Do not number the lines or mention these instructions. Return one line per action, in order.\n" + json.dumps(todo),
            schema={"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string"}}}, "required": ["lines"]})
        lines = [str(x) for x in r["lines"]]
        if len(lines) == len(ops):
            out[name] = lines
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--generate", action="store_true")
    ap.add_argument("--key", default="default")
    ap.add_argument("--set", default="", help="name of a separate set (own scripts and narration files), e.g. heldout, so a set is never tuned against")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    DIR.mkdir(parents=True, exist_ok=True)
    pre = f"{a.set}." if a.set else ""
    sp, np_ = DIR / f"{pre}scripts.json", DIR / f"{pre}narration.json"
    if a.generate or not sp.exists():
        sp.write_text(json.dumps(make_scripts(seed=a.seed), indent=1), encoding="utf-8")
    scripts = json.loads(sp.read_text(encoding="utf-8"))
    if a.generate:
        np_.write_text(json.dumps(generate(scripts, a.key), indent=1), encoding="utf-8")
    nar = json.loads(np_.read_text(encoding="utf-8"))
    rows = []
    for name, lines in nar.items():
        text, dur = layout(lines)
        r = score(scripts[name], produced(text, dur))
        rows.append(r)
        print(f"{name}: matched {r['matched']}/{r['truth']}  produced {r['produced']}  missed {r['missed']}")
    print("ACCURACY vs scripted truth (Blender text route, 14-operation catalogue):", totals(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
