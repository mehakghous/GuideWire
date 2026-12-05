"""Connect Houdini: lets GuideWire's read-only probe start with Houdini, without the learner typing anything.

Houdini's own way to add startup code is a package file (`<preferences>/packages/guidewire.json`). It adds `vision/houdini_pkg` to Houdini's search path; the script there starts the probe. Nothing of the
learner's own Houdini settings is edited, and `disconnect()` removes the one file. Nothing is written without the learner pressing Connect.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

PACKAGE_FILE = "guidewire.json"
CONSENT = ("Connect Houdini adds one small file to your Houdini preferences folder so that Houdini starts GuideWire's read-only probe by itself. "
           "The probe only reports where nodes and panels are on screen; it changes nothing. Press Disconnect to remove the file.")

NOT_CONNECTED, RESTART, STARTING, LIVE = "not_connected", "restart_houdini", "starting", "live"


def root_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def documents_dir() -> Path:
    """The learner's Documents folder (it may be redirected, for example to OneDrive)."""
    if sys.platform == "win32":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:     # type: ignore[attr-defined]  CSIDL_PERSONAL
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Documents"


def pref_dir(version: str | None = None) -> Path:
    """Houdini's user preferences folder for the pinned version (houdini22.0). HOUDINI_USER_PREF_DIR wins when the learner has set it."""
    env = os.environ.get("HOUDINI_USER_PREF_DIR")
    ver = ".".join((version or _pinned_version()).split(".")[:2])
    if env:
        return Path(env.replace("__HVER__", ver))
    return documents_dir() / f"houdini{ver}"


def _pinned_version() -> str:
    from vision.apps import profile
    return profile("houdini").version


def package_path(pref: Path | None = None) -> Path:
    return (pref or pref_dir()) / "packages" / PACKAGE_FILE


def package_content(root: Path | None = None) -> dict:
    r = (root or root_dir()).as_posix()                    # Houdini reads forward slashes on every platform
    return {"enable": True, "hpath": [f"{r}/vision/houdini_pkg"], "env": [{"GUIDEWIRE_ROOT": r}]}


@dataclass(frozen=True)
class Status:
    state: str            # NOT_CONNECTED | RESTART | STARTING | LIVE
    text: str             # plain words for the guide line
    can_connect: bool     # show the Connect button
    can_disconnect: bool


def installed(pref: Path | None = None) -> bool:
    p = package_path(pref)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("env") == package_content()["env"] and data.get("enable") is True


def probe_file_live() -> bool:
    """probe.houdini.json is there and the Houdini that wrote it is still running."""
    from vision.probe_client import probe_info
    return probe_info("houdini") is not None


def status(pref: Path | None = None, answering: bool | None = None, file_live: bool | None = None) -> Status:
    """Where the connection stands. `answering` (the probe was just read) is what the session knows; when it is not given the probe is read here."""
    if answering is None:
        from vision.probe_client import read_probe
        answering = read_probe(app="houdini", timeout=1.0) is not None
    if answering:
        return Status(LIVE, "Houdini is connected.", False, installed(pref))
    if (probe_file_live() if file_live is None else file_live):
        return Status(STARTING, "Houdini is still starting. GuideWire connects as soon as it has finished loading.", False, True)
    if installed(pref):
        return Status(RESTART, "GuideWire is set to connect when Houdini starts. Start (or restart) Houdini: it only reads this file when it starts, so a Houdini that is already open must be closed completely (File > Quit) and opened again.", False, True)
    return Status(NOT_CONNECTED, "GuideWire cannot see inside Houdini yet. Press Connect Houdini, then start Houdini.", True, False)


def connect(pref: Path | None = None) -> Path:
    """Write the package file. Returns its path. Existing file for GuideWire is replaced; no other file is touched."""
    p = package_path(pref)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(package_content(), indent=2), encoding="utf-8")
    return p


def disconnect(pref: Path | None = None) -> bool:
    """Remove the package file. True when there was one."""
    p = package_path(pref)
    try:
        p.unlink()
        return True
    except FileNotFoundError:
        return False
