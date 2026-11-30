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
    a.ask("hello there", "blender", tutorial=sl, title="Rig a leg", position=StepPosition(current=4, done=(1, 2, 3), skipped=()))
    s = a._svc.session
    assert s.current == "s4" and [s.status[f"s{i}"] for i in range(1, 7)] == ["done", "done", "done", "pending", "pending", "pending"]
    a.ask("hello there", "blender", tutorial=sl, title="Rig a leg", position=StepPosition(current=2, done=(1,), skipped=(3,)))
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


# ---- plain answers from the step itself when the AI model is off (app/step_help.py)
from app.step_help import answer as step_answer  # noqa: E402
from app.step_help import kind_of  # noqa: E402


def rich():
    sl = tutorial(4)
    s = sl.steps[2]
    s.why = None
    s.evidence = ["now set the roll to ninety"]
    s.alternatives = []
    s.actions = []
    return sl


def test_everyday_questions_are_read_for_what_they_ask():
    for text, kind in [("why do I need to do this?", "why"), ("how do I do this step?", "how"), ("is there another way to do this?", "alternative"), ("is there a shortcut for this?", "shortcut"),
                       ("what does he say at this point in the video?", "said"), ("how do I know it worked?", "worked"), ("I'm lost", "lost"), ("where do I find that?", "where"),
                       ("what did I do in the previous step?", "before")]:
        assert kind_of(text) == kind, text
    for text in ("I made a mistake, how do I undo this?", "what does that word mean?", "will this work in an older version?", "I did it but nothing happened"):
        assert kind_of(text) is None, text                           # these are left to the rules route or the model


def test_step_answers_come_from_the_step_and_say_what_is_missing_in_plain_words():
    sl = rich()
    why = step_answer("why", sl, 3)
    assert "does not say why" in why and "Do thing number 2" in why and "Privacy" in why        # the previous step, and what the learner can do
    assert "At 03:00 he says" in step_answer("said", sl, 3) and "now set the roll" in step_answer("said", sl, 3)
    assert step_answer("alternative", sl, 3).startswith("The tutorial shows one way")
    assert "In the video" not in step_answer("how", sl, 3) and "1. Click thing 3." in step_answer("how", sl, 3)
    assert "You see thing 3" in step_answer("worked", sl, 3)
    assert step_answer("before", sl, 1) == "This is the first step, so there is nothing before it."
    for kind in ("why", "how", "alternative", "shortcut", "said", "worked", "lost", "where", "what", "before"):
        text = step_answer(kind, sl, 3)
        assert text and "documented" not in text and "my sources" not in text and "Error" not in text


def test_without_the_model_the_session_asker_answers_from_the_step():
    a = Asker()
    out = a.ask("is there a shortcut for this?", "blender", tutorial=rich(), title="t", position=StepPosition(current=3, done=(1, 2)))
    assert out.route == "step_help" and "does not mention a keyboard shortcut" in out.text and a._svc is None


def test_the_current_step_block_tells_the_model_what_the_tutorial_does_not_give():
    sess = Session(app="blender")
    sess.load(rich())
    sess.goto("s3")
    prompt = build_prompt("why do I need this?", "blender", sess)[1]
    assert "CURRENT STEP s3" in prompt and "THE TUTORIAL GIVES NO REASON" in prompt and "now set the roll to ninety" in prompt and "previous step s2" in prompt and "next step s4" in prompt


def test_when_the_model_says_it_is_not_in_the_tutorial_the_answer_starts_by_saying_so():
    from ingestion.answer_model import ModelAnswerer
    raw = {"answer": "Roll aligns the axes.", "grounding": "general_knowledge", "source_ids": [], "step_ids": [], "confidence": "medium", "in_tutorial": "no", "clarifying_question": None, "wants_steps": False}
    sess = Session(app="blender")
    sess.load(rich())
    from ingestion.answer_model import load_knowledge
    text = ModelAnswerer.to_bundle(raw, [], load_knowledge(), sess, "why").explanations[0].text
    assert text.startswith("The tutorial does not cover this.")
    raw["answer"] = "The tutorial does not say why. In general, roll aligns the axes."
    assert ModelAnswerer.to_bundle(raw, [], load_knowledge(), sess, "why").explanations[0].text.startswith("The tutorial does not say why.")
