"""First-run welcome and the Privacy screen. They say, in plain words, what GuideWire does, what stays on this computer, what goes online and when, and let the learner switch each online part off.

The choices are stored as preferences (app/accounts.py): `sync` (keep my tutorials and progress online), `ai` (send my text, questions and video links to the AI model),
`overlay` (watch the application window and highlight the next click), `onboarded` (the welcome was seen). The welcome also asks a few optional questions about the learner
(level, applications, what to learn first, how they like to learn: app/profile.py). The screens only collect the answers; MainWindow stores them and the features use them.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QButtonGroup, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from .. import profile
from .bento import HeroTile, Tile, header, page_grid, pill

DEFAULTS = {"sync": True, "ai": True, "overlay": True}

# What happens to the learner's data. Each line must stay true: change this text together with the feature.
ON_THIS_COMPUTER = (
    "Your tutorials, steps, progress and settings are saved in a database on this computer.",
    "Your password is never stored as text: only a bcrypt hash of it is kept.",
    "If you choose \"Keep me signed in\", a sign-in key (never your password) is kept on this computer, protected by Windows for your account. Log Out removes it.",
    "Screen guidance reads the window of your 3D application on this computer. It never clicks, types or moves anything, and nothing from your screen is sent online.",
)
SENT_ONLINE = (
    "If you use an online account: your email, name, tutorials, steps, progress and settings are kept in your private online space so they follow you to another computer. Nobody else can read them.",
    "Only when you use them: the text or video link you paste into New tutorial, and the questions you type in Ask GuideWire, are sent to the AI model to answer you.",
)
YOUR_CONTROL = (
    "Turn off online syncing or the AI model below at any time; GuideWire keeps working on this computer.",
    "Log out to stop. Deleting an online account is not in the app yet.",
)


def _bullets(lines) -> str:
    return "<br>".join(f"• {line}" for line in lines)


def _text(html: str) -> QLabel:
    lab = QLabel(html)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    return lab


def _choices() -> tuple[QCheckBox, QCheckBox, QCheckBox]:
    sync = QCheckBox("Keep my tutorials and progress online (needs an online account)")
    ai = QCheckBox("Use the AI model for my pasted text, video links and questions")
    overlay = QCheckBox("Watch my 3D application's window and highlight the next click")
    return sync, ai, overlay


class Chips(QWidget):
    """A row of round choices to tick: one of them (`multi=False`) or any number (`multi=True`). `values()` are the stored values of the ticked ones."""

    def __init__(self, options: tuple[tuple[str, str], ...], multi: bool = False, columns: int = 3):
        super().__init__()
        self.multi = multi
        self.group = QButtonGroup(self)
        self.group.setExclusive(not multi)
        self.buttons: dict[str, QPushButton] = {}
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for i, (value, label) in enumerate(options):
            b = QPushButton(label)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setMinimumHeight(40)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(b)
            self.buttons[value] = b
            grid.addWidget(b, i // columns, i % columns)

    def values(self) -> list[str]:
        return [v for v, b in self.buttons.items() if b.isChecked()]

    def set_values(self, values) -> None:
        wanted = set(values or [])
        self.group.setExclusive(False)                      # so that clearing every chip is allowed
        for v, b in self.buttons.items():
            b.setChecked(v in wanted)
        self.group.setExclusive(not self.multi)


class OnboardingScreen(QWidget):
    """Shown once, right after a learner creates their account (and once for an older account that never saw it). Step 1: a few optional questions about them. Step 2: how it works and the privacy choices."""
    finished = pyqtSignal(dict)           # the chosen preferences, including the answers to the questions

    def __init__(self):
        super().__init__()
        self.sync_box, self.ai_box, self.overlay_box = _choices()
        self.level = Chips(profile.LEVELS)
        self.apps = Chips(profile.APPS, multi=True)
        self.goal = Chips(profile.GOALS)
        self.style = Chips(profile.STYLES)
        self.next_button = QPushButton("Next")
        self.next_button.setObjectName("primary")
        self.next_button.setMinimumHeight(40)
        self.skip_button = QPushButton("Skip for now")
        self.skip_button.setMinimumHeight(40)
        self.back_button = QPushButton("Back")
        self.back_button.setMinimumHeight(40)
        self.start_button = QPushButton("Get started")
        self.start_button.setObjectName("primary")
        self.start_button.setMinimumHeight(40)
        self.next_button.clicked.connect(lambda: self.show_step(1))
        self.skip_button.clicked.connect(lambda: self.show_step(1))
        self.back_button.clicked.connect(lambda: self.show_step(0))
        self.start_button.clicked.connect(lambda: self.finished.emit(self.choices()))
        self.pages = QStackedWidget()
        self.pages.addWidget(self._questions_page())
        self.pages.addWidget(self._how_page())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.pages)
        self.load({})

    def _questions_page(self) -> QWidget:
        page = QWidget()
        grid = page_grid(page)
        grid.addWidget(header("Tell us about you", "Four quick questions so GuideWire fits you. All optional, and you can skip them.", kicker="Step 1 of 2"), 0, 0, 1, 2)
        for row, col, title, chips in ((1, 0, "How would you describe yourself?", self.level), (1, 1, "Which 3D apps do you use?", self.apps),
                                       (2, 0, "What do you want to learn first?", self.goal), (2, 1, "How do you like to learn?", self.style)):
            tile = HeroTile(title) if (row, col) == (1, 0) else Tile(title)
            tile.setMinimumHeight(150)
            tile.body.addWidget(chips)
            tile.body.addStretch()
            grid.addWidget(tile, row, col)
        bottom = QHBoxLayout()
        bottom.addStretch()
        bottom.addWidget(self.skip_button)
        bottom.addWidget(self.next_button)
        grid.addLayout(bottom, 3, 0, 1, 2)
        grid.setRowStretch(4, 1)
        for col in range(2):
            grid.setColumnStretch(col, 1)
        return page

    def _how_page(self) -> QWidget:
        page = QWidget()
        grid = page_grid(page)
        grid.addWidget(header("Welcome to GuideWire", "Learn Blender, Maya and Houdini one step at a time, right on your own screen.", kicker="Step 2 of 2"), 0, 0, 1, 3)
        hero = HeroTile("How it works", padding=24)
        hero.body.addWidget(_text(_bullets((
            "Pick a tutorial (or let GuideWire find or write one) and review its steps.",
            "Start a session: GuideWire shows the step you are on and, if you allow it, points at the next click in your application.",
            "You do every action yourself. GuideWire only looks, and ticks a step off when it sees it done.",
            "Pause any time: your place is saved.",
        ))), 1)
        local = Tile("On this computer")
        local.body.addWidget(_text(_bullets(ON_THIS_COMPUTER)), 1)
        online = Tile("Sent online, and when", variant="mint")
        online.body.addWidget(_text(_bullets(SENT_ONLINE)), 1)
        choose = Tile("Your choices")
        choose.body.addWidget(pill("You can change these later in Privacy"), 0, Qt.AlignmentFlag.AlignLeft)
        for box in (self.sync_box, self.ai_box, self.overlay_box):
            choose.body.addWidget(box)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.back_button)
        row.addWidget(self.start_button)
        choose.body.addLayout(row)
        grid.addWidget(hero, 1, 0, 1, 3)
        grid.addWidget(local, 2, 0)
        grid.addWidget(online, 2, 1)
        grid.addWidget(choose, 2, 2)
        grid.setRowStretch(1, 2)
        grid.setRowStretch(2, 3)
        for col in range(3):
            grid.setColumnStretch(col, 1)
        return page

    def show_step(self, step: int) -> None:
        self.pages.setCurrentIndex(0 if step <= 0 else 1)

    def answers(self) -> dict:
        """The questions the learner answered, in the stored form (nothing for the ones they left)."""
        raw = {"level": (self.level.values() or [None])[0], "apps": self.apps.values(), "goal": (self.goal.values() or [None])[0], "style": (self.style.values() or [None])[0]}
        return profile.clean(raw)

    def load(self, prefs: dict, online_enabled: bool = False) -> None:
        self.show_step(0)
        a = profile.clean(prefs)
        self.level.set_values([a["level"]] if "level" in a else [])
        self.apps.set_values(a.get("apps", []))
        self.goal.set_values([a["goal"]] if "goal" in a else [])
        self.style.set_values([a["style"]] if "style" in a else [])
        self.sync_box.setChecked(bool(prefs.get("sync", DEFAULTS["sync"])) and online_enabled)
        self.sync_box.setEnabled(online_enabled)
        self.sync_box.setToolTip("" if online_enabled else "The online service is not set up on this computer, so everything stays here.")
        self.ai_box.setChecked(bool(prefs.get("ai", DEFAULTS["ai"])))
        self.overlay_box.setChecked(bool(prefs.get("overlay", DEFAULTS["overlay"])))

    def choices(self) -> dict:
        return {"sync": self.sync_box.isChecked(), "ai": self.ai_box.isChecked(), "overlay": self.overlay_box.isChecked(), "onboarded": True, **self.answers()}


class PrivacyScreen(QWidget):
    """What GuideWire does with the learner's data, and the switches. Changing a switch is saved at once."""
    back = pyqtSignal()
    changed = pyqtSignal(dict)           # the preferences that changed

    def __init__(self):
        super().__init__()
        self.back_button = QPushButton("Back")
        self.back_button.clicked.connect(self.back.emit)
        self.sync_box, self.ai_box, self.overlay_box = _choices()
        self._loading = False
        for box, key in ((self.sync_box, "sync"), (self.ai_box, "ai"), (self.overlay_box, "overlay")):
            box.toggled.connect(lambda on, k=key: None if self._loading else self.changed.emit({k: bool(on)}))
        grid = page_grid(self)
        grid.addWidget(header("Privacy", "What GuideWire does with your information, in plain words.", back=self.back_button, kicker="Your data"), 0, 0, 1, 2)
        local = HeroTile("Stays on this computer")
        local.body.addWidget(_text(_bullets(ON_THIS_COMPUTER)), 1)
        online = Tile("Goes online, and when", variant="mint")
        online.body.addWidget(_text(_bullets(SENT_ONLINE)), 1)
        control = Tile("Your choices")
        for box in (self.sync_box, self.ai_box, self.overlay_box):
            control.body.addWidget(box)
        control.body.addWidget(_text(_bullets(YOUR_CONTROL)))
        grid.addWidget(local, 1, 0)
        grid.addWidget(online, 1, 1)
        grid.addWidget(control, 2, 0, 1, 2)
        grid.setRowStretch(1, 2)
        grid.setRowStretch(2, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

    def load(self, prefs: dict, online_enabled: bool = False) -> None:
        self._loading = True
        self.sync_box.setChecked(bool(prefs.get("sync", DEFAULTS["sync"])) and online_enabled)
        self.sync_box.setEnabled(online_enabled)
        self.sync_box.setToolTip("" if online_enabled else "The online service is not set up on this computer, so everything stays here.")
        self.ai_box.setChecked(bool(prefs.get("ai", DEFAULTS["ai"])))
        self.overlay_box.setChecked(bool(prefs.get("overlay", DEFAULTS["overlay"])))
        self._loading = False
