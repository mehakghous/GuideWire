"""The window works at every size: pages scroll instead of being cut off, wide pages become one column on a narrow window, and pages open at their top."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

import time  # noqa: E402

from PyQt6.QtWidgets import QApplication, QGridLayout, QScrollArea, QWidget  # noqa: E402

from app.db import Database  # noqa: E402
from app.ui.bento import AdaptiveColumns, PageStack, Tile, scroll_to_top  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def load_real_fonts() -> bool:
    """The offscreen test platform has no fonts, so text has no real size. The size tests use the app's real font (Segoe UI, on Windows) and are skipped where it is not there."""
    from PyQt6.QtGui import QFontDatabase
    if QFontDatabase.families():
        return True
    loaded = [QFontDatabase.addApplicationFont("C:/Windows/Fonts/" + f) for f in ("segoeui.ttf", "segoeuib.ttf", "segoeuil.ttf", "arial.ttf") if os.path.exists("C:/Windows/Fonts/" + f)]
    return any(i >= 0 for i in loaded)


@pytest.fixture
def real_fonts(qapp):
    if not load_real_fonts():
        pytest.skip("needs the app's real font (Segoe UI on Windows): the offscreen platform has no fonts to measure")


def pump(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()
        time.sleep(0.01)


@pytest.fixture
def win(qapp):
    w = MainWindow(Database(":memory:"))
    w.show()
    w.login.email.setText("p@x.com")
    w.login.password.setText("correct horse")
    w.login.name.setText("P")
    w.login.do_register()
    w.add_demo_tutorials()
    yield w
    w.close()
    w.db.close()


def screens(w):
    tid = w.db.list_tutorials(w.user.id)[0]["id"]
    w.open_session(tid)
    w.session.start_button.click()
    w.show_home()
    w.import_sample()
    return {"home": w.home, "session": w.session, "review": w.review, "ask": w.ask_screen, "find": w.find_screen, "history": w.history, "profile": w.profile,
            "new": w.new_tutorial, "privacy": w.privacy, "progress": w.progress_page, "paths": w.paths_page, "badges": w.badges_page, "login": w.login}


def area_of(w, screen):
    return screen.scroll if getattr(screen, "scrolls_itself", False) else w.stack._areas.get(screen)


# ---------------------------------------------------------------- the page stack
def test_screens_without_their_own_scrolling_sit_in_a_scroll_area_and_callers_still_see_the_screen(win):
    s = screens(win)
    for name in ("review", "ask", "history", "profile", "new", "privacy", "progress", "login"):
        assert isinstance(win.stack._areas[s[name]], QScrollArea), name
    for name in ("home", "session", "find"):
        assert s[name] not in win.stack._areas and getattr(s[name], "scrolls_itself", False), name
    for name, screen in s.items():
        win.stack.setCurrentWidget(screen)
        assert win.stack.currentWidget() is screen and win.current_screen() is screen, name
    assert win.stack.indexOf(s["profile"]) == win.stack.indexOf(win.stack._areas[s["profile"]]) >= 0


def test_the_stack_is_a_page_stack(win):
    assert isinstance(win.stack, PageStack)


def test_a_page_opens_at_its_top(win, qapp):
    win.resize(900, 600)
    pump(qapp)
    win.open_profile()
    pump(qapp)
    bar = win.stack._areas[win.profile].verticalScrollBar()
    assert bar.maximum() > 0                                           # the profile needs scrolling on this window
    bar.setValue(bar.maximum())
    win.show_home()
    win.open_profile()
    pump(qapp)
    assert bar.value() == 0


def test_home_session_and_find_open_at_their_top_whatever_was_scrolled_before(win, qapp):
    win.resize(900, 600)
    pump(qapp)
    win.show_home()
    pump(qapp)
    bar = win.home.scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    win.open_profile()
    win.show_home()
    pump(qapp)
    assert bar.value() == 0
    win.open_find()
    pump(qapp)
    find_bar = win.find_screen.scroll.verticalScrollBar()
    find_bar.setValue(find_bar.maximum())
    win.show_home()
    win.open_find()
    pump(qapp)
    assert find_bar.value() == 0
    tid = win.db.list_tutorials(win.user.id)[0]["id"]
    win.open_session(tid)
    pump(qapp)
    assert win.session.scroll.verticalScrollBar().value() == 0


def test_scroll_to_top_works_right_away_and_after_the_event_loop_turn(qapp):
    area = QScrollArea()
    content = QWidget()
    content.setMinimumHeight(2000)
    area.setWidgetResizable(True)
    area.setWidget(content)
    area.resize(300, 300)
    area.show()
    pump(qapp)
    area.verticalScrollBar().setValue(500)
    scroll_to_top(area)
    assert area.verticalScrollBar().value() == 0
    pump(qapp)                                                          # the deferred reset has run
    area.verticalScrollBar().setValue(400)
    pump(qapp)
    assert area.verticalScrollBar().value() == 400                      # only when asked: it is not a trap that fights the learner's own scrolling
    area.close()


# ---------------------------------------------------------------- no screen is cut off at any size
SIZES = [(1920, 1080), (1366, 768), (1280, 720), (1100, 700), (900, 600)]


@pytest.mark.parametrize("size", SIZES)
def test_no_screen_needs_sideways_scrolling_at_any_window_size(win, qapp, real_fonts, size):
    win.resize(*size)
    pump(qapp)
    for name, screen in screens(win).items():
        win.stack.setCurrentWidget(screen)
        pump(qapp, 10)
        area = area_of(win, screen)
        assert area is not None, name
        assert area.horizontalScrollBar().maximum() == 0, f"{name} at {size}: needs {area.horizontalScrollBar().maximum()} px more width"


@pytest.mark.parametrize("size", SIZES)
def test_the_sidebar_keeps_its_cards_and_log_out_on_every_window_size(win, qapp, real_fonts, size):
    win.resize(*size)
    pump(qapp)
    win.show_home()
    pump(qapp, 10)
    side = win.sidebar
    for card in (side.conn_card, side.logout_button):
        assert card.isVisibleTo(side) and card.height() >= card.minimumSizeHint().height(), (card, size)
    assert side.logout_button.geometry().bottom() <= side.height()      # Log Out is inside the panel, not pushed off the bottom
    assert side.nav_scroll.height() >= 110                              # the menu scrolls on a short window, it is never squeezed to nothing


def test_a_long_tutorial_title_does_not_make_the_review_page_wider_than_the_window(win, qapp, real_fonts):
    win.resize(900, 600)
    win.import_sample()
    win.review.editor.title = "A very long tutorial title " * 8
    win.review.refresh()
    pump(qapp, 10)
    area = win.stack._areas[win.review]
    assert area.horizontalScrollBar().maximum() == 0


# ---------------------------------------------------------------- the two-column rule
def test_two_columns_become_one_on_a_narrow_window_and_back(qapp):
    area = QScrollArea()
    area.setWidgetResizable(True)
    page = QWidget()
    grid = QGridLayout(page)
    first, second = Tile("first"), Tile("second")
    first.setMinimumWidth(300)
    second.setMinimumWidth(300)
    grid.addWidget(first, 0, 0)
    grid.addWidget(second, 0, 1)
    adaptive = AdaptiveColumns(page, grid, [first], [(second, (0, 1, 1, 1), (1, 0, 1, 2))], {0: 1, 1: 1}, {0: 1, 1: 0})
    area.setWidget(page)
    area.resize(900, 400)
    area.show()
    pump(qapp)
    assert not adaptive.narrow and grid.getItemPosition(grid.indexOf(second))[:2] == (0, 1)
    area.resize(500, 400)
    pump(qapp)
    assert adaptive.narrow and grid.getItemPosition(grid.indexOf(second))[:2] == (1, 0) and grid.columnStretch(1) == 0
    assert area.horizontalScrollBar().maximum() == 0                    # one column of 300 px fits in 500
    area.resize(900, 400)
    pump(qapp)
    assert not adaptive.narrow and grid.getItemPosition(grid.indexOf(second))[:2] == (0, 1) and grid.columnStretch(1) == 1
    area.close()


def test_the_review_page_shows_the_detail_under_the_steps_on_a_narrow_window(win, qapp, real_fonts):
    win.resize(1500, 800)
    win.import_sample()
    pump(qapp, 10)
    grid = win.review.layout()
    card = next(w for w in win.review.findChildren(Tile) if w.title_label is not None and w.title_label.text() == "This step")
    assert grid.getItemPosition(grid.indexOf(card))[:2] == (1, 1)
    win.resize(900, 600)
    pump(qapp, 10)
    assert grid.getItemPosition(grid.indexOf(card))[:2] == (2, 0)
    win.resize(1500, 800)
    pump(qapp, 10)
    assert grid.getItemPosition(grid.indexOf(card))[:2] == (1, 1)


def test_home_puts_its_tiles_two_by_two_on_a_narrow_window(win, qapp, real_fonts):
    win.resize(1500, 800)
    win.show_home()
    pump(qapp, 10)
    grid = win.home.scroll.widget().layout()
    pos = lambda w: grid.getItemPosition(grid.indexOf(w))[:2]            # noqa: E731
    assert pos(win.home.new_button) == (2, 2) and pos(win.home.sample_button) == (2, 4)
    win.resize(900, 600)
    pump(qapp, 10)
    assert pos(win.home.new_button) == (3, 0) and pos(win.home.demo_button) == (3, 1) and pos(win.home.sample_button) == (4, 0)
    assert win.home.scroll.horizontalScrollBar().maximum() == 0


def test_a_page_destroyed_before_its_deferred_scroll_reset_runs_does_not_abort_the_program(qapp):
    """scroll_to_top schedules one more reset for the next turn of the event loop. If the page is gone by then, an error escaping that callback would make PyQt abort the whole process."""
    from PyQt6 import sip
    area = QScrollArea()
    area.setWidget(QWidget())
    scroll_to_top(area)
    sip.delete(area)                                                    # the window closes before the queued reset runs
    pump(qapp, 5)                                                       # the reset runs now: it must quietly do nothing
