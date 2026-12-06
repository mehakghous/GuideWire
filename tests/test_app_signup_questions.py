"""Creating an account: a second password, no nickname box for people who already have an account, and a few optional questions about the new learner that the app then uses."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app import profile


# ---------------------------------------------------------------- the answers (no Qt)
def test_only_valid_answers_are_kept():
    got = profile.clean({"level": "beginner", "apps": ["maya", "blender", "maya", "gimp"], "goal": "rigging", "style": "video", "extra": 1})
    assert got == {"level": "beginner", "apps": ["maya", "blender"], "goal": "rigging", "style": "video"}
    assert profile.clean({}) == {} and profile.clean({"level": "wizard", "apps": "blender", "goal": None, "style": 5}) == {}


def test_describe_says_it_in_one_line_and_is_empty_when_nothing_was_answered():
    assert profile.describe({"level": "beginner", "apps": ["blender", "maya"], "goal": "rigging"}) == "Beginner · Blender and Maya · learning rigging"
    assert profile.describe({"level": "advanced"}) == "Experienced"
    assert profile.describe({"goal": "exploring", "apps": ["houdini"]}) == "Houdini"
    assert profile.describe({}) == ""


def test_the_default_application_is_the_first_one_and_find_only_narrows_when_there_is_exactly_one():
    assert profile.default_app({"apps": ["maya", "blender"]}) == "maya" and profile.default_app({}) is None
    assert profile.only_app({"apps": ["maya"]}) == "maya" and profile.only_app({"apps": ["maya", "blender"]}) is None and profile.only_app({}) is None


def test_the_find_example_uses_the_learners_terms_and_is_the_old_sentence_when_nothing_was_answered():
    assert profile.search_example({}) == "What do you want to learn? e.g. I am a beginner and want to rig a leg with IK in Maya"
    assert profile.search_example({"level": "advanced", "goal": "animation", "apps": ["blender"]}) == "What do you want to learn? e.g. I am experienced and want to animate a character in Blender"


# ---------------------------------------------------------------- the window
pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication  # noqa: E402

from app.db import Database  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp):
    w = MainWindow(Database(":memory:"), show_welcome=True)
    w.show()
    yield w
    w.close()
    w.db.close()


def visible(widget, parent):
    return widget.isVisibleTo(parent)


# ---- the form
def test_the_form_starts_in_log_in_mode_without_the_nickname_or_a_second_password(win):
    lg = win.login
    assert lg.mode == "login" and lg.heading.text() == "Welcome back"
    assert not visible(lg.name, lg) and not visible(lg.confirm, lg)
    assert visible(lg.email, lg) and visible(lg.password, lg) and visible(lg.login_button, lg) and not visible(lg.register_button, lg)
    assert "Create an account" in lg.switch_button.text() and visible(lg.remember_box, lg)


def test_create_mode_adds_the_nickname_and_the_second_password_and_switching_back_removes_them(win):
    lg = win.login
    lg.email.setText("keep@x.com")
    lg.switch_button.click()
    assert lg.mode == "create" and lg.heading.text() == "Create your account"
    assert visible(lg.name, lg) and visible(lg.confirm, lg) and visible(lg.register_button, lg) and not visible(lg.login_button, lg) and not visible(lg.forgot_button, lg)
    assert "optional" in lg.name.placeholderText() and "already have an account" in lg.switch_button.text()
    lg.switch_button.click()
    assert lg.mode == "login" and not visible(lg.name, lg) and not visible(lg.confirm, lg) and visible(lg.login_button, lg)
    assert lg.email.text() == "keep@x.com"                              # what was typed in the email box is kept


def test_two_different_passwords_do_not_create_the_account(win):
    lg = win.login
    lg.set_mode("create")
    lg.email.setText("a@x.com")
    lg.password.setText("correct horse")
    lg.confirm.setText("correct horsx")
    lg.register_button.click()
    assert "do not match" in lg.message.text() and win.user is None and win.db.get_user_by_email("a@x.com") is None


def test_matching_passwords_create_the_account_and_the_nickname_is_optional(win):
    lg = win.login
    lg.set_mode("create")
    lg.email.setText("a@x.com")
    lg.password.setText("correct horse")
    lg.confirm.setText("correct horse")
    lg.register_button.click()                                         # no nickname typed
    assert win.user is not None and win.user.email == "a@x.com" and lg.confirm.text() == "" and lg.mode == "create"
    win.close()


def test_a_nickname_typed_in_create_mode_is_used_for_the_greeting(win):
    lg = win.login
    lg.set_mode("create")
    lg.name.setText("Mia")
    lg.email.setText("m@x.com")
    lg.password.setText("correct horse")
    lg.confirm.setText("correct horse")
    lg.do_register()
    win.onboarding.start_button.click()
    assert "Mia" in win.home.greeting.text()


def test_the_other_account_rules_still_apply_in_create_mode(win):
    lg = win.login
    lg.set_mode("create")
    lg.email.setText("short@x.com")
    lg.password.setText("short")
    lg.confirm.setText("short")
    lg.do_register()
    assert "at least 8" in lg.message.text() and win.user is None
    lg.email.setText("nonsense")
    lg.password.setText("correct horse")
    lg.confirm.setText("correct horse")
    lg.do_register()
    assert "valid email" in lg.message.text()


def test_enter_in_the_first_password_box_goes_on_to_the_second_when_creating_and_logs_in_otherwise(win):
    lg = win.login
    lg.set_mode("create")
    lg.password.returnPressed.emit()
    assert lg.mode == "create" and win.user is None                    # it moved on (to the second box), it did not try to register
    lg.set_mode("login")
    lg.email.setText("nobody@x.com")
    lg.password.setText("correct horse")
    lg.password.returnPressed.emit()
    assert "Incorrect email or password" in lg.message.text()


def test_the_old_way_of_registering_by_code_still_works_without_the_second_password(win):
    lg = win.login                                                      # log in mode: the second password is not on screen, so it is not asked for
    lg.email.setText("old@x.com")
    lg.password.setText("correct horse")
    lg.name.setText("Old")
    lg.do_register()
    assert win.user is not None and win.user.display_name == "Old"


def test_a_password_reset_hides_the_account_fields_and_going_back_restores_log_in_mode(win):
    lg = win.login
    lg.set_mode("create")
    lg.show_reset(True)
    assert lg.mode == "login" and visible(lg.reset_code, lg) and not visible(lg.name, lg) and not visible(lg.confirm, lg) and not visible(lg.password, lg) and not visible(lg.switch_button, lg)
    lg.show_reset(False)
    assert visible(lg.password, lg) and visible(lg.login_button, lg) and not visible(lg.reset_code, lg)


# ---- the questions
def sign_up(win, **fields):
    lg = win.login
    lg.set_mode("create")
    lg.email.setText(fields.get("email", "a@x.com"))
    lg.password.setText("correct horse")
    lg.confirm.setText("correct horse")
    lg.name.setText(fields.get("name", "Ann"))
    lg.do_register()


def test_a_new_account_goes_to_the_questions_first(win):
    sign_up(win)
    assert win.current_screen() is win.onboarding and win.onboarding.pages.currentIndex() == 0 and not win.sidebar.isVisibleTo(win)


def test_the_choices_are_single_or_several_and_unanswered_ones_are_left_out(win):
    ob = win.onboarding
    ob.level.buttons["beginner"].click()
    ob.level.buttons["advanced"].click()                                # one level only
    ob.apps.buttons["blender"].click()
    ob.apps.buttons["maya"].click()                                     # several applications
    assert ob.level.values() == ["advanced"] and ob.apps.values() == ["blender", "maya"]
    assert ob.answers() == {"level": "advanced", "apps": ["blender", "maya"]}          # goal and style were not answered
    ob.apps.buttons["blender"].click()
    ob.apps.buttons["maya"].click()
    assert ob.apps.values() == [] and "apps" not in ob.answers()


def test_next_skip_and_back_move_between_the_two_steps(win):
    ob = win.onboarding
    assert ob.pages.currentIndex() == 0
    ob.next_button.click()
    assert ob.pages.currentIndex() == 1
    ob.back_button.click()
    assert ob.pages.currentIndex() == 0
    ob.skip_button.click()
    assert ob.pages.currentIndex() == 1 and ob.answers() == {}


def test_finishing_stores_the_answers_with_the_other_choices_and_the_app_uses_them(win):
    sign_up(win)
    ob = win.onboarding
    ob.level.buttons["beginner"].click()
    ob.apps.buttons["maya"].click()
    ob.goal.buttons["rigging"].click()
    ob.style.buttons["quick"].click()
    ob.next_button.click()
    ob.start_button.click()
    prefs = win.accounts.preferences(win.user.id)
    assert prefs["level"] == "beginner" and prefs["apps"] == ["maya"] and prefs["goal"] == "rigging" and prefs["style"] == "quick" and prefs["onboarded"] is True
    assert win.current_screen() is win.home
    assert win.new_tutorial.app.currentText() == "maya" and win.ask_screen.app.currentText() == "maya" and win.find_screen.app.currentText() == "maya"
    assert "beginner" in win.find_screen.goal.placeholderText() and "rig a character" in win.find_screen.goal.placeholderText() and "Maya" in win.find_screen.goal.placeholderText()
    assert win.home.profile_label.isVisibleTo(win.home) and win.home.profile_label.text() == "Beginner · Maya · learning rigging"


def test_skipping_every_question_changes_nothing_and_shows_no_summary(win):
    sign_up(win)
    win.onboarding.skip_button.click()
    win.onboarding.start_button.click()
    prefs = win.accounts.preferences(win.user.id)
    assert not any(k in prefs for k in ("level", "apps", "goal", "style")) and prefs["onboarded"] is True
    assert not win.home.profile_label.isVisibleTo(win.home) and win.new_tutorial.app.currentText() == "blender"
    assert win.find_screen.goal.placeholderText().endswith("rig a leg with IK in Maya")


def test_one_learners_answers_do_not_leak_to_the_next_learner_on_the_same_computer(win):
    sign_up(win)
    win.onboarding.apps.buttons["houdini"].click()
    win.onboarding.goal.buttons["simulation"].click()
    win.onboarding.start_button.click()
    assert win.new_tutorial.app.currentText() == "houdini"
    win.on_logout()
    sign_up(win, email="b@x.com", name="Bo")
    win.onboarding.skip_button.click()
    win.onboarding.start_button.click()
    assert win.new_tutorial.app.currentText() == "blender" and not win.home.profile_label.isVisibleTo(win.home)
    assert win.find_screen.goal.placeholderText().endswith("in Maya")


def test_logging_in_again_applies_the_saved_answers_and_does_not_ask_again(win):
    sign_up(win)
    win.onboarding.level.buttons["intermediate"].click()
    win.onboarding.apps.buttons["blender"].click()
    win.onboarding.apps.buttons["houdini"].click()
    win.onboarding.start_button.click()
    win.on_logout()
    lg = win.login
    lg.email.setText("a@x.com")
    lg.password.setText("correct horse")
    lg.do_login()
    assert win.current_screen() is win.home                              # the questions are not shown a second time
    assert win.home.profile_label.text() == "Some experience · Blender and Houdini"
    assert win.new_tutorial.app.currentText() == "blender" and win.find_screen.app.currentText() == "(from my words)" or win.find_screen.app.currentIndex() == 0


def test_a_hand_edited_or_old_preference_cannot_break_the_screens(win):
    sign_up(win)
    win.accounts.set_preferences(win.user.id, level="wizard", apps="blender", goal=42, style=["x"], onboarded=True)
    win._apply_profile()
    assert win.new_tutorial.app.currentText() == "blender" and not win.home.profile_label.isVisibleTo(win.home)


def test_the_questions_screen_remembers_earlier_answers_when_it_is_shown_again(win):
    ob = win.onboarding
    ob.load({"level": "advanced", "apps": ["maya"], "goal": "animation", "style": "video"})
    assert ob.level.values() == ["advanced"] and ob.apps.values() == ["maya"] and ob.goal.values() == ["animation"] and ob.style.values() == ["video"] and ob.pages.currentIndex() == 0
    ob.load({})
    assert ob.answers() == {}
