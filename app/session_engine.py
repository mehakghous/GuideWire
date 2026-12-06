"""Session engine: a small state machine that walks one user through one saved tutorial and stores progress in the database.

States:   not_started  ->  active (step N)  <->  paused (step N)  ->  finished
Per step: pending | done | skipped      (and who said so: "user" or "observed")

Rules:
  - only the owner of the tutorial can run a session on it;
  - `complete`, `skip` and `back` are only valid while a session is active; everything else raises EngineError;
  - `pause` keeps the step the learner is on and every step's status; `resume` continues from exactly there. Opening a tutorial again continues its unfinished
    session (`resume_or_create`) instead of starting a new one, so leaving a session never loses progress; `create` is the only way to start over;
  - a step is marked done by the user, or by `auto_check` when the observed application state satisfies its expected state;
    a step that cannot be checked (no expected state, craft step, or an unknown predicate kind) is never completed automatically;
  - progress is written to the database after every change, so a session survives closing the app (`SessionEngine.load`).
"""
from __future__ import annotations

import itertools
from typing import Any

from ingestion.evaluator import Verdict, evaluate_step
from shared.diagnostics import get_logger
from shared.step_record import Step

from .db import Database, now

log = get_logger("session")

NOT_STARTED, ACTIVE, PAUSED, FINISHED = "not_started", "active", "paused", "finished"
PENDING, DONE, SKIPPED = "pending", "done", "skipped"


class EngineError(Exception):
    pass


_VISITS = itertools.count(1)

class SessionEngine:
    def __init__(self, db: Database, user_id: int, session_id: int):
        row = db.get_session(session_id)
        if row is None or row["user_id"] != user_id:
            raise EngineError("session not found")
        self.db, self.user_id, self.session_id = db, user_id, session_id
        self.revision = next(_VISITS)      # process-wide, so a reloaded engine (Resume) never repeats a number; bumped on every start / complete / skip / back / jump: tells one VISIT to a step from the next (Previous, Resume)
        self.steps: list[tuple[int, Step]] = db.get_steps(row["tutorial_id"])     # (step row id, Step), in order
        self.app: str = db.tutorial_app(row["tutorial_id"]) or "blender"          # which application this tutorial is for
        self.title: str = db.tutorial_title(row["tutorial_id"]) or ""
        self._resolve_targets(row["tutorial_id"])

    def _resolve_targets(self, tutorial_id: int) -> None:
        """Give every action of a Blender tutorial its resolved `target` (what the words mean in Blender: tool, mode, panel, operator) when it was saved without one. Done here, on every load, so tutorials saved
        before targets existed get them too; the stored steps are not touched. A failure leaves the steps as they were."""
        try:
            if self.app == "houdini":                              # nodes, parameters and panes (ingestion/targets_houdini.py)
                from ingestion.targets_houdini import resolve_steps as resolve_houdini
                resolved = resolve_houdini([s for _, s in self.steps])
                self.steps = [(sid, new) for (sid, _), new in zip(self.steps, resolved, strict=True)]
                return
            if self.app == "maya":                                 # menus, shelf tabs and buttons, tool-box tools (ingestion/targets_maya.py)
                from ingestion.targets_maya import resolve_steps as resolve_maya
                resolved = resolve_maya([s for _, s in self.steps])
                self.steps = [(sid, new) for (sid, _), new in zip(self.steps, resolved, strict=True)]
                return
            if self.app != "blender":
                return
            from ingestion.targets import resolve_steps
            resolved = resolve_steps([s for _, s in self.steps])
            self.steps = [(sid, new) for (sid, _), new in zip(self.steps, resolved, strict=True)]
        except Exception:
            pass

    # ---- creating / resuming
    @classmethod
    def create(cls, db: Database, user_id: int, tutorial_id: int) -> "SessionEngine":
        try:
            sid = db.start_session(user_id, tutorial_id)
        except KeyError as e:
            raise EngineError(str(e)) from None
        return cls(db, user_id, sid)

    @classmethod
    def resume_or_create(cls, db: Database, user_id: int, tutorial_id: int) -> "SessionEngine":
        """Continue this tutorial's unfinished session if there is one; otherwise start a new one."""
        row = db.open_session_for(user_id, tutorial_id)
        if row is not None:
            return cls(db, user_id, row["id"])
        return cls.create(db, user_id, tutorial_id)

    @classmethod
    def load(cls, db: Database, user_id: int, session_id: int) -> "SessionEngine":
        return cls(db, user_id, session_id)

    # ---- reading
    @property
    def _row(self):
        return self.db.get_session(self.session_id)

    @property
    def state(self) -> str:
        return self._row["state"]

    @property
    def position(self) -> int | None:
        """1-based number of the active step, or None when not active."""
        return self._row["current_pos"] if self.state == ACTIVE else None

    @property
    def paused_at(self) -> int | None:
        """1-based number of the step a paused session will continue at, or None when it is not paused."""
        return self._row["current_pos"] if self.state == PAUSED else None

    @property
    def tutorial_id(self) -> int:
        return int(self._row["tutorial_id"])

    @property
    def source_url(self) -> str | None:
        """The link the tutorial was made from (a video), or None."""
        row = self.db.conn.execute("SELECT source_url FROM tutorial WHERE id = ?", (self.tutorial_id,)).fetchone()
        return None if row is None else row["source_url"]

    def current_step(self) -> Step | None:
        p = self.position
        return None if p is None else self.steps[p - 1][1]

    def statuses(self) -> list[str]:
        by_id = {r["step_id"]: r["status"] for r in self.db.session_steps(self.session_id)}
        return [by_id[sid] for sid, _ in self.steps]

    def progress(self) -> tuple[int, int]:
        """(steps finished with, total): done and skipped both count as dealt with."""
        st = self.statuses()
        return sum(1 for s in st if s != PENDING), len(st)

    # ---- transitions
    def _need_active(self) -> int:
        if self.state != ACTIVE:
            raise EngineError(f"session is {self.state}, not active")
        return int(self._row["current_pos"])

    def start(self) -> None:
        if self.state != NOT_STARTED:
            raise EngineError(f"session is already {self.state}")
        if not self.steps:
            raise EngineError("this tutorial has no steps")
        self.db.update_session(self.session_id, state=ACTIVE, current_pos=1, started_at=now())
        self.revision = next(_VISITS)
        log.info("session %d started (%s, %d steps)", self.session_id, self.app, len(self.steps))

    def pause(self) -> None:
        """Stop for now. The step the learner is on and the status of every step are kept."""
        pos = self._need_active()
        self.db.update_session(self.session_id, state=PAUSED, current_pos=pos)

    def resume(self) -> None:
        """Continue a paused session at the step it stopped on."""
        if self.state != PAUSED:
            raise EngineError(f"session is {self.state}, not paused")
        self.db.update_session(self.session_id, state=ACTIVE, current_pos=self._row["current_pos"])

    def _close_current(self, status: str, by: str) -> None:
        pos = self._need_active()
        self.db.set_step_status(self.session_id, self.steps[pos - 1][0], status, by)
        self.revision = next(_VISITS)
        log.info("session %d: step %d/%d %s by %s", self.session_id, pos, len(self.steps), status, by)
        if pos >= len(self.steps):
            self.db.update_session(self.session_id, state=FINISHED, current_pos=pos, finished_at=now())
        else:
            self.db.update_session(self.session_id, state=ACTIVE, current_pos=pos + 1)

    def complete(self, by: str = "user") -> None:
        self._close_current(DONE, by)

    def skip(self) -> None:
        self._close_current(SKIPPED, "user")

    def back(self) -> None:
        """Return to the previous step to redo it (it becomes pending again)."""
        pos = self._need_active()
        if pos <= 1:
            raise EngineError("already at the first step")
        self.db.set_step_status(self.session_id, self.steps[pos - 2][0], PENDING, "user")
        self.db.update_session(self.session_id, state=ACTIVE, current_pos=pos - 1)
        self.revision = next(_VISITS)
        log.info("session %d: back to step %d/%d", self.session_id, pos - 1, len(self.steps))

    def jump_to(self, pos: int) -> None:
        """Move the session to step `pos` (1-based). Going back makes every step from `pos` on pending again (they are to be looked at or redone); going forward marks the pending steps in between as
        skipped, exactly as pressing Skip on each would. Nothing is ever marked done by a jump."""
        cur = self._need_active()
        if not 1 <= pos <= len(self.steps):
            raise EngineError(f"there is no step {pos}")
        if pos == cur:
            return
        status = dict(zip((sid for sid, _ in self.steps), self.statuses(), strict=True))
        if pos < cur:
            for sid, _ in self.steps[pos - 1:cur]:
                self.db.set_step_status(self.session_id, sid, PENDING, "user")
        else:
            for sid, _ in self.steps[cur - 1:pos - 1]:
                if status[sid] == PENDING:
                    self.db.set_step_status(self.session_id, sid, SKIPPED, "user")
        self.db.update_session(self.session_id, state=ACTIVE, current_pos=pos)
        self.revision = next(_VISITS)

    # ---- checking against what the application shows
    def check(self, observed: dict[str, Any], entry: dict[str, Any] | None = None) -> Verdict | None:
        """Compare the active step with an observed application state. Changes nothing. `entry` is the state observed when the step began: a result that was already true then is not evidence (see ingestion.evaluator)."""
        step = self.current_step()
        return None if step is None else evaluate_step(step, observed, entry)

    def auto_check(self, observed: dict[str, Any], entry: dict[str, Any] | None = None) -> bool:
        """Complete the active step if (and only if) every part of its expected state is observed to hold. Returns True if it advanced."""
        v = self.check(observed, entry)
        if v is None or v.status != "met" or v.unobservable:
            return False
        self.complete(by="observed")
        return True
