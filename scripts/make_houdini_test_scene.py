"""Build the small Houdini scene the Houdini highlight tests use. Run with Houdini's own Python (it has `hou`):

    & "C:\Program Files\Side Effects Software\Houdini 22.0.466\bin\hython.exe" scripts\make_houdini_test_scene.py

Writes local_data/houdini_test_scene.hip: /obj/geo1 with box1, packfolder1 (box1 wired into it, selected) and skeleton1.
"""
from pathlib import Path

import hou

out = Path(__file__).resolve().parents[1] / "local_data" / "houdini_test_scene.hip"
out.parent.mkdir(exist_ok=True)
geo = hou.node("/obj").createNode("geo", "geo1")
box = geo.createNode("box", "box1")
pack = geo.createNode("packfolder", "packfolder1")
skel = geo.createNode("kinefx::skeleton", "skeleton1")
pack.setInput(0, box)
skel.setPosition((0, 0))
box.setPosition((3, 0))
pack.setPosition((3, -2))
pack.setCurrent(True, clear_all_selected=True)
hou.hipFile.save(str(out))
print("saved", out, [c.name() for c in geo.children()])
