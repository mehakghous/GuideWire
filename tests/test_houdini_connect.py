"""Connect Houdini (vision/houdini_connect.py): the package file, the states, the per-application probe file, and what the session says when Houdini cannot be seen inside."""
from __future__ import annotations

import json
from pathlib import Path

from vision import houdini_connect as hc
from vision import probe_client
from vision.probes import probe_core


def test_connect_writes_one_package_file_and_disconnect_removes_it(tmp_path):
    pref = tmp_path / "houdini22.0"
    (pref).mkdir()
    (pref / "houdini.env").write_text("KEEP=1")                    # the learner's own settings
    path = hc.connect(pref)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert path == pref / "packages" / "guidewire.json"
    assert data["enable"] is True and data["hpath"][0].endswith("/vision/houdini_pkg") and "\\" not in data["hpath"][0]
    assert data["env"] == [{"GUIDEWIRE_ROOT": hc.root_dir().as_posix()}]
    assert (pref / "houdini.env").read_text() == "KEEP=1"           # untouched
    assert hc.installed(pref)
    assert hc.disconnect(pref) is True and not path.exists() and hc.disconnect(pref) is False
    assert (pref / "houdini.env").exists()


def test_package_points_at_a_folder_that_has_the_startup_script():
    root = hc.root_dir()
    scripts = root / "vision" / "houdini_pkg" / "python3.13libs"
    assert "houdini_probe.register()" in (scripts / "pythonrc.py").read_text(encoding="utf-8")
    assert not (root / "vision" / "houdini_pkg" / "scripts").exists()        # those run only the first one found: they would replace the learner's own


def test_states(tmp_path):
    pref = tmp_path / "houdini22.0"
    s = hc.status(pref, answering=False, file_live=False)
    assert (s.state, s.can_connect, s.can_disconnect) == (hc.NOT_CONNECTED, True, False)
    hc.connect(pref)
    s = hc.status(pref, answering=False, file_live=False)
    assert (s.state, s.can_connect, s.can_disconnect) == (hc.RESTART, False, True)
    s = hc.status(pref, answering=False, file_live=True)               # Houdini is running but has not answered yet
    assert s.state == hc.STARTING and not s.can_connect
    assert hc.status(pref, answering=True).state == hc.LIVE


def test_pref_dir_uses_the_pinned_version_and_the_learners_override(monkeypatch, tmp_path):
    monkeypatch.delenv("HOUDINI_USER_PREF_DIR", raising=False)
    assert hc.pref_dir("22.0.466").name == "houdini22.0"
    monkeypatch.setenv("HOUDINI_USER_PREF_DIR", str(tmp_path / "my__HVER__"))
    assert hc.pref_dir("22.0.466") == tmp_path / "my22.0"


def test_each_probe_has_its_own_connection_file(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert Path(probe_core.info_path("houdini")).name == "probe.houdini.json"
    assert Path(probe_core.info_path("maya")).name == "probe.maya.json"
    assert Path(probe_core.info_path()).name == "probe.json"
    assert Path(probe_client._info_path("houdini")).name == "probe.houdini.json"
    assert Path(probe_client._info_path("blender")).name == "probe.json"
    assert Path(probe_client._info_path()).name == "probe.json"


def test_starting_and_stopping_a_probe_uses_its_own_file(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    blender = Path(probe_core.info_path()); blender.parent.mkdir(parents=True)
    blender.write_text("{}")
    server = probe_core.start("houdini", lambda p, a: {})
    try:
        assert Path(probe_core.info_path("houdini")).exists() and blender.exists()
    finally:
        probe_core.stop(server, "houdini")
    assert not Path(probe_core.info_path("houdini")).exists() and blender.exists()        # Blender's file is not removed by Houdini stopping
