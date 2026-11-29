"""Plain, step-grounded answers for a question asked inside a session when the AI model is off or unavailable.

The rules route (ingestion/followup.py) answers in the tone of a log ("No alternative is documented for this step in my sources") and, for many everyday questions, does not know a tutorial is open at all. Here the
learner's question is read for what it asks (why, how, where, what he said, how to tell it worked, another way, lost) and answered from the step's own content: its goal, reason, how-to, check, the instructor's
quotes with their times, and the neighbouring steps. A part the tutorial does not give is said to be missing, in a sentence that tells the learner what they can do instead. Nothing is invented.
"""
from __future__ import annotations

import re

from shared.step_record import Step, StepList

from .step_timing import clock, trusted_range

_KINDS: list[tuple[str, re.Pattern]] = [(k, re.compile(p, re.I)) for k, p in (
    ("lost", r"^\W*(i'?m|i am|im)?\s*(lost|confused|stuck)\b|\bwhat (do|should) i do\b|\bwhere am i\b"),
    ("said", r"\bwhat (does|did) (he|she|they|the (instructor|guy|teacher|narrator)) (say|do|mean)\b|\bwhat('?s| is) (he|she) (saying|doing)\b|\bin the video\b"),
    ("worked", r"\bhow (do|can) i (know|tell|check|see|verify)\b|\b(did|has) it work(ed)?\b|\bwhat should i see\b|\bis (this|it) (right|correct)\b"),
    ("alternative", r"\b(another|other|different|alternative) (way|method|option)\b|\banother way\b"),
    ("shortcut", r"\bshort ?cut\b|\bhotkey\b|\bkeyboard\b|\bwhich key\b"),
    ("where", r"\bwhere (do i|can i|is|are|would i)\b|\bwhere to find\b|\bwhich (menu|panel|tab)\b"),
    ("why", r"\bwhy\b|\bwhat('?s| is) (this|that|it) for\b|\bpurpose\b"),
    ("before", r"\b(previous|last|before)\b.*\bstep\b|\bwhat did i (just )?do\b"),
    ("how", r"\bhow (do|can|should|would) i\b|\bhow to\b|\bshow me how\b"),
    ("what", r"\bwhat does (this|that|it)\b|\bwhat (is|are) (this|that)\b|\bwhat happens\b"),
)]


# questions that look like these kinds but are about something else (undoing, a word, a version, something that failed): left to the rules route or the model
_ELSEWHERE = re.compile(r"\b(undo|redo|mistake|wrong|error|version|older|newer|update|word|term|mean(s|ing)?|nothing|not working|didn'?t work|doesn'?t work|broke|crash(ed|es)?)\b", re.I)


def kind_of(text: str) -> str | None:
    if _ELSEWHERE.search(text or ""):
        return None
    for kind, pat in _KINDS:
        if pat.search(text or ""):
            return kind
    return None


def _first_sentence(text: str) -> str:
    return text.strip().rstrip(".") + "."


def _how(step: Step) -> str:
    return " ".join(f"{i}. {_first_sentence(h.text)}" for i, h in enumerate(step.how_to[:6], 1))


def _where_in_video(step: Step) -> str:
    r = trusted_range(step)
    return f" It starts at {clock(r[0])} in the video." if r else ""


def answer(kind: str, sl: StepList, n: int) -> str | None:
    """The answer for a question of this kind on step number `n` (1-based), or None when the rules route should handle it."""
    if not 1 <= n <= len(sl.steps):
        return None
    st = sl.steps[n - 1]
    prev_s = sl.steps[n - 2] if n >= 2 else None
    next_s = sl.steps[n] if n < len(sl.steps) else None
    if kind == "lost":
        out = f"You are on step {n} of {len(sl.steps)}: {_first_sentence(st.goal)}"
        if st.how_to:
            out += " " + _how(st)
        if next_s is not None:
            out += f" After that comes: {_first_sentence(next_s.goal)}"
        return out + " Press Done when you have finished it."
    if kind == "why":
        if st.why:
            return f"{_first_sentence(st.why)} (That is what the tutorial gives for step {n}.)"
        tail = f" Right before it you did: {_first_sentence(prev_s.goal)}" if prev_s is not None else ""
        return (f"The tutorial does not say why it does \"{st.goal.rstrip('.')}\".{tail} Turn on the AI model in Privacy for a general explanation, or watch the video at this step."
                + _where_in_video(st))
    if kind == "what":
        return f"Step {n} is: {_first_sentence(st.goal)}" + (f" {_first_sentence(st.result)}" if st.result else "") + (f" How: {_how(st)}" if st.how_to else "")
    if kind == "how":
        if not st.how_to:
            return f"The tutorial gives only the goal for this step: {_first_sentence(st.goal)}" + _where_in_video(st)
        return f"To {st.goal[:1].lower() + st.goal[1:].rstrip('.')}: {_how(st)}"
    if kind == "where":
        ui = [a.ui_element for a in st.actions if a.ui_element]
        if ui:
            return "The step points to: " + "; ".join(dict.fromkeys(ui)) + "."
        if st.how_to:
            return f"The tutorial says: {_how(st)}"
        return "The tutorial does not name where this is." + _where_in_video(st) + " Watch the video at this step to see where he clicks."
    if kind == "worked":
        if st.check:
            return "You should see: " + " ".join(_first_sentence(h.text) for h in st.check[:4])
        return "The tutorial does not say what you should see after this step." + (f" The next step starts from it: {_first_sentence(next_s.goal)}" if next_s is not None else "")
    if kind == "alternative":
        if st.alternatives:
            return "Other ways: " + "; ".join(st.alternatives[:4]) + "."
        return f"The tutorial shows one way: {_first_sentence(st.how_to[0].text) if st.how_to else _first_sentence(st.goal)} Turn on the AI model in Privacy to ask for other ways."
    if kind == "shortcut":
        keys = [k for a in st.actions for k in a.keys]
        if keys:
            return "The step uses: " + ", ".join(dict.fromkeys(keys)) + "."
        return "The tutorial does not mention a keyboard shortcut for this step. Turn on the AI model in Privacy to ask about shortcuts."
    if kind == "said":
        q = [e for e in st.evidence if e.strip()]
        if q:
            r = trusted_range(st)
            return (f"At {clock(r[0])} " if r else "") + "he says: " + " / ".join(f"\"{e.strip()[:200]}\"" for e in q[:3])
        return "I only have the notes GuideWire made from the video, not what he says word for word." + _where_in_video(st) + " Use the video button to watch this step."
    if kind == "before":
        return f"Step {n - 1} was: {_first_sentence(prev_s.goal)}" if prev_s is not None else "This is the first step, so there is nothing before it."
    return None
