"""Runs inside Maya when it starts. Maya finds it because the module file GuideWire writes (vision/maya_connect.py) points at this folder; Maya runs every module's userSetup.py, so the
learner's own userSetup.py still runs. Starts GuideWire's read-only probe (vision/probes/maya_probe.py): it only reports where things are on screen and changes nothing in the scene.
"""
import os
import sys

import maya.utils


def _guidewire_start():
    root = os.environ.get("GUIDEWIRE_ROOT")
    if not root:
        return
    for folder in (root, os.path.join(root, "vision", "probes")):
        if folder not in sys.path:
            sys.path.append(folder)
    try:
        import maya_probe
        maya_probe.register()
    except Exception as e:                    # never stop Maya from starting
        print("GuideWire probe not started:", type(e).__name__, e)


maya.utils.executeDeferred(_guidewire_start)       # after the interface exists: the probe reads Maya's own widgets
