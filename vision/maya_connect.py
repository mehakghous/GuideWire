"""Connect Maya: lets GuideWire's read-only probe start with Maya, without the learner pasting anything into the Script Editor.

Maya's own way to add startup code is a module file (`<Documents>/maya/modules/guidewire.mod`). It points at `vision/maya_pkg`, whose scripts/userSetup.py starts the probe. The learner's own Maya
settings and userSetup.py are not edited, and `disconnect()` removes the one file. Nothing is written without the learner pressing Connect. Same states and words as vision/houdini_connect.py.
"""
from __future__ import annotations

import os
from pathlib import Path

from vision.houdini_connect import LIVE, NOT_CONNECTED, RESTART, STARTING, Status, documents_dir, root_dir

MODULE_FILE = "guidewire.mod"
CONSENT = ("Connect Maya adds one small file to your Maya modules folder so that Maya starts GuideWire's read-only probe by itself. "
           "The probe only reports where menus, shelves and panels are on screen; it changes nothing in your scene. Press Disconnect to remove the file.")


def maya_dir() -> Path:
    """Maya's user folder: MAYA_APP_DIR when the learner has set it, else Documents/maya."""
    env = os.environ.get("MAYA_APP_DIR")
    return Path(env) if env else documents_dir() / "maya"


def module_path(base: Path | None = None) -> Path:
    return (base or maya_dir()) / "modules" / MODULE_FILE


def module_content(root: Path | None = None) -> str:
    r = (root or root_dir()).as_posix()                    # Maya reads forward slashes on every platform
    return f"+ GuideWire 1.0 {r}/vision/maya_pkg\nGUIDEWIRE_ROOT = {r}\n"


def installed(base: Path | None = None) -> bool:
    try:
        return module_path(base).read_text(encoding="utf-8") == module_content()
    except OSError:
        return False


def status(base: Path | None = None, answering: bool | None = None, file_live: bool | None = None) -> Status:
    """Where the connection stands. `answering` (the probe was just read) is what the session knows; when it is not given the probe is read here."""
    from vision.probe_client import probe_info, read_probe
    if answering is None:
        answering = read_probe(app="maya", timeout=1.0) is not None
    if answering:
        return Status(LIVE, "Maya is connected.", False, installed(base))
    if (probe_info("maya") is not None) if file_live is None else file_live:
        return Status(STARTING, "Maya is still starting. GuideWire connects as soon as it has finished loading.", False, True)
    if installed(base):
        return Status(RESTART, "GuideWire is set to connect when Maya starts. Start (or restart) Maya: it only reads this file when it starts, so a Maya that is already open must be closed and opened again.", False, True)
    return Status(NOT_CONNECTED, "GuideWire cannot see inside Maya yet. Press Connect Maya, then start Maya.", True, False)


def connect(base: Path | None = None) -> Path:
    """Write the module file. Returns its path. An existing file for GuideWire is replaced; no other file is touched."""
    p = module_path(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(module_content(), encoding="utf-8")
    return p


def disconnect(base: Path | None = None) -> bool:
    """Remove the module file. True when there was one."""
    try:
        module_path(base).unlink()
        return True
    except FileNotFoundError:
        return False
