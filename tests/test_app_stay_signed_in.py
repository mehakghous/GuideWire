"""Staying signed in between runs: the sign-in key is protected, matched against the database, never the password, and removed by Log Out."""
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.accounts import Accounts, _user
from app.cloud import CloudAuthError, CloudSession, CloudUnavailable
from app.db import Database
from app.remember import NoProtection, RememberStore, WindowsProtection


class FakeProtection:
    """Reversible scrambling so the tests do not depend on Windows: the file must not contain the secrets in the open."""
    available = True

    def protect(self, data: bytes) -> bytes:
        return b"PROT" + bytes(b ^ 0x5A for b in data)

    def unprotect(self, data: bytes) -> bytes:
        if not data.startswith(b"PROT"):
            raise OSError("not ours")
        return bytes(b ^ 0x5A for b in data[4:])


@pytest.fixture
def env(tmp_path):
    db = Database(tmp_path / "gw.sqlite")
    store = RememberStore(db, tmp_path / "remember.bin", FakeProtection())
    uid = db.add_user("a@x.com", b"hash", "Ann")
    yield db, store, uid, tmp_path
    db.close()


# ---------------------------------------------------------------- the store
def test_remember_then_restore_gives_the_same_learner_and_token(env):
    db, store, uid, _ = env
    assert store.restore() is None
    assert store.remember(uid, "refresh-1") is True
    assert store.restore() == (uid, "refresh-1")


def test_the_file_hides_the_key_and_the_token_and_the_database_keeps_only_a_hash(env):
    db, store, uid, tmp = env
    store.remember(uid, "refresh-SECRET-token")
    raw = (tmp / "remember.bin").read_bytes()
    assert b"refresh-SECRET-token" not in raw and b"user_id" not in raw and raw.startswith(b"PROT")
    (row,) = db.conn.execute("SELECT key_hash FROM remember_key").fetchall()
    assert len(row["key_hash"]) == 64 and "refresh" not in row["key_hash"]


def test_a_newer_refresh_token_replaces_the_old_one(env):
    db, store, uid, _ = env
    store.remember(uid, "refresh-1")
    store.update_refresh_token(uid, "refresh-2")
    assert store.restore() == (uid, "refresh-2")
    store.update_refresh_token(uid + 99, "someone-else")               # another learner's id changes nothing
    assert store.restore() == (uid, "refresh-2")


def test_forget_removes_the_file_and_the_hash(env):
    db, store, uid, tmp = env
    store.remember(uid)
    store.forget()
    assert not (tmp / "remember.bin").exists() and store.restore() is None
    assert db.conn.execute("SELECT COUNT(*) FROM remember_key").fetchone()[0] == 0
    store.forget()                                                     # nothing to forget is fine


def test_only_one_learner_is_remembered_at_a_time(env):
    db, store, uid, _ = env
    other = db.add_user("b@x.com", b"hash", "Bob")
    store.remember(uid)
    store.remember(other)
    assert store.restore() == (other, None)
    assert db.conn.execute("SELECT COUNT(*) FROM remember_key").fetchone()[0] == 1


@pytest.mark.parametrize("damage", ["garbage", "empty", "wrong_json", "missing_file"])
def test_a_damaged_or_missing_file_means_log_in_again_and_never_raises(env, damage):
    db, store, uid, tmp = env
    store.remember(uid)
    path = tmp / "remember.bin"
    if damage == "garbage":
        path.write_bytes(b"\x00\x01\x02 not a key")
    elif damage == "empty":
        path.write_bytes(b"")
    elif damage == "wrong_json":
        path.write_bytes(FakeProtection().protect(b'{"hello": 1}'))
    else:
        path.unlink()
    assert store.restore() is None


def test_a_key_from_another_database_or_a_forged_file_is_refused_and_forgotten(env, tmp_path):
    db, store, uid, tmp = env
    store.remember(uid, "r1")
    stolen = (tmp / "remember.bin").read_bytes()
    other_db = Database(tmp_path / "other.sqlite")                     # a different database has no matching hash
    other_db.add_user("a@x.com", b"hash", "Ann")
    other_store = RememberStore(other_db, tmp_path / "copy.bin", FakeProtection())
    (tmp_path / "copy.bin").write_bytes(stolen)
    assert other_store.restore() is None
    store.remember(uid, "r2")                                          # a new key invalidates the earlier file: replaying the old one fails
    (tmp / "remember.bin").write_bytes(stolen)
    assert store.restore() is None
    other_db.close()


def test_a_deleted_account_is_not_restored(env):
    db, store, uid, _ = env
    store.remember(uid)
    db.conn.execute("PRAGMA foreign_keys = OFF")
    db.conn.execute("DELETE FROM user WHERE id = ?", (uid,))
    db.conn.commit()
    assert store.restore() is None


def test_where_nothing_can_be_protected_nothing_is_kept(env):
    db, _, uid, tmp = env
    store = RememberStore(db, tmp / "none.bin", NoProtection())
    assert store.remember(uid, "refresh") is False and not (tmp / "none.bin").exists() and store.restore() is None


def test_an_in_memory_database_has_no_store(tmp_path):
    assert RememberStore.for_database(Database(":memory:")) is None
    db = Database(tmp_path / "x.sqlite")
    assert RememberStore.for_database(db, FakeProtection()).path == tmp_path / "remember.bin"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows protection only")
def test_windows_protection_round_trips_hides_the_secret_and_refuses_tampering():
    p = WindowsProtection()
    secret = b"refresh-token-SECRET-123"
    blob = p.protect(secret)
    assert secret not in blob and p.unprotect(blob) == secret
    with pytest.raises(OSError):
        p.unprotect(blob[:-3] + b"xyz")


# ---------------------------------------------------------------- accounts
class FakeCloud:
    configured = True

    def __init__(self):
        self.mode = "ok"                                               # ok | offline | revoked
        self.refreshes = 0

    def refresh(self, session):
        self.refreshes += 1
        if self.mode == "offline":
            raise CloudUnavailable("offline")
        if self.mode == "revoked":
            raise CloudAuthError("revoked")
        return CloudSession(session.user_id, session.email, session.display_name, f"access-{self.refreshes}", f"refresh-{self.refreshes + 1}")


def test_a_local_account_stays_signed_in(env):
    db, store, uid, _ = env
    acc = Accounts(db, None, store)
    assert acc.remember_me(_user(db.get_user(uid)), True) is True
    fresh = Accounts(db, None, store)                                   # the next run
    got = fresh.auto_login()
    assert got is not None and got.email == "a@x.com" and fresh.cloud_session is None and not fresh.offline_login


def test_unticking_the_box_forgets_and_the_next_run_asks_for_the_password(env):
    db, store, uid, _ = env
    acc = Accounts(db, None, store)
    user = _user(db.get_user(uid))
    acc.remember_me(user, True)
    assert acc.remember_me(user, False) is False
    assert Accounts(db, None, store).auto_login() is None


def test_log_out_forgets(env):
    db, store, uid, _ = env
    acc = Accounts(db, None, store)
    acc.remember_me(_user(db.get_user(uid)), True)
    acc.sign_out()
    assert Accounts(db, None, store).auto_login() is None


def test_an_online_account_goes_online_again_with_its_refresh_token_and_keeps_the_newest_one(env):
    db, store, _, _ = env
    cloud = FakeCloud()
    uid = db.add_user("o@x.com", b"hash", "Olly")
    db.set_remote_id(uid, "uuid-9")
    first = Accounts(db, cloud, store)
    first.cloud_session = CloudSession("uuid-9", "o@x.com", "Olly", "access-0", "refresh-1")
    first.remember_me(_user(db.get_user(uid)), True)
    nxt = Accounts(db, cloud, store)                                    # the next run
    user = nxt.auto_login()
    assert user.email == "o@x.com" and nxt.cloud_session.access_token == "access-1" and not nxt.offline_login
    assert store.restore() == (uid, "refresh-2")                        # the rotated token was saved
    nxt.cloud_session = CloudSession("uuid-9", "o@x.com", "Olly", "access-5", "refresh-7")      # the sync or the AI service refreshed it later
    assert store.restore() == (uid, "refresh-7")


def test_with_no_connection_it_opens_on_this_computers_copy_and_says_offline(env):
    db, store, _, _ = env
    cloud = FakeCloud()
    uid = db.add_user("o@x.com", b"hash", "Olly")
    db.set_remote_id(uid, "uuid-9")
    a = Accounts(db, cloud, store)
    a.cloud_session = CloudSession("uuid-9", "o@x.com", "Olly", "access-0", "refresh-1")
    a.remember_me(_user(db.get_user(uid)), True)
    cloud.mode = "offline"
    nxt = Accounts(db, cloud, store)
    user = nxt.auto_login()
    assert user is not None and nxt.offline_login and nxt.cloud_session is None
    assert store.restore() == (uid, "refresh-1")                        # still remembered: the next run with a connection goes online


def test_a_revoked_online_sign_in_asks_for_the_password_and_forgets(env):
    db, store, _, _ = env
    cloud = FakeCloud()
    uid = db.add_user("o@x.com", b"hash", "Olly")
    db.set_remote_id(uid, "uuid-9")
    a = Accounts(db, cloud, store)
    a.cloud_session = CloudSession("uuid-9", "o@x.com", "Olly", "access-0", "refresh-1")
    a.remember_me(_user(db.get_user(uid)), True)
    cloud.mode = "revoked"
    assert Accounts(db, cloud, store).auto_login() is None
    cloud.mode = "ok"
    assert Accounts(db, cloud, store).auto_login() is None             # forgotten for good


def test_an_online_account_remembered_without_a_refresh_token_is_not_trusted(env):
    db, store, _, _ = env
    cloud = FakeCloud()
    uid = db.add_user("o@x.com", b"hash", "Olly")
    db.set_remote_id(uid, "uuid-9")
    a = Accounts(db, cloud, store)
    a.remember_me(_user(db.get_user(uid)), True)                        # no online session at that moment
    assert Accounts(db, cloud, store).auto_login() is None


def test_without_a_store_nothing_is_ever_kept(env):
    db, _, uid, _ = env
    acc = Accounts(db)
    assert acc.remember_me(_user(db.get_user(uid)), True) is False and acc.auto_login() is None
    acc.sign_out()                                                      # fine


# ---------------------------------------------------------------- the window
pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication  # noqa: E402

from app.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def start(tmp_path, qapp, **kw):
    db = Database(tmp_path / "gw.sqlite")
    store = RememberStore(db, tmp_path / "remember.bin", FakeProtection())
    return MainWindow(db, sync=True, remember_store=store, auto_login=True, **kw)


def sign_up(w, keep=True):
    w.login.remember_box.setChecked(keep)
    w.login.email.setText("a@x.com")
    w.login.password.setText("correct horse")
    w.login.name.setText("Ann")
    w.login.do_register()


def test_the_box_is_off_by_default_and_hidden_while_resetting_a_password(qapp, tmp_path):
    w = start(tmp_path, qapp)
    assert not w.login.remember_box.isChecked() and "Keep me signed in" in w.login.remember_box.text()
    w.login.show_reset(True)
    assert not w.login.remember_box.isVisibleTo(w.login)
    w.login.show_reset(False)
    assert w.login.remember_box.isVisibleTo(w.login)
    w.close()
    w.db.close()


def test_a_ticked_login_goes_straight_home_at_the_next_start(qapp, tmp_path):
    w = start(tmp_path, qapp)
    assert w.current_screen() is w.login
    sign_up(w, keep=True)
    assert w.current_screen() is w.home
    w.close()
    w.db.close()
    w2 = start(tmp_path, qapp)                                          # the next run of the app
    assert w2.current_screen() is w2.home and w2.user is not None and w2.user.email == "a@x.com"
    w2.close()
    w2.db.close()


def test_an_unticked_login_shows_the_login_screen_at_the_next_start(qapp, tmp_path):
    w = start(tmp_path, qapp)
    sign_up(w, keep=False)
    w.close()
    w.db.close()
    w2 = start(tmp_path, qapp)
    assert w2.current_screen() is w2.login and w2.user is None
    w2.close()
    w2.db.close()


def test_logging_out_ends_it_for_the_next_start(qapp, tmp_path):
    w = start(tmp_path, qapp)
    sign_up(w, keep=True)
    w.on_logout()
    assert w.current_screen() is w.login and not (tmp_path / "remember.bin").exists()
    w.close()
    w.db.close()
    w2 = start(tmp_path, qapp)
    assert w2.current_screen() is w2.login
    w2.close()
    w2.db.close()


def test_the_first_run_welcome_still_shows_after_staying_signed_in(qapp, tmp_path):
    w = start(tmp_path, qapp, show_welcome=True)
    sign_up(w)
    assert w.current_screen() is w.onboarding
    w.close()
    w.db.close()
    w2 = start(tmp_path, qapp, show_welcome=True)                       # welcome was never finished: it shows again, signed in
    assert w2.user is not None and w2.current_screen() is w2.onboarding
    w2.onboarding.start_button.click()
    assert w2.current_screen() is w2.home
    w2.close()
    w2.db.close()


def test_a_session_left_before_closing_is_waiting_after_the_restart(qapp, tmp_path):
    w = start(tmp_path, qapp)
    sign_up(w)
    w.add_demo_tutorials()
    tid = w.db.list_tutorials(w.user.id)[0]["id"]
    w.open_session(tid)
    w.session.start_button.click()
    w.session.done_button.click()
    w.close()
    w.db.close()
    w2 = start(tmp_path, qapp)
    assert w2.current_screen() is w2.home and w2.home.session_button.text() == "Continue session"
    w2.open_session(tid)
    assert w2.session.engine.position == 2
    w2.close()
    w2.db.close()


def test_the_privacy_screen_tells_the_learner_about_the_key(qapp, tmp_path):
    from PyQt6.QtWidgets import QLabel
    w = start(tmp_path, qapp)
    sign_up(w)
    w.open_privacy()
    text = " ".join(lab.text() for lab in w.privacy.findChildren(QLabel))
    assert "Keep me signed in" in text and "never your password" in text and "Log Out removes it" in text
    w.close()
    w.db.close()


def test_logging_in_without_touching_the_box_keeps_nobody_signed_in(qapp, tmp_path):
    w = start(tmp_path, qapp)
    w.login.email.setText("a@x.com")
    w.login.password.setText("correct horse")
    w.login.name.setText("Ann")
    w.login.do_register()                                              # the box was never ticked
    assert w.current_screen() is w.home and not (tmp_path / "remember.bin").exists()
    w.close()
    w.db.close()
    w2 = start(tmp_path, qapp)
    assert w2.current_screen() is w2.login
    w2.close()
    w2.db.close()
