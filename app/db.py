"""SQLite data layer for the app (User, Tutorial, Step, Session, SessionStep, Preferences).

Plain `sqlite3`, no ORM. Foreign keys are on. A step is stored as the shared Step record (shared/step_record.py) serialised as JSON
in `step.record`, plus its position, so the step contract stays the single source of truth and a schema bump never needs a table change.
Times are UTC ISO-8601 strings. The database file lives in local_data/ (git-ignored); never commit it.
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from shared.step_record import Step, StepList

DEFAULT_PATH = Path(os.environ.get("GUIDEWIRE_DB", "local_data/guidewire.sqlite"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS user (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT NOT NULL DEFAULT '',
    password_hash BLOB NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS preferences (
    user_id INTEGER PRIMARY KEY REFERENCES user(id) ON DELETE CASCADE,
    data    TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS tutorial (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    app         TEXT NOT NULL DEFAULT 'blender',
    source_type TEXT NOT NULL DEFAULT 'manual',
    source_url  TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS step (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tutorial_id INTEGER NOT NULL REFERENCES tutorial(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    record      TEXT NOT NULL,
    UNIQUE (tutorial_id, position)
);
CREATE TABLE IF NOT EXISTS session (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
    tutorial_id INTEGER NOT NULL REFERENCES tutorial(id) ON DELETE CASCADE,
    state       TEXT NOT NULL DEFAULT 'not_started',
    current_pos INTEGER,
    started_at  TEXT,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS session_step (
    session_id INTEGER NOT NULL REFERENCES session(id) ON DELETE CASCADE,
    step_id    INTEGER NOT NULL REFERENCES step(id) ON DELETE CASCADE,
    status     TEXT NOT NULL DEFAULT 'pending',
    status_by  TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (session_id, step_id)
);
CREATE TABLE IF NOT EXISTS outbox (
    user_id   INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
    kind      TEXT NOT NULL,
    item_id   TEXT NOT NULL,
    op        TEXT NOT NULL DEFAULT 'upsert',
    queued_at TEXT NOT NULL,
    PRIMARY KEY (user_id, kind, item_id)
);
CREATE TABLE IF NOT EXISTS sync_state (
    user_id INTEGER PRIMARY KEY REFERENCES user(id) ON DELETE CASCADE,
    cursor  TEXT
);
CREATE TABLE IF NOT EXISTS conversation (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    app         TEXT NOT NULL DEFAULT 'blender',
    tutorial_id INTEGER REFERENCES tutorial(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_message (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,
    text            TEXT NOT NULL,
    steps_json      TEXT,
    meta            TEXT NOT NULL DEFAULT '{}',
    created_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS find_search (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
    goal       TEXT NOT NULL,
    app        TEXT,
    result     TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_find_search_user ON find_search(user_id);
CREATE INDEX IF NOT EXISTS idx_conversation_user ON conversation(user_id);
CREATE INDEX IF NOT EXISTS idx_chat_message_conv ON chat_message(conversation_id);
CREATE INDEX IF NOT EXISTS idx_tutorial_user ON tutorial(user_id);
CREATE INDEX IF NOT EXISTS idx_session_user ON session(user_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str | Path = DEFAULT_PATH):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _add_column(self, table: str, column: str, definition: str) -> None:
        if column not in {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _migrate(self) -> None:
        """Databases created by earlier versions get the columns added since (sync ids, update times, the online account id). Nothing is ever dropped."""
        self._add_column("user", "remote_id", "TEXT")
        self._add_column("tutorial", "sync_id", "TEXT")
        self._add_column("session", "sync_id", "TEXT")
        self._add_column("session", "updated_at", "TEXT")
        self._add_column("preferences", "updated_at", "TEXT")
        for table in ("tutorial", "session"):
            for r in self.conn.execute(f"SELECT id FROM {table} WHERE sync_id IS NULL").fetchall():
                self.conn.execute(f"UPDATE {table} SET sync_id = ? WHERE id = ?", (str(uuid.uuid4()), r["id"]))
        self.conn.execute("UPDATE session SET updated_at = COALESCE(finished_at, started_at, ?) WHERE updated_at IS NULL", (now(),))
        self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_tutorial_sync ON tutorial(sync_id)")
        self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_session_sync ON session(sync_id)")
        self.conn.commit()

    # ---- what changed since the last sync (the outbox): every write below that the online copy must hear about leaves a note here
    def mark_changed(self, user_id: int, kind: str, item_id: str, op: str = "upsert") -> None:
        self.conn.execute("INSERT INTO outbox (user_id, kind, item_id, op, queued_at) VALUES (?, ?, ?, ?, ?) "
                          "ON CONFLICT(user_id, kind, item_id) DO UPDATE SET op = excluded.op, queued_at = excluded.queued_at", (user_id, kind, item_id, op, now()))

    def pending_changes(self, user_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM outbox WHERE user_id = ? ORDER BY queued_at, kind, item_id", (user_id,)).fetchall()

    def clear_changes(self, user_id: int, sent: list[tuple[str, str, str]]) -> None:
        """Forget changes that reached the online copy. `sent` holds (kind, item_id, queued_at); a change made again after it was sent stays queued."""
        with self.tx() as c:
            for kind, item_id, queued_at in sent:
                c.execute("DELETE FROM outbox WHERE user_id = ? AND kind = ? AND item_id = ? AND queued_at = ?", (user_id, kind, item_id, queued_at))

    def sync_cursor(self, user_id: int) -> str | None:
        row = self.conn.execute("SELECT cursor FROM sync_state WHERE user_id = ?", (user_id,)).fetchone()
        return None if row is None else row["cursor"]

    def set_sync_cursor(self, user_id: int, cursor: str | None) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO sync_state (user_id, cursor) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET cursor = excluded.cursor", (user_id, cursor))

    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self.conn
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    # ---- users (password hashing lives in app/accounts.py; this layer only stores the hash)
    def add_user(self, email: str, password_hash: bytes, display_name: str = "") -> int:
        with self.tx() as c:
            cur = c.execute("INSERT INTO user (email, display_name, password_hash, created_at) VALUES (?, ?, ?, ?)",
                            (email.strip(), display_name, password_hash, now()))
            c.execute("INSERT INTO preferences (user_id) VALUES (?)", (cur.lastrowid,))
            return int(cur.lastrowid)

    def get_user_by_email(self, email: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM user WHERE email = ?", (email.strip(),)).fetchone()

    def get_user(self, user_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM user WHERE id = ?", (user_id,)).fetchone()

    def set_remote_id(self, user_id: int, remote_id: str | None) -> None:
        with self.tx() as c:
            c.execute("UPDATE user SET remote_id = ? WHERE id = ?", (remote_id, user_id))

    def update_user(self, user_id: int, *, display_name: str | None = None, password_hash: bytes | None = None) -> None:
        with self.tx() as c:
            if display_name is not None:
                c.execute("UPDATE user SET display_name = ? WHERE id = ?", (display_name, user_id))
            if password_hash is not None:
                c.execute("UPDATE user SET password_hash = ? WHERE id = ?", (password_hash, user_id))

    # ---- preferences
    def get_preferences(self, user_id: int) -> dict[str, Any]:
        row = self.conn.execute("SELECT data FROM preferences WHERE user_id = ?", (user_id,)).fetchone()
        return json.loads(row["data"]) if row else {}

    def set_preferences(self, user_id: int, data: dict[str, Any]) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO preferences (user_id, data, updated_at) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                      (user_id, json.dumps(data, sort_keys=True), now()))
            self.mark_changed(user_id, "pref", "prefs")

    # ---- tutorials and steps
    def set_source_url(self, user_id: int, tutorial_id: int, url: str) -> None:
        """Attach the video a tutorial was made from (tutorials saved before the link was kept have none). Only the owner's tutorial is touched."""
        with self.tx() as c:
            if not c.execute("SELECT 1 FROM tutorial WHERE id = ? AND user_id = ?", (tutorial_id, user_id)).fetchone():
                raise KeyError(f"tutorial {tutorial_id} not found for this user")
            c.execute("UPDATE tutorial SET source_url = ?, updated_at = ? WHERE id = ?", (url, now(), tutorial_id))

    def save_tutorial(self, user_id: int, title: str, steps: StepList, *, source_type: str = "manual", source_url: str | None = None,
                      tutorial_id: int | None = None) -> int:
        """Create a tutorial, or replace the steps of an existing one (`tutorial_id`), in one transaction."""
        with self.tx() as c:
            if tutorial_id is None:
                cur = c.execute("INSERT INTO tutorial (user_id, title, app, source_type, source_url, created_at, updated_at, sync_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                (user_id, title, steps.app, source_type, source_url, now(), now(), str(uuid.uuid4())))
                tutorial_id = int(cur.lastrowid)
            else:
                if not c.execute("SELECT 1 FROM tutorial WHERE id = ? AND user_id = ?", (tutorial_id, user_id)).fetchone():
                    raise KeyError(f"tutorial {tutorial_id} not found for this user")
                c.execute("UPDATE tutorial SET title = ?, app = ?, source_url = COALESCE(?, source_url), updated_at = ? WHERE id = ?", (title, steps.app, source_url, now(), tutorial_id))
                c.execute("DELETE FROM step WHERE tutorial_id = ?", (tutorial_id,))
            for pos, step in enumerate(steps.steps, start=1):
                c.execute("INSERT INTO step (tutorial_id, position, record) VALUES (?, ?, ?)", (tutorial_id, pos, step.model_dump_json()))
            self.mark_changed(user_id, "tutorial", c.execute("SELECT sync_id FROM tutorial WHERE id = ?", (tutorial_id,)).fetchone()["sync_id"])
            return tutorial_id

    def list_tutorials(self, user_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM tutorial WHERE user_id = ? ORDER BY updated_at DESC, id DESC", (user_id,)).fetchall()

    def tutorial_for_video(self, user_id: int, url: str) -> sqlite3.Row | None:
        """The newest tutorial of this user that was made from this YouTube video (links are compared by video id, so youtu.be and watch?v= are the same video)."""
        from ingestion.rigging_discovery import video_id_of
        want = video_id_of(url)
        if not want:
            return None
        rows = self.conn.execute("SELECT * FROM tutorial WHERE user_id = ? AND source_url IS NOT NULL ORDER BY updated_at DESC, id DESC", (user_id,)).fetchall()
        return next((r for r in rows if video_id_of(r["source_url"]) == want), None)

    def get_steps(self, tutorial_id: int) -> list[tuple[int, Step]]:
        """(step row id, Step) in order."""
        rows = self.conn.execute("SELECT id, record FROM step WHERE tutorial_id = ? ORDER BY position", (tutorial_id,)).fetchall()
        return [(r["id"], Step.model_validate_json(r["record"])) for r in rows]

    def delete_tutorial(self, user_id: int, tutorial_id: int) -> bool:
        with self.tx() as c:
            row = c.execute("SELECT sync_id FROM tutorial WHERE id = ? AND user_id = ?", (tutorial_id, user_id)).fetchone()
            if row is None:
                return False
            for sess in c.execute("SELECT sync_id FROM session WHERE tutorial_id = ?", (tutorial_id,)).fetchall():
                self.mark_changed(user_id, "session", sess["sync_id"], "delete")           # its sessions go with it (ON DELETE CASCADE), online too
            c.execute("DELETE FROM tutorial WHERE id = ? AND user_id = ?", (tutorial_id, user_id))
            self.mark_changed(user_id, "tutorial", row["sync_id"], "delete")
            return True

    # ---- sessions
    def start_session(self, user_id: int, tutorial_id: int) -> int:
        with self.tx() as c:
            if not c.execute("SELECT 1 FROM tutorial WHERE id = ? AND user_id = ?", (tutorial_id, user_id)).fetchone():
                raise KeyError(f"tutorial {tutorial_id} not found for this user")
            sync_id = str(uuid.uuid4())
            cur = c.execute("INSERT INTO session (user_id, tutorial_id, sync_id, updated_at) VALUES (?, ?, ?, ?)", (user_id, tutorial_id, sync_id, now()))
            sid = int(cur.lastrowid)
            for r in c.execute("SELECT id FROM step WHERE tutorial_id = ?", (tutorial_id,)).fetchall():
                c.execute("INSERT INTO session_step (session_id, step_id, updated_at) VALUES (?, ?, ?)", (sid, r["id"], now()))
            self.mark_changed(user_id, "session", sync_id)
            return sid

    def tutorial_app(self, tutorial_id: int) -> str | None:
        """The application a tutorial is for (blender, maya or houdini), or None if there is no such tutorial."""
        row = self.conn.execute("SELECT app FROM tutorial WHERE id = ?", (tutorial_id,)).fetchone()
        return None if row is None else row["app"]

    def tutorial_title(self, tutorial_id: int) -> str | None:
        row = self.conn.execute("SELECT title FROM tutorial WHERE id = ?", (tutorial_id,)).fetchone()
        return None if row is None else row["title"]

    def tutorial_source(self, tutorial_id: int) -> str | None:
        """The link a tutorial was made from (a YouTube address), or None for written, catalogue and sample tutorials."""
        row = self.conn.execute("SELECT source_url FROM tutorial WHERE id = ?", (tutorial_id,)).fetchone()
        return None if row is None else row["source_url"]

    def get_session(self, session_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM session WHERE id = ?", (session_id,)).fetchone()

    def update_session(self, session_id: int, *, state: str, current_pos: int | None, started_at: str | None = None, finished_at: str | None = None) -> None:
        with self.tx() as c:
            c.execute("UPDATE session SET state = ?, current_pos = ?, started_at = COALESCE(?, started_at), finished_at = COALESCE(?, finished_at), updated_at = ? WHERE id = ?",
                      (state, current_pos, started_at, finished_at, now(), session_id))
            self._mark_session(c, session_id)

    def set_step_status(self, session_id: int, step_id: int, status: str, by: str = "user") -> None:
        with self.tx() as c:
            c.execute("UPDATE session_step SET status = ?, status_by = ?, updated_at = ? WHERE session_id = ? AND step_id = ?",
                      (status, by, now(), session_id, step_id))
            c.execute("UPDATE session SET updated_at = ? WHERE id = ?", (now(), session_id))
            self._mark_session(c, session_id)

    def _mark_session(self, c: sqlite3.Connection, session_id: int) -> None:
        row = c.execute("SELECT user_id, sync_id FROM session WHERE id = ?", (session_id,)).fetchone()
        if row is not None:
            self.mark_changed(row["user_id"], "session", row["sync_id"])

    def session_steps(self, session_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT ss.*, s.position FROM session_step ss JOIN step s ON s.id = ss.step_id WHERE ss.session_id = ? ORDER BY s.position",
                                 (session_id,)).fetchall()

    def open_session_for(self, user_id: int, tutorial_id: int) -> sqlite3.Row | None:
        """The newest session of this tutorial that is not finished (not started, active or paused), so coming back to a tutorial continues it."""
        return self.conn.execute("SELECT * FROM session WHERE user_id = ? AND tutorial_id = ? AND state != 'finished' ORDER BY id DESC LIMIT 1",
                                 (user_id, tutorial_id)).fetchone()

    def open_session_tutorials(self, user_id: int) -> set[int]:
        """Ids of the tutorials that have a session in progress (started or paused), for the Home screen's Continue label."""
        rows = self.conn.execute("SELECT DISTINCT tutorial_id FROM session WHERE user_id = ? AND state IN ('active', 'paused')", (user_id,)).fetchall()
        return {r["tutorial_id"] for r in rows}

    def list_sessions(self, user_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM session WHERE user_id = ? ORDER BY id DESC", (user_id,)).fetchall()

    def session_history(self, user_id: int) -> list[dict[str, Any]]:
        """One row per session of this user, newest first, with the tutorial title and how many steps are dealt with (done or skipped)."""
        rows = self.conn.execute(
            """SELECT s.id, s.tutorial_id, s.state, s.started_at, s.finished_at, t.title, t.app,
                      (SELECT COUNT(*) FROM session_step ss WHERE ss.session_id = s.id) AS total,
                      (SELECT COUNT(*) FROM session_step ss WHERE ss.session_id = s.id AND ss.status != 'pending') AS dealt
               FROM session s JOIN tutorial t ON t.id = s.tutorial_id
               WHERE s.user_id = ? ORDER BY s.id DESC""", (user_id,)).fetchall()
        return [dict(r) for r in rows]

    # ---- chats (the Ask GuideWire conversations)
    def new_conversation(self, user_id: int, title: str, app: str = "blender", tutorial_id: int | None = None) -> int:
        with self.tx() as c:
            cur = c.execute("INSERT INTO conversation (user_id, title, app, tutorial_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)", (user_id, title[:80], app, tutorial_id, now(), now()))
            return int(cur.lastrowid)

    def list_conversations(self, user_id: int) -> list[dict[str, Any]]:
        """This user's chats, most recently used first, each with how many messages it holds."""
        rows = self.conn.execute(
            """SELECT c.*, (SELECT COUNT(*) FROM chat_message m WHERE m.conversation_id = c.id) AS messages
               FROM conversation c WHERE c.user_id = ?
               ORDER BY COALESCE((SELECT MAX(m.id) FROM chat_message m WHERE m.conversation_id = c.id), 0) DESC, c.id DESC""", (user_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_conversation(self, user_id: int, conversation_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM conversation WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
        return None if row is None else dict(row)

    def update_conversation(self, conversation_id: int, *, app: str | None = None, tutorial_id: int | None = ..., title: str | None = None) -> None:     # type: ignore[assignment]
        with self.tx() as c:
            if app is not None:
                c.execute("UPDATE conversation SET app = ? WHERE id = ?", (app, conversation_id))
            if tutorial_id is not ...:
                c.execute("UPDATE conversation SET tutorial_id = ? WHERE id = ?", (tutorial_id, conversation_id))
            if title is not None:
                c.execute("UPDATE conversation SET title = ? WHERE id = ?", (title[:80], conversation_id))

    def delete_conversation(self, user_id: int, conversation_id: int) -> bool:
        with self.tx() as c:
            return c.execute("DELETE FROM conversation WHERE id = ? AND user_id = ?", (conversation_id, user_id)).rowcount > 0

    def add_chat_message(self, conversation_id: int, role: str, text: str, steps_json: str | None = None, meta: dict[str, Any] | None = None) -> int:
        with self.tx() as c:
            cur = c.execute("INSERT INTO chat_message (conversation_id, role, text, steps_json, meta, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                            (conversation_id, role, text, steps_json, json.dumps(meta or {}, sort_keys=True), now()))
            c.execute("UPDATE conversation SET updated_at = ? WHERE id = ?", (now(), conversation_id))
            return int(cur.lastrowid)

    def chat_messages(self, conversation_id: int) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM chat_message WHERE conversation_id = ? ORDER BY id", (conversation_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["meta"] = json.loads(d["meta"] or "{}")
            out.append(d)
        return out

    def set_chat_message_meta(self, message_id: int, meta: dict[str, Any]) -> None:
        with self.tx() as c:
            c.execute("UPDATE chat_message SET meta = ? WHERE id = ?", (json.dumps(meta, sort_keys=True), message_id))

    # ---- Find a tutorial: the searches a learner made, with what they found (kept so the screen is as they left it and the history can be opened again without a new search)
    MAX_SEARCHES = 50

    def save_search(self, user_id: int, goal: str, app: str | None, result_json: str) -> int:
        """Remember a search. Asking the same thing again (same words, same application) replaces the earlier entry and moves it to the top; only the newest MAX_SEARCHES are kept."""
        with self.tx() as c:
            c.execute("DELETE FROM find_search WHERE user_id = ? AND lower(goal) = lower(?) AND COALESCE(app, '') = ?", (user_id, goal.strip(), app or ""))
            cur = c.execute("INSERT INTO find_search (user_id, goal, app, result, created_at) VALUES (?, ?, ?, ?, ?)", (user_id, goal.strip(), app, result_json, now()))
            c.execute("DELETE FROM find_search WHERE user_id = ? AND id NOT IN (SELECT id FROM find_search WHERE user_id = ? ORDER BY id DESC LIMIT ?)", (user_id, user_id, self.MAX_SEARCHES))
            return int(cur.lastrowid)

    def list_searches(self, user_id: int) -> list[dict[str, Any]]:
        """This user's searches, newest first (id, goal, app, created_at, result as saved)."""
        return [dict(r) for r in self.conn.execute("SELECT * FROM find_search WHERE user_id = ? ORDER BY id DESC", (user_id,)).fetchall()]

    def delete_search(self, user_id: int, search_id: int) -> bool:
        with self.tx() as c:
            return c.execute("DELETE FROM find_search WHERE id = ? AND user_id = ?", (search_id, user_id)).rowcount > 0

    def clear_searches(self, user_id: int) -> int:
        with self.tx() as c:
            return c.execute("DELETE FROM find_search WHERE user_id = ?", (user_id,)).rowcount

    # ---- numbers for the Progress page
    def progress_summary(self, user_id: int) -> dict[str, int]:
        q = self.conn.execute
        return {
            "tutorials": q("SELECT COUNT(*) FROM tutorial WHERE user_id = ?", (user_id,)).fetchone()[0],
            "sessions": q("SELECT COUNT(*) FROM session WHERE user_id = ? AND state != 'not_started'", (user_id,)).fetchone()[0],
            "finished": q("SELECT COUNT(*) FROM session WHERE user_id = ? AND state = 'finished'", (user_id,)).fetchone()[0],
            "steps_done": q("""SELECT COUNT(*) FROM session_step ss JOIN session s ON s.id = ss.session_id WHERE s.user_id = ? AND ss.status = 'done'""", (user_id,)).fetchone()[0],
            "chats": q("SELECT COUNT(*) FROM conversation WHERE user_id = ?", (user_id,)).fetchone()[0],
        }
