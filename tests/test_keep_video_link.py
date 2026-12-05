"""A tutorial made from a video keeps the video's link when it is saved (found 2026-11-29: tutorials made with New tutorial were saved without it, so a session could not show the video)."""
from app.db import Database
from app.step_editor import StepEditor
from shared.step_record import Step, StepList

LINK = "https://www.youtube.com/watch?v=PctSMB-RGsM"


def steps():
    return StepList(source_type="youtube", app="blender", title="Leg", steps=[Step(id="s1", order=1, goal="Add a bone")])


def test_the_editor_saves_the_link_and_a_later_edit_keeps_it():
    db = Database(":memory:")
    uid = db.add_user("a@x.com", b"h")
    ed = StepEditor(steps(), source_url=LINK)
    tid = ed.save(db, uid)
    assert db.conn.execute("select source_url from tutorial where id=?", (tid,)).fetchone()[0] == LINK
    again = StepEditor.from_db(db, uid, tid)
    assert again.source_url == LINK
    again.edit_goal("s1", "Add a single bone")
    again.save(db, uid)
    assert db.conn.execute("select source_url from tutorial where id=?", (tid,)).fetchone()[0] == LINK          # saving the edit does not drop it


def test_a_tutorial_saved_without_a_link_gets_one_when_the_editor_has_it():
    db = Database(":memory:")
    uid = db.add_user("a@x.com", b"h")
    tid = StepEditor(steps()).save(db, uid)
    assert db.conn.execute("select source_url from tutorial where id=?", (tid,)).fetchone()[0] is None
    ed = StepEditor.from_db(db, uid, tid)
    ed.source_url = LINK
    ed.save(db, uid)
    assert db.conn.execute("select source_url from tutorial where id=?", (tid,)).fetchone()[0] == LINK
    ed2 = StepEditor.from_db(db, uid, tid)
    ed2.source_url = None
    ed2.save(db, uid)
    assert db.conn.execute("select source_url from tutorial where id=?", (tid,)).fetchone()[0] == LINK          # a missing link in the editor never erases a stored one
