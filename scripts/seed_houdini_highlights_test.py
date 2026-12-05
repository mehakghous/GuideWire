"""Seed a separate test database for trying the Houdini highlights by hand. Offline; touches no existing database.

    python scripts/seed_houdini_highlights_test.py
    $env:GUIDEWIRE_DB = "local_data/houdini_highlights_test.sqlite"; python -m app.ui.main_window

It adds one Houdini tutorial of five steps (the first goes inside geo1: a freshly opened scene shows /obj, not the nodes inside it) that match the scene made by scripts/make_houdini_test_scene.py (box1, packfolder1, skeleton1 in /obj/geo1).
The test account's email and password are written to local_data/houdini_highlights_test_login.txt (git-ignored).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.accounts import AccountError, Accounts  # noqa: E402
from app.db import Database  # noqa: E402
from shared.step_record import Action, HowTo, Step, StepList  # noqa: E402

DB = ROOT / "local_data" / "houdini_highlights_test.sqlite"
LOGIN = ROOT / "local_data" / "houdini_highlights_test_login.txt"
EMAIL, PASSWORD = "houdini.highlights.test@example.com", "houdini-highlights-test-1"
TITLE = "Houdini highlight test (5 steps)"


def how(text: str) -> list[HowTo]:
    return [HowTo(text=text, support="said")]


STEPS = [
    Step(id="s00", order=1, goal="Go inside the geo1 node", how_to=how("Double-click geo1 in the network editor to go inside it."), actions=[Action(verb="select", ui_element="geo1")]),
    Step(id="s01", order=2, goal="Select the Pack Folder node", how_to=how("Click the packfolder1 node in the network editor."), actions=[Action(verb="select", ui_element="packfolder1")]),
    Step(id="s02", order=3, goal="Set Replace Method on Pack Folder", how_to=how("In the parameter pane, set Replace Method to Add and Replace."),
         actions=[Action(verb="set_value", ui_element="Replace Method", value="Add and Replace")]),
    Step(id="s03", order=4, goal="Open the Tab menu in the network editor", how_to=how("Hover the network editor and press Tab."), actions=[Action(verb="press_keys", keys=["Tab"])]),
    Step(id="s04", order=5, goal="Create a Skeleton Blend node", how_to=how("Press Tab, type Skeleton Blend, then click it in the list."), actions=[Action(verb="select", ui_element="Skeleton Blend")]),
]


def main() -> None:
    db = Database(DB)
    acc = Accounts(db)
    try:
        user = acc.register(EMAIL, PASSWORD, "Houdini highlights test")
    except AccountError:
        user = acc.login(EMAIL, PASSWORD)
    if TITLE not in {r["title"] for r in db.list_tutorials(user.id)}:
        db.save_tutorial(user.id, TITLE, StepList(app="houdini", title=TITLE, source_type="manual", steps=STEPS), source_type="manual", source_url=None)
        print("added:", TITLE)
    LOGIN.write_text(f"email: {EMAIL}\npassword: {PASSWORD}\n", encoding="utf-8")
    print("database:", DB, "\nlogin:", LOGIN)


if __name__ == "__main__":
    main()
