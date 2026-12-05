"""The whole journey of a BRAND-NEW account, which is what a stranger (a professor) does: create an account, get content, ask, add a video, review, run a session. Off-screen, no network, no real model."""
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from app import demo_content  # noqa: E402
from app.db import Database  # noqa: E402
from app.pipeline import MAX_VIDEO_S, video_steps  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from ingestion.providers.fake import ScriptedProvider  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp):
    w = MainWindow(Database(":memory:"), sync=True)
    yield w
    w.close()
    w.db.close()


def register(w, email="prof@example.com"):
    w.login.name.setText("Professor")
    w.login.email.setText(email)
    w.login.password.setText("a-long-password-1")
    w.login.do_register()


def test_a_new_account_sees_a_welcome_with_three_ways_in_not_a_blank_list(win):
    register(win)
    assert win.current_screen() is win.home
    assert not win.home.empty.isHidden() and win.home.tutorials.isHidden()
    text = win.home.empty.text()
    assert "Add demo tutorials" in text and "Ask GuideWire" in text and "video link" in text
    for b in (win.home.ask_button, win.home.demo_button, win.home.new_button):
        assert b.isEnabled()


def test_add_demo_tutorials_gives_any_account_nine_tutorials_once(win):
    register(win)
    win.home.demo_button.click()
    assert win.home.tutorials.count() == 9 and win.home.empty.isHidden() and not win.home.tutorials.isHidden()
    win.home.demo_button.click()
    assert win.home.tutorials.count() == 9                                                              # clicking twice adds nothing
    assert win.home.selected_tutorial() is not None                                                      # something is selected, so Review and Start session just work
    other = win.accounts.register("second@example.com", "another-long-pw-1", "Second")
    assert demo_content.add_demo_tutorials(win.db, other.id) == 9 and len(win.db.list_tutorials(other.id)) == 9


def ask(win, text):
    """Type into the chat's message box and send it, as a person does."""
    win.ask_screen.composer.setPlainText(text)
    win.ask_screen.submit()


def latest_card(win):
    return win.ask_screen._cards[-1][0]


def test_the_whole_journey_ask_where_to_start_save_review_and_run_a_session(win):
    register(win)
    win.home.ask_button.click()
    assert win.current_screen() is win.ask_screen
    win.ask_screen.app.setCurrentText("maya")
    ask(win, "where do i start rigging in maya")
    assert win.ask_screen.last_steps is not None and len(win.ask_screen.last_steps.steps) == 21
    card = latest_card(win)
    assert not card.save_button.isHidden() and "21 steps" in card.findChildren(type(card.saved_label))[0].text()
    assert "/load" not in win.ask_screen.transcript_text()                                                # no terminal-only hint in the app
    card.save_button.click()
    assert card.save_button.isHidden() and "Saved as" in card.saved_label.text() and not card.open_button.isHidden()
    win.ask_screen.back_button.click()
    assert win.home.tutorials.count() == 1 and "Starter plan" in win.home.tutorials.item(0).text()
    win.home.review_button.click()
    assert win.current_screen() is win.review and win.review.list.count() == 21
    win.review.list.setCurrentRow(1)
    assert "Part of:" in win.review.detail.text()                                                         # the groups show in the app
    win.review.back_button.click()
    win.home.session_button.click()
    assert win.current_screen() is win.session
    win.session.start_button.click()
    win.session.done_button.click()
    assert "1 of 21 steps done" in win.session.progress.text()


def test_saving_the_same_answer_twice_does_not_overwrite_the_first(win):
    register(win)
    win.home.ask_button.click()
    for _ in range(2):
        win.ask_screen.app.setCurrentText("blender")
        ask(win, "what should i do before rigging")
        latest_card(win).save_button.click()
    titles = [r["title"] for r in win.db.list_tutorials(win.user.id)]
    assert len(titles) == 2 and len(set(titles)) == 2 and any(t.endswith("(2)") for t in titles)


def test_a_question_about_a_chosen_tutorial_is_answered_from_its_steps_and_offers_no_save(win):
    register(win)
    win.home.demo_button.click()
    tid = next(r["id"] for r in win.db.list_tutorials(win.user.id) if r["title"].startswith("Blender 5.1 Basic Rigging"))
    win.home.ask_button.click()
    win.ask_screen.set_tutorials([(r["id"], r["title"]) for r in win.db.list_tutorials(win.user.id)], select=tid)
    win.ask_screen.app.setCurrentText("blender")
    ask(win, "what is he doing at 1:30")
    page = win.ask_screen.transcript_text()
    assert "s08" in page and "Object Mode" in page and not win.ask_screen._cards


def test_a_plain_how_to_question_without_the_ai_model_still_gets_steps_from_the_knowledge_base(win):
    register(win)
    win.home.ask_button.click()
    win.ask_screen.app.setCurrentText("maya")
    assert not win.ask_screen.use_model.isEnabled()                                                       # no AI model on this window: the toggle says so
    ask(win, "how do i bind my mesh in maya")
    assert "Smooth Bind" in win.ask_screen.transcript_text() and win.ask_screen.last_steps is not None


def test_ask_about_this_tutorial_from_a_session_opens_the_ask_screen_on_that_tutorial(win):
    register(win)
    win.home.demo_button.click()
    win.home.session_button.click()
    tid = win.session.tutorial_id
    win.session.ask_button.click()
    assert win.current_screen() is win.ask_screen and win.ask_screen.tutorial.currentData() == tid


# ------------------------------------------------------------------ a video link
def _meta(duration=300.0, privacy="public", title="A rigging video"):
    return lambda vid: SimpleNamespace(duration_s=duration, privacy_status=privacy, title=title)


def _step(goal, start, end):
    return {"goal": goal, "actions": [{"verb": "click", "ui_element": "Skeleton > Create Joints"}], "expected_state": [], "start_state": [], "video_start_s": start, "video_end_s": end,
            "result": "done", "how_to": [], "check": [], "confidence": 0.8, "kind": "mechanics"}


def _good_provider():
    return ScriptedProvider([{"steps": [_step("Create the hip joint", "00:05", "00:15"), _step("Create the knee joint", "00:20", "00:30")]},
                             {"groups": [{"label": "Create the leg joints", "step_ids": ["s01", "s02"]}]}])


def test_a_video_link_becomes_grouped_steps_and_opens_in_the_editor(win):
    register(win)
    from app.pipeline import video_steps as vs
    win.new_tutorial.video_runner = lambda url, app, status: vs(url, app, provider_factory=_good_provider_once(), fetch_meta=_meta(), on_status=status)
    win.home.new_button.click()
    win.new_tutorial.app.setCurrentText("maya")
    win.new_tutorial.text.setPlainText("please use https://www.youtube.com/watch?v=AAAAAAAAAAA thanks")
    win.new_tutorial.create_button.click()
    assert win.current_screen() is win.review and win.review.list.count() == 2
    assert win.review.title.text().count("A rigging video") == 1                                           # the video's own title
    win.review.list.setCurrentRow(0)
    assert "Part of: Create the leg joints" in win.review.detail.text()
    win.review.save_button.click()
    saved = win.db.list_tutorials(win.user.id)
    assert len(saved) == 1
    assert saved[0]["source_url"] == "https://www.youtube.com/watch?v=AAAAAAAAAAA"                         # the link is kept: the session needs it to show the video


def _good_provider_once():
    p = _good_provider()
    return lambda: p


def test_video_steps_reports_each_failure_in_plain_words_and_never_raises():
    link = "https://www.youtube.com/watch?v=AAAAAAAAAAA"
    r = video_steps(link, "maya")                                                                          # no AI model configured
    assert r.steps is None and "AI gateway" in r.message
    r = video_steps("this is not a link", "maya", provider_factory=_good_provider_once(), fetch_meta=_meta())
    assert r.steps is None and "does not look like a YouTube link" in r.message
    r = video_steps(link, "maya", provider_factory=_good_provider_once(), fetch_meta=_meta(privacy="private"))
    assert r.steps is None and "'private'" in r.message
    r = video_steps(link, "maya", provider_factory=_good_provider_once(), fetch_meta=_meta(duration=MAX_VIDEO_S + 60))
    assert r.steps is None and "minutes long" in r.message
    r = video_steps(link, "nuke", provider_factory=_good_provider_once(), fetch_meta=_meta())
    assert r.steps is None and "Unknown application" in r.message

    def no_key():
        raise RuntimeError("The AI model is not set up on this computer: put GEMINI_API_KEY in the .env file.")
    r = video_steps(link, "maya", provider_factory=no_key, fetch_meta=_meta())
    assert r.steps is None and "GEMINI_API_KEY" in r.message
    r = video_steps(link, "maya", provider_factory=lambda: ScriptedProvider([RuntimeError("down")]), fetch_meta=_meta())
    assert r.steps is None and "could not be read right now" in r.message


def test_video_steps_still_works_without_the_youtube_key_and_keeps_the_steps_if_grouping_fails():
    def no_meta(vid):
        raise RuntimeError("YOUTUBE_API_KEY is not set")
    p = ScriptedProvider([{"steps": [_step("Create the hip joint", "00:05", "00:15"), _step("Create the knee joint", "00:20", "00:30")]}, RuntimeError("grouping down")])
    r = video_steps("https://youtu.be/AAAAAAAAAAA", "maya", provider_factory=lambda: p, fetch_meta=no_meta)
    assert r.steps is not None and len(r.steps.steps) == 2 and any("could not be grouped" in n for n in r.notes)
    assert r.steps.source_type == "youtube" and "Drafted automatically" in r.notes[0]


def test_the_default_video_model_says_plainly_when_no_key_is_set(monkeypatch):
    import dotenv

    from app.pipeline import default_video_provider
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        default_video_provider()


def test_without_any_model_a_pasted_link_still_gets_the_old_message(win):
    register(win)
    win.home.new_button.click()
    win.new_tutorial.text.setPlainText("https://youtu.be/abc123")
    win.new_tutorial.create_button.click()
    assert win.current_screen() is win.new_tutorial and "AI gateway" in win.new_tutorial.message.text()


def test_a_houdini_video_gets_a_second_look_at_a_long_gap_and_maya_does_not():
    """2026-11-22: Houdini videos get the gap pass (docs/extraction_v11_report_2026-11-22.md, Houdini section); since 2026-11-25 Maya and Houdini use prompt v15 and Blender v14."""
    link = "https://www.youtube.com/watch?v=AAAAAAAAAAA"
    first = {"steps": [_step("Create the Skeleton node", "00:05", "00:15"), _step("Add a Merge node", "02:00", "02:10")]}       # 1:45 with no step between them
    clip = {"steps": [_step("Press F to enter Modify mode", "00:20", "00:22")]}
    hou = ScriptedProvider([first, clip, {"groups": []}])
    r = video_steps(link, "houdini", provider_factory=lambda: hou, fetch_meta=_meta())
    assert r.steps.prompt_version == "v15" and [s.goal for s in r.steps.steps] == ["Create the Skeleton node", "Press F to enter Modify mode", "Add a Merge node"]
    assert hou.calls[1]["video_url"].endswith("#t=12,123")                    # the clip: the stretch 0:15 to 2:00 with 3 s each side
    maya = ScriptedProvider([first, {"groups": []}])
    r = video_steps(link, "maya", provider_factory=lambda: maya, fetch_meta=_meta())
    assert r.steps.prompt_version == "v15" and len(r.steps.steps) == 2 and not any("#t=" in (c["video_url"] or "") for c in maya.calls)


def test_a_failed_second_look_keeps_the_houdini_steps():
    link = "https://www.youtube.com/watch?v=AAAAAAAAAAA"
    first = {"steps": [_step("Create the Skeleton node", "00:05", "00:15"), _step("Add a Merge node", "02:00", "02:10")]}
    p = ScriptedProvider([first, RuntimeError("quota"), {"groups": []}])
    r = video_steps(link, "houdini", provider_factory=lambda: p, fetch_meta=_meta())
    assert r.steps is not None and len(r.steps.steps) == 2 and any("could not be made" in w for w in r.steps.warnings)


def test_a_houdini_label_houdini_does_not_have_is_corrected_from_the_clip():
    link = "https://www.youtube.com/watch?v=AAAAAAAAAAA"
    bad = {**_step("Configure controls on APEX Configure Controls", "00:05", "00:15"),
           "how_to": [{"text": "Set Target Pattern to point* on configurecontrols1.", "support": "shown", "evidence": "x"}]}
    p = ScriptedProvider([{"steps": [bad]}, {"seen": True, "label": "Group", "value": "point*", "evidence": "the Group field holds point*"}, {"groups": []}])
    r = video_steps(link, "houdini", provider_factory=lambda: p, fetch_meta=_meta())
    s = r.steps.steps[0]
    assert s.how_to[0].text == "Set Group to point* on configurecontrols1." and any(f.startswith("label corrected by a second look") for f in s.flags)
    assert not any("is not a parameter of" in f for f in s.flags) and p.calls[1]["video_url"].endswith("#t=2,18")


def test_a_video_step_with_several_how_to_lines_becomes_finer_steps_grouped_by_its_goal_without_a_grouping_call():
    """2026-11-23: every how-to line is its own step (the line word for word); the original goal is the group; the model is not asked to group again."""
    two = _step("Create the hip joint", "00:05", "00:15")
    two["how_to"] = [{"text": "Open the Skeleton menu.", "support": "shown"}, {"text": "Choose Create Joints and click once.", "support": "shown"}]
    two["actions"] = [{"verb": "open_menu", "ui_element": "Skeleton"}, {"verb": "click", "ui_element": "Skeleton > Create Joints"}]
    p = ScriptedProvider([{"steps": [two, _step("Create the knee joint", "00:20", "00:30")]}])
    r = video_steps("https://youtu.be/AAAAAAAAAAA", "maya", provider_factory=lambda: p, fetch_meta=_meta())
    assert [s.goal for s in r.steps.steps] == ["Open the Skeleton menu.", "Choose Create Joints and click once.", "Create the knee joint"]
    assert [s.group for s in r.steps.steps][:2] == ["Create the hip joint"] * 2 and r.steps.steps[2].group is None
    assert not any("could not be grouped" in n for n in r.notes)
    off = video_steps("https://youtu.be/AAAAAAAAAAA", "maya", provider_factory=lambda: ScriptedProvider([{"steps": [two]}, RuntimeError("x")]), fetch_meta=_meta(), split=False)
    assert [s.goal for s in off.steps.steps] == ["Create the hip joint"]


def test_a_long_video_can_be_read_one_part_at_a_time():
    from app.pipeline import parse_clock
    assert parse_clock("12:30") == 750 and parse_clock("1:02:03") == 3723 and parse_clock("90") == 90 and parse_clock("  ") is None
    with pytest.raises(ValueError):
        parse_clock("abc")
    link = "https://www.youtube.com/watch?v=AAAAAAAAAAA"
    long = _meta(duration=MAX_VIDEO_S * 2)
    r = video_steps(link, "maya", provider_factory=_good_provider_once(), fetch_meta=long)
    assert r.steps is None and "Fill in From and To" in r.message
    r = video_steps(link, "maya", provider_factory=_good_provider_once(), fetch_meta=long, start_s=0, end_s=MAX_VIDEO_S + 60)
    assert r.steps is None and "make From and To closer" in r.message
    r = video_steps(link, "maya", provider_factory=_good_provider_once(), fetch_meta=long, start_s=600, end_s=610)
    assert r.steps is None and "at least 30 seconds" in r.message
    r = video_steps(link, "maya", provider_factory=_good_provider_once(), fetch_meta=long, start_s=600, end_s=1200)
    assert r.steps is not None and any("10:00 to 20:00" in n for n in r.notes)


def test_the_video_can_be_shown_and_its_start_and_end_set_from_where_it_is_playing(win, monkeypatch):
    import app.ui.player as player_module
    from PyQt6.QtWidgets import QWidget

    class Fake(QWidget):
        def __init__(self, web=True):
            super().__init__()
            self.now, self.showing_video, self.problem = 754.0, True, None

        def set_video(self, vid, url, start=0.0):
            self.showing_video = vid is not None

        def current_time(self, cb):
            cb(self.now if self.showing_video else None)
    monkeypatch.setattr(player_module, "VideoPlayer", Fake)
    s = win.new_tutorial
    s.show_preview()
    assert "Paste a YouTube link" in s.message.text() and not s.preview_box.isVisibleTo(s)
    s.text.setPlainText("https://www.youtube.com/watch?v=AAAAAAAAAAA")
    s.show_preview()
    assert s.preview_box.isVisibleTo(s) and s.start_button.isEnabled()
    s.start_button.click()
    s.player.now = 3725.0
    s.end_button.click()
    assert (s.part_from.text(), s.part_to.text()) == ("12:34", "1:02:05")
    s.back_button.click()
    assert not s.preview_box.isVisibleTo(s) and not s.player.showing_video


def test_a_video_longer_than_the_limit_shows_the_player_to_pick_a_part_and_the_boxes_are_checked(win, monkeypatch):
    import app.ui.player as player_module
    from PyQt6.QtWidgets import QWidget

    class Fake(QWidget):
        def __init__(self, web=True):
            super().__init__()
            self.showing_video, self.problem = True, None

        def set_video(self, vid, url, start=0.0):
            pass
    monkeypatch.setattr(player_module, "VideoPlayer", Fake)
    s = win.new_tutorial
    s.text.setPlainText("https://www.youtube.com/watch?v=AAAAAAAAAAA")
    s.video_runner = lambda url, app, status, **part: video_steps(url, app, provider_factory=_good_provider_once(), fetch_meta=_meta(duration=48 * 60), on_status=status, **part)
    s.create_button.click()
    assert s.preview_box.isVisibleTo(s) and "48 minutes long" in s.preview_hint.text()
    s.part_from.setText("10:00")
    s.part_to.setText("40:00")
    assert "too long" in s.part_summary.text() and s.part_summary.objectName() == "error"
    s.part_to.setText("30:00")
    assert "20.0 minutes" in s.part_summary.text() and s.part_summary.objectName() == "hint"
