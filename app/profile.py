"""What a new learner tells GuideWire about themselves (the questions after "Create account"), and what the app does with it. No Qt in here.

The answers are stored with the learner's other preferences (app/accounts.py), so they follow them between computers like the rest:
  level   "beginner" | "intermediate" | "advanced"
  apps    a list of "blender" | "maya" | "houdini"
  goal    one of GOALS (what to learn first)
  style   "quick" | "detailed" | "video"      (how they like to learn)
Every answer is optional. Anything that is not one of the offered values is dropped, so a hand-edited or old preference can never break a screen.
"""
from __future__ import annotations

from typing import Any

# (stored value, what the learner reads)
LEVELS = (("beginner", "Brand new to 3D"), ("intermediate", "I know the basics"), ("advanced", "I'm experienced"))
APPS = (("blender", "Blender"), ("maya", "Maya"), ("houdini", "Houdini"))
GOALS = (("modeling", "Modeling"), ("rigging", "Rigging"), ("animation", "Animation"), ("shading", "Shading and materials"), ("simulation", "Simulation and FX"),
         ("exploring", "Just exploring"))
STYLES = (("quick", "Short, quick steps"), ("detailed", "Detailed explanations"), ("video", "Watching videos"))

_ALLOWED = {"level": {v for v, _ in LEVELS}, "goal": {v for v, _ in GOALS}, "style": {v for v, _ in STYLES}}
_APP_VALUES = {v for v, _ in APPS}
_LABEL = {v: label for group in (LEVELS, APPS, GOALS, STYLES) for v, label in group}
_GOAL_PHRASE = {"modeling": "model things", "rigging": "rig a character", "animation": "animate a character", "shading": "make materials", "simulation": "make simulations and effects",
                "exploring": "learn the basics"}
_LEVEL_WORDS = {"beginner": "a beginner", "intermediate": "someone with the basics", "advanced": "experienced"}


def clean(answers: dict[str, Any]) -> dict[str, Any]:
    """Only the valid answers, in the stored form. Nothing answered gives an empty dict."""
    out: dict[str, Any] = {}
    for key, allowed in _ALLOWED.items():
        value = answers.get(key)
        if isinstance(value, str) and value in allowed:                 # a list, a number or anything else odd is simply ignored
            out[key] = value
    apps = answers.get("apps")
    if isinstance(apps, (list, tuple)):
        picked = [a for a in dict.fromkeys(a for a in apps if isinstance(a, str)) if a in _APP_VALUES]
        if picked:
            out["apps"] = picked
    return out


def answered(prefs: dict[str, Any]) -> dict[str, Any]:
    return clean(prefs)


def describe(prefs: dict[str, Any]) -> str:
    """One line for the Home page, for example "Beginner · Blender · learning rigging". Empty when nothing was answered."""
    a = clean(prefs)
    parts: list[str] = []
    if "level" in a:
        parts.append({"beginner": "Beginner", "intermediate": "Some experience", "advanced": "Experienced"}[a["level"]])
    if "apps" in a:
        parts.append(" and ".join(_LABEL[x] for x in a["apps"]))
    if a.get("goal") and a["goal"] != "exploring":
        parts.append("learning " + _LABEL[a["goal"]].lower())
    return " · ".join(parts)


def default_app(prefs: dict[str, Any]) -> str | None:
    """The application a screen should start on: the first one the learner uses."""
    apps = clean(prefs).get("apps")
    return apps[0] if apps else None


def only_app(prefs: dict[str, Any]) -> str | None:
    """The application when the learner uses exactly one (Find a tutorial then searches in it instead of guessing from the words)."""
    apps = clean(prefs).get("apps")
    return apps[0] if apps and len(apps) == 1 else None


def search_example(prefs: dict[str, Any]) -> str:
    """The grey example in the Find a tutorial box, in the learner's own terms (the same sentence as before when nothing was answered)."""
    a = clean(prefs)
    who = _LEVEL_WORDS.get(a.get("level", "beginner"), "a beginner")
    what = _GOAL_PHRASE.get(a.get("goal", ""), "rig a leg with IK")
    where = _LABEL[a["apps"][0]] if a.get("apps") else "Maya"
    return f"What do you want to learn? e.g. I am {who} and want to {what} in {where}"
