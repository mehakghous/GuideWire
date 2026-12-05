"""Staying signed in between runs ("Keep me signed in on this computer"). No Qt in here.

What is kept, and how:
  * a random sign-in KEY (32 bytes) in a small file next to the database, protected by Windows for the current user (DPAPI: only this Windows account on this computer can open it);
    the file also holds the online sign-in's refresh token, if the account is an online one, so the next start can go online again without a password;
  * only a SHA-256 hash of the key goes into the database (`remember_key`), so the file alone is not enough: it must match the database, and a copied or replaced database does not match;
  * NEVER the password, in any form.
Log Out deletes the file and the hash. If the file is missing, unreadable, from another Windows account or does not match the database, the learner simply logs in again (nothing raises).
Where Windows protection is not available (another system, or in a test), nothing is kept at all: it is safer to ask for the password than to store the key in the open.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sys
from pathlib import Path
from typing import Protocol

from .db import Database, now

ENTROPY = b"GuideWire stay signed in v1"


class Protector(Protocol):
    def protect(self, data: bytes) -> bytes: ...
    def unprotect(self, data: bytes) -> bytes: ...


class NoProtection:
    """Nothing can be kept safely here, so nothing is kept."""
    available = False

    def protect(self, data: bytes) -> bytes:
        raise OSError("no protection available")

    def unprotect(self, data: bytes) -> bytes:
        raise OSError("no protection available")


class WindowsProtection:
    """Windows DPAPI (CryptProtectData / CryptUnprotectData) through ctypes: no extra package. Only the same Windows user can unprotect."""
    available = True

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
        self._ctypes, self._Blob = ctypes, Blob
        self._crypt32, self._kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32

    def _blob(self, data: bytes):
        buf = self._ctypes.create_string_buffer(data, len(data))
        return self._Blob(len(data), self._ctypes.cast(buf, self._ctypes.POINTER(self._ctypes.c_char))), buf

    def _run(self, fn, data: bytes) -> bytes:
        ct = self._ctypes
        src, keep1 = self._blob(data)
        ent, keep2 = self._blob(ENTROPY)
        out = self._Blob()
        if not fn(ct.byref(src), None, ct.byref(ent), None, None, 0x1, ct.byref(out)):          # 0x1 = CRYPTPROTECT_UI_FORBIDDEN
            raise OSError("Windows could not protect or unprotect the data")
        try:
            return ct.string_at(out.pbData, out.cbData)
        finally:
            self._kernel32.LocalFree(out.pbData)
            del keep1, keep2

    def protect(self, data: bytes) -> bytes:
        return self._run(self._crypt32.CryptProtectData, data)

    def unprotect(self, data: bytes) -> bytes:
        return self._run(self._crypt32.CryptUnprotectData, data)


def default_protector() -> Protector:
    if sys.platform == "win32":
        try:
            return WindowsProtection()
        except Exception:
            pass
    return NoProtection()


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("ascii")).hexdigest()


class RememberStore:
    """One remembered sign-in per database. `path` is the key file; the hash lives in the database."""

    def __init__(self, db: Database, path: str | Path, protector: Protector | None = None):
        self.db, self.path = db, Path(path)
        self.protector = protector if protector is not None else default_protector()
        db.conn.execute("CREATE TABLE IF NOT EXISTS remember_key (user_id INTEGER PRIMARY KEY REFERENCES user(id) ON DELETE CASCADE, key_hash TEXT NOT NULL, created_at TEXT NOT NULL)")
        db.conn.commit()

    @classmethod
    def for_database(cls, db: Database, protector: Protector | None = None) -> "RememberStore | None":
        """The store next to a database file; None for an in-memory database (nothing to keep it next to)."""
        if db.path == ":memory:":
            return None
        return cls(db, Path(db.path).parent / "remember.bin", protector)

    @property
    def available(self) -> bool:
        return bool(getattr(self.protector, "available", True))

    # ---- keeping
    def remember(self, user_id: int, refresh_token: str | None = None) -> bool:
        """Keep this learner signed in. Returns False (and keeps nothing) when the system cannot protect the key."""
        if not self.available:
            self.forget()
            return False
        key = secrets.token_urlsafe(32)
        payload = json.dumps({"user_id": user_id, "key": key, "refresh_token": refresh_token}).encode("utf-8")
        try:
            blob = self.protector.protect(payload)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_bytes(blob)
        except OSError:
            self.forget()
            return False
        with self.db.tx() as c:
            c.execute("DELETE FROM remember_key")                       # one remembered learner at a time
            c.execute("INSERT INTO remember_key (user_id, key_hash, created_at) VALUES (?, ?, ?)", (user_id, _hash(key), now()))
        return True

    def update_refresh_token(self, user_id: int, refresh_token: str | None) -> None:
        """The online sign-in's refresh token changes every time it is used: keep the newest."""
        found = self._read()
        if found is None or found["user_id"] != user_id:
            return
        found["refresh_token"] = refresh_token
        try:
            self.path.write_bytes(self.protector.protect(json.dumps(found).encode("utf-8")))
        except OSError:
            pass

    # ---- using
    def _read(self) -> dict | None:
        try:
            data = json.loads(self.protector.unprotect(self.path.read_bytes()).decode("utf-8"))
            if not (isinstance(data.get("user_id"), int) and isinstance(data.get("key"), str)):
                return None
        except (OSError, ValueError, UnicodeDecodeError, AttributeError):
            return None
        return data

    def restore(self) -> tuple[int, str | None] | None:
        """(user id, refresh token or None) of the remembered learner, or None when nobody is remembered or anything does not match."""
        if not self.available:
            return None
        found = self._read()
        if found is None:
            return None
        row = self.db.conn.execute("SELECT key_hash FROM remember_key WHERE user_id = ?", (found["user_id"],)).fetchone()
        if row is None or not hmac.compare_digest(row["key_hash"], _hash(found["key"])) or self.db.get_user(found["user_id"]) is None:
            self.forget()
            return None
        return found["user_id"], found.get("refresh_token")

    def forget(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass
        try:
            with self.db.tx() as c:
                c.execute("DELETE FROM remember_key")
        except Exception:
            pass
