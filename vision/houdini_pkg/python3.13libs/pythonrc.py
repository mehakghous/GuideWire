"""Runs inside Houdini when its Python starts. Added to Houdini's search path by the package file GuideWire writes (vision/houdini_connect.py).

Houdini runs EVERY pythonrc.py on its search path, so the learner's own one still runs (123.py and 456.py run only the first one found, which is why they are not used).
Starts GuideWire's read-only probe. It changes nothing in Houdini and starts nothing twice. The folder name is the Python version of the pinned Houdini (22.0.466: Python 3.13).
"""
import os
import sys


def _start():
    try:
        import hou
        if not hou.isUIAvailable():           # hython / hbatch: nothing to look at
            return
    except Exception:
        return
    root = os.environ.get("GUIDEWIRE_ROOT")
    if not root:
        return
    folder = os.path.join(root, "vision", "probes")
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        import houdini_probe
        houdini_probe.register()
    except Exception as e:                    # never stop Houdini from starting
        print("GuideWire probe not started:", type(e).__name__, e)


_start()
