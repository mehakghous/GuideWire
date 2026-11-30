"""Ask the questions a learner asks about a step, on a saved tutorial, the way the session screen does (a StepPosition, the model on or off), and print the answers to read.

    python scripts/session_question_eval.py --db local_data/tester_copy.sqlite --tutorial 2 --steps 5,12,20 [--model] [--video-recheck]

A live run with --model makes paid calls (the cost guard's ceiling applies). Nothing is saved. The questions are generic, so they test the answer's grounding in the step, not one video."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ask import Asker, StepPosition  # noqa: E402
from app.db import Database  # noqa: E402

QUESTIONS = [
    ("why", "why do I need to do this?"),
    ("what", "what does this actually do?"),
    ("how", "how do I do this step?"),
    ("where", "where do I find that in the program?"),
    ("alternative", "is there another way to do this?"),
    ("shortcut", "is there a shortcut for this?"),
    ("nothing", "I did it but nothing happened, what is wrong?"),
    ("said", "what does he say at this point in the video?"),
    ("worked", "how do I know it worked?"),
    ("undo", "I made a mistake, how do I undo this?"),
    ("before", "what did I do in the previous step?"),
    ("confused", "I'm lost"),
    ("version", "will this work in an older version?"),
    ("term", "what does that word in the step mean?"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="local_data/tester_copy.sqlite")
    ap.add_argument("--tutorial", type=int, required=True)
    ap.add_argument("--steps", default="3", help="comma-separated step numbers to ask on")
    ap.add_argument("--model", action="store_true", help="use the AI model (paid)")
    ap.add_argument("--only", default="", help="comma-separated question kinds")
    a = ap.parse_args()
    db = Database(a.db)
    sl, title, url = _load(db, a.tutorial)
    factory = None
    if a.model:
        from app.ask import default_model_factory
        factory = default_model_factory
    asker = Asker(model_factory=factory)
    only = {k for k in a.only.split(",") if k}
    for n in (int(x) for x in a.steps.split(",")):
        st = sl.steps[n - 1]
        print(f"\n=== step {n}: {st.goal}\n    why={st.why!r}\n    how={[h.text for h in st.how_to][:3]}")
        pos = StepPosition(current=n, done=tuple(range(1, n)))
        for kind, q in QUESTIONS:
            if only and kind not in only:
                continue
            t = time.time()
            out = asker.ask(q, "blender", tutorial=sl, title=title, url=url, use_model=a.model, position=pos)
            print(f"\n[{kind}] {q}\n  ({out.route}, {time.time() - t:.1f}s)\n  " + out.text.replace("\n", "\n  "))
    return 0


def _load(db, tid):
    from shared.step_record import StepList
    row = db.conn.execute("select title, app, source_type, source_url from tutorial where id = ?", (tid,)).fetchone()
    steps = [st for _sid, st in db.get_steps(tid)]
    return StepList(source_type=row["source_type"] if row["source_type"] in ("youtube", "text", "manual", "transcript") else "youtube", app=row["app"], title=row["title"], steps=steps), row["title"], row["source_url"]


if __name__ == "__main__":
    raise SystemExit(main())
