"""Questions inside a session (audit S-9, A-1): answered about the step the learner is on, knowing what came before and what the screen showed, and a question never moves the learner."""
from app.ask import COMMAND_REPLY, Asker, StepPosition, is_progress_command
from ingestion.answer_model import build_prompt
from ingestion.session import Session
from shared.step_record import HowTo, Step, StepList


def tutorial(n=6):
    steps = [Step(id=f"s{i}", order=i, goal=f"Do thing number {i}", why=f"Because thing {i} is needed later", video_start_s=60 * i, how_to=[HowTo(text=f"Click thing {i}", support="said")],
                  check=[HowTo(text=f"You see thing {i}", support="said")]) for i in range(1, n + 1)]
    return StepList(source_type="youtube", app="blender", title="Rig a leg", steps=steps)


def test_the_answering_session_follows_the_learner():
    a = Asker()
    sl = tutorial()
    a.ask("what is this tutorial", "blender", tutorial=sl, title="Rig a leg", position=StepPosition(current=4, done=(1, 2, 3), skipped=()))
    s = a._svc.session
    assert s.current == "s4" and [s.status[f"s{i}"] for i in range(1, 7)] == ["done", "done", "done", "pending", "pending", "pending"]
    a.ask("what is this tutorial", "blender", tutorial=sl, title="Rig a leg", position=StepPosition(current=2, done=(1,), skipped=(3,)))
    assert s.current == "s2" and s.status["s3"] == "skipped" and s.status["s4"] == "pending"      # the learner went back: it follows, on every question


def test_a_why_question_is_about_the_step_the_learner_is_on():
    a = Asker()
    out = a.ask("why do I need this?", "blender", tutorial=tutorial(), title="Rig a leg", position=StepPosition(current=4, done=(1, 2, 3)))
    assert "thing number 4" in out.text or "thing 4" in out.text
    assert "thing number 2" not in out.text


def test_commands_typed_as_questions_are_never_carried_out_from_there():
    a = Asker()
    pos = StepPosition(current=3, done=(1, 2))
    for text in ("done", "skip this step", "next", "go to step 5"):
        assert is_progress_command(text)
        out = a.ask(text, "blender", tutorial=tutorial(), title="t", position=pos)
        assert out.text == COMMAND_REPLY
    assert a._svc is None                                           # no answering session was even made
    assert not is_progress_command("why do I press Tab?") and not is_progress_command("what does he do at 2:30")


def test_the_ask_screen_is_unchanged_without_a_position():
    a = Asker()
    out = a.ask("next", "blender", tutorial=tutorial(), title="t")
    assert out.text != COMMAND_REPLY                                # the Ask screen has no session to protect


def test_the_screen_note_reaches_the_model_prompt():
    sess = Session(app="blender")
    sess.load(tutorial())
    sess.screen_note = "Edit Mode is on but nothing is selected."
    _sys, prompt, _e = build_prompt("why is nothing highlighted", "blender", sess)
    assert "LAST SAW ON THE LEARNER'S SCREEN" in prompt and "nothing is selected" in prompt
    sess.screen_note = None
    assert "LAST SAW" not in build_prompt("hi", "blender", sess)[1]


def test_loading_a_new_tutorial_forgets_the_old_screen_note():
    sess = Session(app="blender")
    sess.load(tutorial())
    sess.screen_note = "old"
    sess.load(tutorial())
    assert sess.screen_note is None
