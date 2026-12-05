"""Step extraction: written instructions or a public YouTube URL -> validated StepList.

Flow: prompt provider (schema-constrained JSON) -> parse -> sanitise to the closed predicate
vocabulary and add semantic flags -> structural validation. On a parse or structural failure the
provider is re-asked once with ALL violations listed; a second failure raises ExtractionError,
which carries the last parsed (unaccepted) StepList as `.partial` for inspection. Nothing is
silently clamped, dropped or repaired.

Prompt versions:
  v2  the prompt used in all live runs recorded in docs/ingestion-technical-plan.md (baseline,
      timestamps as seconds). Kept unchanged so experiments can compare against it.
  v3  OFFLINE-ONLY CANDIDATE, not yet evaluated live: timestamps as MM:SS (Gemini's documented
      convention), an explicit `support` field, a coverage instruction, a rule that expected
      state must change something, and permission to answer null instead of guessing.
"""
from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from shared.step_record import Action, StatePredicate, Step, StepKind, StepList, Support

from .identify import resolve_repeats
from .instructions import compose_instructions, windows_keys
from .profiles import AppProfile, get_profile
from .providers.base import LLMProvider, ProviderError, QuotaError
from .scene_chain import derive_state, flag_order_errors
from .timecode import parse_timestamp
from .validate import Issue, ValidationFailure, check_structure, refresh_coverage_warnings, sanitize_and_annotate

log = logging.getLogger(__name__)

DEFAULT_PROMPT_VERSION = "v2"  # stays the baseline until a live experiment justifies v3
PROMPT_VERSIONS = ("v2", "v3", "v4", "v5", "v6", "v7", "v8", "v9", "v10", "v10-nokb", "v10-outline", "v10-preds", "v10-hou", "v10-houpreds", "v11", "v12", "v13", "v14", "v15")


class ExtractionError(RuntimeError):
    def __init__(self, message: str, partial: StepList | None = None, issues: list[Issue] | None = None):
        super().__init__(message)
        self.partial = partial
        self.issues = issues or []


# The model is offered the seven kinds of schema 0.10. name_exists, attribute_exists and node_count (0.11) exist in the contract, the checker and the
# harness, but no prompt teaches them yet (that needs a live run, and it would change MODEL_SCHEMA_TAG and every cache key).
ModelPredicateKind = Literal["mode", "active_tool", "workspace", "selection_type", "panel_open", "property_equals", "node_exists"]


class DraftPredicate(BaseModel):
    """Model-facing predicate. Field names differ from the shared StatePredicate on purpose:
    live testing showed the model confused `target`/`value` and put the kind in `target`."""

    kind: ModelPredicateKind
    name: str = Field(description="the mode / tool id / workspace / selection type / panel name, or the property path")
    expected_value: str | float | None = Field(
        default=None, description="ONLY for kind=property_equals: the value the property must equal; otherwise null"
    )

    def to_state(self) -> StatePredicate:
        return StatePredicate(
            kind=self.kind,
            target=self.name,
            value=self.expected_value if self.kind == "property_equals" else None,
        )


class DraftHowTo(BaseModel):
    """Model-facing instruction line. `catalog` is not offered to the model: only we may add guidance the video did not show."""
    text: str
    support: Literal["shown", "said"]
    evidence: str | None = Field(default=None, description="what you saw or heard that supports this line: a quote, or a short description of the screen")


# "v10-preds" offers the model the three kinds of schema 0.11 as well, so renames, parameter edits and counts get a checkable end state. Only that version sees the wider schema; every other
# version keeps DraftPredicate exactly as it was (its request, its cache key and its recorded runs do not change).
ExtendedPredicateKind = Literal["mode", "active_tool", "workspace", "selection_type", "panel_open", "property_equals", "node_exists", "name_exists", "attribute_exists", "node_count"]


class DraftPredicateExt(DraftPredicate):
    kind: ExtendedPredicateKind
    name: str = Field(description="the mode / tool id / workspace / selection type / panel name, the property path, the node type, the name the learner typed (name_exists), or object.attribute (attribute_exists)")
    expected_value: str | float | None = Field(default=None, description="ONLY for kind=property_equals (the value the property must equal) and node_count (a whole number: at least this many exist); otherwise null")

    def to_state(self) -> StatePredicate:
        return StatePredicate(kind=self.kind, target=self.name, value=self.expected_value if self.kind in ("property_equals", "node_count") else None)


class DraftStep(BaseModel):
    """Shape the model is asked to produce (ids/order/flags are assigned by us)."""

    goal: str
    actions: list[Action] = Field(default_factory=list)
    start_state: list[DraftPredicate] = Field(default_factory=list)
    expected_state: list[DraftPredicate] = Field(default_factory=list)
    video_start_s: float | str | None = None  # seconds, or "MM:SS" / "H:MM:SS" (parsed deterministically)
    video_end_s: float | str | None = None
    alternatives: list[str] = Field(default_factory=list)
    version_dependent: list[str] = Field(default_factory=list)
    common_mistakes: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    kind: StepKind = Field(default="mechanics", description='"craft" when the result is judged by eye (timing, arcs, weight, feel) and has no checkable end state; otherwise "mechanics"')
    result: str | None = Field(default=None, description="one sentence: what the learner has after this step")
    how_to: list[DraftHowTo] = Field(default_factory=list, description="ordered imperative lines: what to select, which menu or panel to open, which setting to enter, only what the video shows or says")
    check: list[DraftHowTo] = Field(default_factory=list, description="how the learner can tell it worked, only if the video shows or says it")
    feature_id: str | None = Field(default=None, description="id from the feature list in the prompt (e.g. SKEL-01) when the step teaches that feature, else null")
    support: Support = "unknown"
    visual_evidence: str | None = None  # what is visible on screen (cursor target, key overlay, mode, shape)
    evidence: list[str] = Field(default_factory=list)

    @field_validator("video_start_s", "video_end_s", mode="after")
    @classmethod
    def _to_seconds(cls, v):
        return parse_timestamp(v)


class DraftStepList(BaseModel):
    app_version_tutorial: str | None = None
    title: str | None = None
    steps: list[DraftStep]


class DraftStepExt(DraftStep):
    start_state: list[DraftPredicateExt] = Field(default_factory=list)
    expected_state: list[DraftPredicateExt] = Field(default_factory=list)


class DraftStepListExt(DraftStepList):
    steps: list[DraftStepExt]


class DraftStepV11(DraftStepExt):
    """v11 adds `why`: the purpose of the step as the instructor explains it. Only v11 sees this field, so the request, cache key and recorded runs of every earlier version are unchanged."""
    why: str | None = Field(default=None, description="why the learner does this step, in one sentence, ONLY as the instructor says or clearly shows it; null when the video gives no reason")


class DraftStepListV11(DraftStepList):
    steps: list[DraftStepV11]


def _extended(prompt_version: str) -> bool:
    return prompt_version in ("v10-preds", "v10-houpreds", "v11", "v12", "v13", "v14", "v15")


def _draft_model(prompt_version: str) -> type[DraftStepList]:
    """The model-facing step-list shape for a prompt version."""
    if prompt_version in ("v11", "v12", "v13", "v14", "v15"):
        return DraftStepListV11
    return DraftStepListExt if _extended(prompt_version) else DraftStepList


_COMMON_RULES = """- One step = one learner goal achievable in a few actions. Keep tutorial order.
- actions: use verbs click, select, press_keys, drag, set_value, open_menu, other.
  Put the UI label EXACTLY as the tutorial shows/says it in ui_element (menu paths as "Add > Mesh > Cube").
  Never invent UI names. If the tutorial says "click this" and you cannot tell what, use verb "other",
  leave ui_element null, and lower confidence."""


def build_system_prompt(profile: AppProfile, version: str = DEFAULT_PROMPT_VERSION) -> str:
    # "v10-nokb" and "v10-outline" are v10 with the knowledge block removed or replaced by typical sequences: a measured experiment (docs/evaluation_report_2026-11-09.md), not a default.
    full_version = version
    version, _, kb_mode = version.partition("-")
    if kb_mode and (version != "v10" or kb_mode not in ("nokb", "outline", "preds", "hou", "houpreds")):
        raise ValueError(f"unknown prompt version {full_version!r}; choose from {PROMPT_VERSIONS}")
    # Blender gained a node vocabulary (objects, bones, constraints, modifiers) after the recorded runs; the frozen prompts v2 to v6 must not change, so only v7 shows it.
    node_line = f"\n  node_exists: {sorted(profile.nodes)} (a node or object of that type must exist)" if profile.nodes and (profile.name != "blender" or version in ("v7", "v8", "v9", "v10", "v11", "v12", "v13", "v14", "v15")) else ""
    vocab = f"""  mode: {sorted(profile.modes)}
  active_tool: {sorted(profile.tools)}
  workspace: {sorted(profile.workspaces)}
  selection_type: {sorted(profile.selection_types)}
  panel_open: {sorted(profile.panels)}{node_line}
  property_equals: name = property path, expected_value = expected value (only when a value is explicitly given).
  Predicate JSON looks like {{"kind": "mode", "name": "EDIT_MESH"}} or
  {{"kind": "property_equals", "name": "object.location.x", "expected_value": 2.0}}.
  `name` must be one of the listed strings exactly; do not put the kind in `name`."""
    if version in ("v11", "v12", "v13", "v14", "v15"):
        return _v11_system_prompt(profile, vocab, fine=version in ("v12", "v13", "v14", "v15"), houdini_fine=version in ("v13", "v14", "v15"), teaching=version if version in ("v14", "v15") else None)
    if version == "v2":
        return f"""You convert software tutorials into precise, ordered step records for {profile.name}.

Rules:
{_COMMON_RULES}
- expected_state: list ONLY conditions that are certain after the step, using ONLY these predicate kinds/targets:
{vocab}
  If the result of a step cannot be read from the application state (e.g. an aesthetic result), leave expected_state EMPTY.
  start_state follows the same rules and describes what must already hold before the step.
- confidence in [0,1]: lower it when inputs are invisible (keyboard/mouse not shown), narration is vague,
  or you infer anything. evidence: short quotes or observations that justify the step.
- Record alternatives the instructor mentions, controls that differ between software versions
  (version_dependent), and common mistakes only if stated or obvious.
- app_version_tutorial: only if the tutorial states or clearly shows a version, else null.
"""
    if version in ("v3", "v4", "v5", "v6", "v7", "v8", "v9", "v10"):
        base = f"""You convert software tutorials into precise, ordered step records for {profile.name}.

A tutorial has TWO sources of instruction. Extract BOTH:
  (a) what the instructor SAYS;
  (b) what the instructor visibly DOES on screen: cursor targets, clicks, menus opening, tool and mode changes
      (read the mode name in the header), selections, keys pressed, values changing, objects appearing, moving,
      rotating or being duplicated. Many tutorials draw key and mouse presses as overlay text in a screen corner
      (for example "Tab", "Ctrl + Z x2", "Shift + Left Mouse"): read them.
Instructors often keep performing a demonstration while they talk about something else. A spoken explanation must
NEVER replace a concrete operation you can see. If the screen shows operations while the narration is conceptual,
still emit one step per distinct operation.

Rules:
{_COMMON_RULES}
- Work through the whole video in time order and do not skip a stretch in which operations are visible. Include
  brief shortcut presses that are shown on screen. Group an identical operation repeated many times in a row
  (the same shortcut pressed 21 times) into ONE step and say how many times in the goal.
- Include only operations a learner would need to reproduce. Do not make a step out of every hover, camera
  movement or incidental UI change. Skip intros, outros, sponsor segments and explanation with nothing to do.
- support (required): "demonstrated" = visible on screen but not said; "narrated" = only said, nothing on screen
  shows it; "both" = said and shown; "inferred" = you are filling it in (rare, low confidence).
- visual_evidence: REQUIRED when support is "demonstrated" or "both": one short sentence on what is visible at
  that moment (the overlay text, the mode in the header, the cursor target, the shape before/after). Otherwise null.
  Describe only what you actually see. If you cannot see it, do not claim it.
- evidence: short text you actually heard or read. Do not fabricate quotes.
- Timestamps: video_start_s / video_end_s are "MM:SS" (or "H:MM:SS") positions in the video where the action
  begins and ends. They must lie inside the video. If you cannot locate the moment, use null. Never guess.
- Never invent a step to cover more of the video. If you are not sure an operation happened, leave it out or use
  support "inferred" with low confidence.
- expected_state: list ONLY conditions that are certain AFTER the step AND were not already true before it.
  If the step changes none of the listed state kinds, leave expected_state EMPTY. Use ONLY these predicate kinds/targets:
{vocab}
  start_state follows the same rules and describes what must already hold before the step.
- confidence in [0,1]: your honest estimate that this step is correct and complete.
- Record alternatives the instructor mentions, controls that differ between software versions
  (version_dependent), and common mistakes only if stated or obvious.
- app_version_tutorial: only if the tutorial states or clearly shows a version, else null.
"""
        return base + (_rigging_rules(profile, version) if version in ("v4", "v5", "v6", "v7", "v8", "v9", "v10") else "") + (_ACTIONABLE_RULES if version in ("v5", "v6", "v7", "v8", "v9", "v10") else "") + (_knowledge_notes(profile) if version in ("v6", "v7", "v8", "v9", "v10") and kb_mode != "nokb" else "") + (_knowledge_outlines(profile) if kb_mode == "outline" else "") + (_ATOMIC_RULES if version in ("v8", "v9", "v10") else "") + (_COVERAGE_RULES if version in ("v9", "v10") else "") + (_NO_PADDING_RULES if version == "v10" else "") + (_PREDICATE_RULES if kb_mode in ("preds", "houpreds") else "") + (_HOUDINI_RULES if kb_mode in ("hou", "houpreds") and profile.name == "houdini" else "")
    raise ValueError(f"unknown prompt version {full_version!r}; choose from {PROMPT_VERSIONS}")


# v11 (2026-11-22). A fresh prompt, not v10 plus more rules. Reading the recorded v10 runs against the human labels (docs/extraction_v11_report_2026-11-22.md) showed:
#   * stacked rules that contradict each other (v3 "one step per operation", v5 "split compound actions", v8 "one step per operation however small ... many dozens", v9 "no 15 s gap
#     without a step", v10 "never pad"): mode switches, single selections and each of five renames became steps of their own, and the coverage rule pushed the model to fill gaps;
#   * example names written into the rules were copied into the steps as if the video showed them: "Target Pattern" appears 0 times in runs without the Houdini rules and 19 to 46
#     times with them, never in what the instructor shows. Every example below is therefore a <placeholder>, never a real-looking name;
#   * no place for the instructor's reasons: narration was used only as evidence, so "why" was lost;
#   * an instructor's on-screen mistake (an undo, a redo) was either turned into steps or dropped along with its lesson.
# v11 asks for MEANINGFUL steps: one operation a learner would name as one thing to do, with every click, value and name inside it, and the reason the instructor gives.
def _v11_system_prompt(profile: AppProfile, vocab: str, fine: bool = False, houdini_fine: bool = False, teaching: str | None = None) -> str:
    """v11, or with `fine` v12: the same prompt with smaller steps (`_V12_STEP_RULES` in place of `_V11_STEP_RULES`)."""
    from .features import CRAFT_FEATURES, load_catalog
    feats = "\n".join(f"  {f.id}: {f.name}" for f in load_catalog().supported(profile.name, ("N", "P", "C")))
    node_example = NODE_EXAMPLES[profile.name]
    houdini = (_V13_HOUDINI_RULES if houdini_fine else """
HOUDINI NODE NETWORKS. A node is usually one step: create it (with the Tab menu or a shelf tool), connect it, and set the parameters the tutorial changes on it, all in that step's how_to, one
line per parameter with the exact parameter label and value shown in the parameter pane. Start a new step when the instructor moves to another node, or comes back later to change a node for a
new reason. Read parameter labels from the screen; if a label or value cannot be read, say so instead of guessing a likely name.
""") if profile.name == "houdini" else ""
    step_rules = ({"v14": _V14_STEP_RULES, "v15": _V15_STEP_RULES}.get(teaching or "", _V12_STEP_RULES)) if fine else _V11_STEP_RULES
    how_lines = "1 to 3" if fine else "ordered,"
    prompt = f"""You turn a software tutorial video for {profile.name} into the steps a learner follows to reproduce it in their own copy of {profile.name}.

USE BOTH SOURCES, FOR DIFFERENT THINGS.
- The SCREEN tells you WHAT is done and WHERE: the menus, buttons, panels, tools, modes, fields, the exact values and names typed or chosen, and the result that appears. Read overlay text
  that some videos draw for key and mouse presses.
- The NARRATION tells you WHY it is done and WHAT IT SHOULD ACHIEVE, plus details the screen cannot show (a key held down, a value said aloud).
- Combine them in every step. Never write an operation only because it is plausible or usual; never drop one the screen clearly shows because the narration does not mention it.

{step_rules}

STAY TRUE TO THE TUTORIAL.
- Keep the instructor's order.
- Use the tool, menu, panel, field, node and setting names EXACTLY as the screen shows them, and every value and name EXACTLY as typed or chosen. Do not translate between applications.
- Never invent an action, setting, value, name or technique the tutorial does not demonstrate or explain. If a detail is needed but cannot be read or heard, write the line without it and
  add "the exact <thing> is not readable in the video" to the step's assumptions. Never write "adjust as needed" when the video shows what was set.
- Do not skip an action the instructor teaches because it seems obvious; a beginner follows these steps without the video.
- If the instructor makes a mistake on screen and undoes or corrects it, write only the correct way as the step, and put the pitfall in common_mistakes ("<what went wrong> happens if
  <cause>; <how the instructor fixed it>"). Do not write steps for the mistake or the undo.
- If the instructor tests or demonstrates the result (moves a control to show it works), put that in the check lines of the step it tests. Make it a step of its own only when the instructor
  presents it as a stage of the tutorial ("now let's test the rig").

FIELDS.
- goal: one short imperative sentence naming the operation and its object ("<Do something> to <thing>").
- why: the purpose in one sentence, ONLY as the instructor says or clearly shows it; null when no reason is given. Never make up a reason.
- how_to: {how_lines} short, imperative lines covering everything the learner does in this step: what to select and where, the exact menu path ("<Menu> > <Item>"), button, tool,
  shortcut or field, every value and name. Give each line support "shown" (visible) or "said" (only narrated) and evidence (a short quote, or what the screen shows).
- result: one sentence on what the learner has after the step.
- check: how the learner can tell it worked, only as the video shows or says it.
- actions: the main UI elements and keys of the step, verbs click, select, press_keys, drag, set_value, open_menu, other. ui_element is the label EXACTLY as shown ("<Menu> > <Item>").
  Never invent UI names; if you cannot tell what was clicked, use verb "other" with ui_element null.
- support: "both" when said and shown, "demonstrated" when only shown, "narrated" when only said, "inferred" (rare, low confidence).
- visual_evidence: when support is "both" or "demonstrated", one sentence on what is visible (the overlay text, the header, the field and its value). evidence: short words actually heard
  or read. Never fabricate quotes.
- video_start_s / video_end_s: "MM:SS" (or "H:MM:SS") where the step's first action begins and its last ends, inside the video. Null only if you truly cannot locate it.
- confidence in [0,1]: your honest estimate that the step is correct and complete.
- alternatives, version_dependent, common_mistakes: only what the instructor says or shows.
- app_version_tutorial: only if the tutorial states or clearly shows a version, else null.
- kind: "craft" when the result is judged by eye (timing, arcs, weight, feel; for example {", ".join(sorted(CRAFT_FEATURES))}); otherwise "mechanics". A craft step has no expected_state.
- feature_id: when the step teaches one of these features, its id exactly; otherwise null. Never invent an id.
{feats}
- expected_state: conditions that are certain AFTER the step and were not true before it, using ONLY these kinds and names:
{vocab}
  node_exists: the type of a node or object the step creates ({node_example}).
  name_exists: the exact name the learner types for a node, object, bone or joint (use it when a step names things).
  attribute_exists: "<object>.<attribute>" as the editor shows it, when a step adds an attribute or parameter.
  node_count: a node or object type with expected_value = a whole number: at least that many exist.
  A setting switched on or off or given a value is property_equals with its path and value. Leave expected_state empty when none of these fits. Never invent a name, count or attribute.
  start_state follows the same rules and says what must already hold before the step.
{houdini}"""
    if teaching:
        for old, new in (_V15_REPLACEMENTS if teaching == "v15" else _V14_REPLACEMENTS):
            assert old in prompt, old[:60]
            prompt = prompt.replace(old, new, 1)
    return prompt


_V11_STEP_RULES = """WHAT ONE STEP IS.
- A step is one meaningful operation, decision or milestone: something a learner would name as one thing to do ("create the leg joint chain", "set up the IK handle on the leg",
  "name the leg joints"). It can contain several clicks, keys, selections and settings. Put those, in order, in how_to.
- Fold small enabling actions into the step they serve: switching mode or workspace, selecting the object or node to act on, opening the menu, panel, editor or dialog, choosing the tool.
  They become how_to lines, not steps ("In <Mode>, select <object>, then ...").
- Group related actions that belong to the same operation: several settings in one dialog or on one node; the same operation repeated on several items (name each item in how_to);
  creating something and immediately positioning it.
- Start a NEW step when the learner reaches a result worth checking before going on, when the operation's purpose changes, or when the instructor clearly moves to the next stage.
- Never split a step only to have more steps, and never merge two different purposes into one step to have fewer. Fewer, complete, accurate steps are better than many small ones.
- No steps for: intros, outros, recaps, sponsor segments, camera or view navigation that changes nothing, hovering, and talk with nothing to do."""

# v12 (2026-11-22). v11 steps were accurate but too big for a learner: "each step is so many mini steps" (a step of five operations: move, rotate, scale, then three extrudes), and a
# step checked only by its end result could not guide its middle parts. v12 keeps everything else of v11 and returns to about the earlier division: one operation with one visible result per step.
_V12_STEP_RULES = """WHAT ONE STEP IS.
- A step is ONE operation with ONE result the learner can see in the application: something is added, a mode or editor is switched, an option is turned on or off, a value or name is set,
  one element is moved, rotated, scaled or extruded, two things are connected, parented or constrained. A learner should be able to do it from 1 to 3 short how_to lines.
- A switch of mode (Edit Mode, Pose Mode, Object Mode, a viewport state) is a step of its own: later steps happen in that mode, and the learner can see that it worked.
- Each item that gets its own name, value or position is its own step: naming five joints is five steps; extruding three bones is three steps. Identical repeats with nothing that differs
  (pressing the same key several times) are one step that says how many times.
- Fold only pure preparation into the step it serves: selecting the object or node to act on, opening the menu, panel, dialog or editor that the step uses. They are the first how_to lines.
- If a step needs more than 3 how_to lines, it is probably two steps. Never merge two results into one step, and never split one operation into several steps.
- No steps for: intros, outros, recaps, sponsor segments, camera or view navigation that changes nothing, hovering, looking at or checking something, and talk with nothing to do."""


# v14 (2026-11-24). Written after a learner followed the Blender leg IK tutorial (PctSMB-RGsM) step by step with v12 and listed what the steps lacked. Every item traced to a rule of v11 and v12 itself:
#   * "no steps for looking at or checking something", "write only the correct way ... do not write steps for the mistake", "a test goes in the check lines": the stretches where the instructor moves the
#     controller to show the knee twisting, then clears the transforms, vanished (2:12 to 2:36), as did setting a bone twice and the "this does not work yet, the next steps fix it" thread;
#   * "why: ONE sentence": generic "To ..." lines; the instructor's concrete reason (the bone's X axis must point at the pole target; 90 or -90 depending on how the armature was built) was lost;
#   * no rule to define a term at its first use (controller bone, pole target, roll), or to say a direction ("forward", "backwards") or a value that depends on the setup.
# v14 changes only those rules (the replacements below). Everything else is v12's, word for word; v12 and v13 are unchanged.
# v14 (2026-11-24): the rules as they were when a learner found its output much better than v12's (steps not too coarse, every parent and unparent step present). v15 below adds the rules written
# afterwards (what to expect when nothing happens, two choices in one setting, cause and effect, never name a bone the video does not, a value with its test). They were measured to make steps
# coarser (about 34 to 24 steps on the leg IK video) and are kept as v15 for further testing.
_V14_STEP_RULES = """WHAT ONE STEP IS.
- A step is ONE operation with ONE result the learner can see in the application: something is added, a mode or editor is switched, an option is turned on or off, a value or name is set,
  one element is moved, rotated, scaled or extruded, two things are connected, parented or constrained, a transform is cleared or reset. A learner should be able to do it from 1 to 3 short how_to lines.
- A switch of mode (Edit Mode, Pose Mode, Object Mode, a viewport state) is a step of its own: later steps happen in that mode, and the learner can see that it worked.
- Each item that gets its own name, value or position is its own step: naming five joints is five steps; extruding three bones is three steps; setting the same thing on two bones is two steps, the
  second saying it is done the same way on the other bone. Identical repeats with nothing that differs (pressing the same key several times) are one step that says how many times.
- TRY, SEE, FIX. An instructor often does something, shows that it does not work yet (moves a controller and the knee twists; rotates a bone and the foot does not follow), and fixes it in the next
  steps. Keep that thread. The try is a step of its own ("Move the foot controller and watch the knee"), whose why says what goes wrong and what the next steps fix. Never jump to the fix as if the
  problem had not been shown. A reset, a clear or an undo that the instructor does to get back to a clean state is a step.
- Fold only pure preparation into the step it serves: selecting the object or node to act on, opening the menu, panel, dialog or editor that the step uses. They are the first how_to lines. A selection
  that only prepares the next action stays in the step of that action.
- If a step needs more than 3 how_to lines it is probably two steps. Never merge two results into one step, and never split one operation into several steps.
- No steps for: intros, outros, recaps, sponsor segments, camera or view navigation that changes nothing, hovering, and talk with nothing to do."""


_V14_REPLACEMENTS = (
    ("""- If the instructor makes a mistake on screen and undoes or corrects it, write only the correct way as the step, and put the pitfall in common_mistakes ("<what went wrong> happens if
  <cause>; <how the instructor fixed it>"). Do not write steps for the mistake or the undo.
- If the instructor tests or demonstrates the result (moves a control to show it works), put that in the check lines of the step it tests. Make it a step of its own only when the instructor
  presents it as a stage of the tutorial ("now let's test the rig").""",
     """- If the instructor slips (a wrong click, an undo he did not mean) and corrects it, write only the correct way as the step, and put the pitfall in common_mistakes ("<what went wrong> happens if
  <cause>; <how the instructor fixed it>"). A deliberate try that shows a problem the next steps solve is not a slip: it is a step (see TRY, SEE, FIX).
- If the instructor tests or demonstrates the result (moves a control to show it works), it is a step of its own when it teaches something (what the result looks like, what is still wrong); the check lines of
  the step it tests are enough when it only confirms."""),
    ("""- why: the purpose in one sentence, ONLY as the instructor says or clearly shows it; null when no reason is given. Never make up a reason.""",
     """- why: one to three short plain sentences, ONLY as the instructor says or clearly shows it; null when no reason is given. Never make up a reason. Say it in the context of what is on screen: the instructor's
  own reasoning with the concrete example he uses (which bone, which axis, what goes wrong), not a general sentence that starts "To ...". If he gives a condition ("it depends on how your armature was built",
  "it could also be minus 90"), say it. If the step uses a term the learner may not know (controller bone, pole target, roll, IK, constraint) and the instructor explains it, begin with a one-sentence plain
  definition, at the FIRST step that uses the term and not again. A step that shows something not working yet says so and names what fixes it."""),
    ("""  shortcut or field, every value and name. Give each line support""",
     """  shortcut or field, every value and name. Write directions the way the learner sees them (up, down, forward, backward, left, right, towards or away from the camera, along the named axis) and the amount
  when the video shows it; when the instructor says a value depends on the setup, give both ("90, or minus 90 if the axis points the other way"). Name keys the way a Windows keyboard does (Ctrl, Alt, Shift) and never add the Mac or other-system alternative. Give each line support"""),
)

_V15_STEP_RULES = """WHAT ONE STEP IS.
- A step is ONE operation with ONE result the learner can see in the application: something is added, a mode or editor is switched, an option is turned on or off, a value or name is set,
  one element is moved, rotated, scaled or extruded, two things are connected, parented or constrained, a transform is cleared or reset. A learner should be able to do it from 1 to 3 short how_to lines.
- A switch of mode (Edit Mode, Pose Mode, Object Mode, a viewport state) is a step of its own: later steps happen in that mode, and the learner can see that it worked.
- Each item that gets its own name, value or position is its own step: naming five joints is five steps; extruding three bones is three steps; setting the same thing on two bones is two steps, the
  second saying it is done the same way on the other bone. Identical repeats with nothing that differs (pressing the same key several times) are one step that says how many times.
- TRY, SEE, FIX. An instructor often does something, shows that it does not work yet (moves a controller and the knee twists; rotates a bone and the foot does not follow), and fixes it in the next
  steps. Keep that thread. The try is a step of its own ("Move the foot controller and watch the knee"), whose why says what goes wrong and what the next steps fix. Never jump to the fix as if the
  problem had not been shown. A reset, a clear or an undo that the instructor does to get back to a clean state is a step. In the how_to lines of a try, say what the learner should expect to see, including
  when NOTHING happens ("the foot does not move: this is expected, the next steps fix it"), so that nobody waits for a response that is not coming.
- SETTINGS THAT TAKE TWO CHOICES. Some fields show a second field only after the first one is filled (an object first, then which bone, channel or component of it; a type first, then its options). Write
  each choice as its own how_to line, in the order he does them, name each field as the screen labels it, and say that the second field appears after the first ("a second field, <name>, appears under
  <first field>"). When he says "select it one more time", "again" or "now pick the" he is making another choice: write it, do not fold it into the first.
- Fold only pure preparation into the step it serves: selecting the object or node to act on, opening the menu, panel, dialog or editor that the step uses. They are the first how_to lines. A selection
  that only prepares the next action stays in the step of that action.
- If a step needs more than 3 how_to lines (4 when a setting takes two choices), it is probably two steps. Never merge two results into one step, and never split one operation into several steps.
- No steps for: intros, outros, recaps, sponsor segments, camera or view navigation that changes nothing, hovering, and talk with nothing to do."""

_V15_REPLACEMENTS = (
    ("""- If the instructor makes a mistake on screen and undoes or corrects it, write only the correct way as the step, and put the pitfall in common_mistakes ("<what went wrong> happens if
  <cause>; <how the instructor fixed it>"). Do not write steps for the mistake or the undo.
- If the instructor tests or demonstrates the result (moves a control to show it works), put that in the check lines of the step it tests. Make it a step of its own only when the instructor
  presents it as a stage of the tutorial ("now let's test the rig").""",
     """- If the instructor slips (a wrong click, an undo he did not mean) and corrects it, write only the correct way as the step, and put the pitfall in common_mistakes ("<what went wrong> happens if
  <cause>; <how the instructor fixed it>"). A deliberate try that shows a problem the next steps solve is not a slip: it is a step (see TRY, SEE, FIX).
- If the instructor tests or demonstrates the result (moves a control to show it works), it is a step of its own when it teaches something (what the result looks like, what is still wrong); the check lines of
  the step it tests are enough when it only confirms."""),
    ("""- why: the purpose in one sentence, ONLY as the instructor says or clearly shows it; null when no reason is given. Never make up a reason.""",
     """- why: one to three short plain sentences, ONLY as the instructor says or clearly shows it; null when no reason is given. Never make up a reason. Say it in the context of what is on screen: the instructor's
  own reasoning with the concrete example he uses (which bone, which axis, what goes wrong), not a general sentence that starts "To ...". If he gives a condition ("it depends on how your armature was built",
  "it could also be minus 90"), say it. If the step uses a term the learner may not know (controller bone, pole target, roll, IK, constraint) and the instructor explains it, begin with a one-sentence plain
  definition, at the FIRST step that uses the term and not again. A step that shows something not working yet says so and names what fixes it. Get cause and effect the right way round: say what the
  setting or action does to the result as the instructor says it (what it limits, allows or breaks) and what he does instead. When a value depends on the setup, say what it has to achieve (for example that an axis must point at a target): that, not "it depends", is the reason."""),
    ("""- Do not skip an action the instructor teaches because it seems obvious; a beginner follows these steps without the video.""",
     """- Do not skip an action the instructor teaches because it seems obvious; a beginner follows these steps without the video.
- NAME BONES AND OBJECTS ONLY AS THE VIDEO DOES. When the instructor only points ("this bone", "the other one", "do the same with this one") and no name is readable on screen, never invent an anatomical or role
  name (toe, hip, knee, foot) for it. When he says "do the same thing with this bone" or "the other one", write the step as the SAME operation on the OTHER bone of the same kind, and say so ("select the other
  controller bone, the one you did not use in the previous step"). Otherwise refer to it by the role it was given when it was made earlier in this tutorial, or by what is visible, and add "which bone this is,
  is not stated in the video" to the step's assumptions."""),
    ("""  shortcut or field, every value and name. Give each line support""",
     """  shortcut or field, every value and name. Write directions the way the learner sees them (up, down, forward, backward, left, right, towards or away from the camera, along the named axis) and the amount
  when the video shows it; when the instructor says a value depends on the setup, give the value AND the test he uses to choose it, in the learner's terms ("Set Roll to 90, then check that the X axis points at the <target>; if it points away from it, use minus 90"): never just "depending on the setup". Name keys the way a Windows keyboard does (Ctrl, Alt, Shift) and never add the Mac or other-system alternative. Give each line support"""),
)


# v13 (2026-11-22) = v12 with the Houdini block replaced; for Blender and Maya the prompt is v12's, word for word. v12's Houdini rule ("a node is usually one step: create it, connect it and set the
# parameters it changes") kept Houdini steps as big as v11's: on the APEX FK tutorial 8 to 9 steps for 51 labelled actions, "Set Shape Override to box, adjust Shape Offset/Size, and assign a color" as one
# step, and the stretch where the instructor presses F for Modify mode and moves skeleton points left out. v13 gives Houdini the same one-result-per-step size as the other applications.
_V13_HOUDINI_RULES = """
HOUDINI NODE NETWORKS AND VIEWPORT STATES. These are steps of their own, in the order they happen:
- creating a node (with the Tab menu in the network editor, or a shelf tool) together with connecting it: the node's name as the network editor shows it, and what it is connected to (which input,
  when the video shows it);
- each parameter the instructor changes: the parameter's label exactly as the parameter pane shows it, and the exact value, expression, pattern or menu choice. A checkbox that only switches on a
  field the instructor fills in right after may share that field's step ("Turn on <checkbox> and set <field> to <value>"); different parameters are different steps;
- each key that starts, changes or ends a viewport state or tool (the key, and the state's name as the viewport shows it), and each element placed, moved or selected inside that state when it
  changes the result;
- each display, bypass or template flag switched on a node;
- going back to an earlier node to change it: a new step that names that node.
Read parameter labels and values from the screen. If a label or value cannot be read, write what was done without it and add "the exact <thing> is not readable in the video" to the step's
assumptions. Never write a likely-sounding label instead.
"""


_ACTIONABLE_RULES = """
ACTIONABLE STEPS. A beginner must be able to perform each step in the application without reopening the video.
- One step = one operation the learner performs and can check. Split a compound action ("duplicate the chain and rename it") into separate steps. Never replace a run of operations with one summary.
- how_to: ordered, short, imperative lines covering, wherever the video shows or says them: what to select (the object, joint or control, and in which window); the exact menu path, shelf
  button, tool, panel or shortcut, written as shown ("Skeleton > Orient Joint"); every setting and value typed or chosen; every name typed. Give each line support "shown" (visible on screen)
  or "said" (only narrated) and an evidence quote or a short description of the screen.
- NEVER write a menu location, button, shortcut, value or name that the video does not show or say, even if it is standard practice. If a needed detail cannot be read, omit it and add
  "detail not visible in the video" to the step's assumptions.
- check: how the learner can tell the step worked, only if the video shows or says it. Do not add generic checks.
- result: one sentence saying what the learner has after the step.
- No steps for introductions, recaps or talk with nothing to do.
"""


# v8 (2026-11-09). The first human-labelled comparison (docs/evaluation_report_2026-11-09.md) found that v7 steps cover several of a person's small actions each: 4 to 13 steps
# for 25 to 62 labelled actions, with whole stretches of some videos empty. v7 itself asks to group repeats and to skip incidental changes, so v8 states the opposite for
# operations a learner must perform, and puts it last so it wins over the earlier rules.
_ATOMIC_RULES = """
ATOMIC STEPS. These rules replace any earlier rule about grouping, summarising or leaving out small operations.
- Write ONE step per independent operation the learner performs, however small: a mode or state change (a key such as Tab, a mode menu, pressing Enter in the viewport to start or stop a tool),
  selecting a named object, joint, bone or node, choosing a tool, ticking or clearing a checkbox, choosing an item in a dropdown or menu, typing or changing a value, naming or renaming,
  opening or switching a panel, tab, editor, window or workspace, pressing a shortcut, connecting nodes, parenting, constraining.
- Never merge two independent operations into one step. "Create a skeleton and name it Base" is two steps: create it, then name it.
- Do not skip an operation because the instructor does not mention it. If the screen shows it (a mode label changes, a box is ticked, a panel opens, a value changes), it is a step with support
  "demonstrated". If it is only said, support "narrated".
- Keep the order in which the operations happen, and give EVERY step its own video_start_s and video_end_s, even when it lasts a second or two.
- Still leave out: intros, outros, recaps, talk with nothing to do, and view movement (orbit, pan, zoom) that does not change the result. Identical repetitions may be ONE step only when each
  repetition is exactly the same; say how many times.
- Keep how_to to one or two short lines per step (the menu path, the value, the name): atomic steps are small, so a long tutorial can have many dozens of them.
"""


# v9 = v8 plus a coverage rule. The first live v8 run (docs/evaluation_report_2026-11-09.md) split the tutorial into small steps but left long stretches with none (for example 65 s
# of a 190 s video), so one-to-one recall rose while the share of the video covered fell.
_COVERAGE_RULES = """
COVERAGE. Work through the video from the first operation to the last, in time order, without stopping early. Do not leave a stretch of more than about 15 seconds without a step
if anything is performed in it: when you reach a gap, look at that stretch again. The steps must reach the last operation of the tutorial; the final step's video_end_s should be close to
the end of the video unless the video ends with talk only.
"""


# v10 = v9 plus a rule against padding. In the first windowed v9 run about a quarter of the steps matched nothing the human labeller listed, and many were not operations at all
# ("Inspect ...", "Explain ...", "Prepare to ...", "Select the node" repeated). Only operations that choose or change something are steps.
_NO_PADDING_RULES = """
ONLY OPERATIONS. A step is something the learner does that chooses or changes something in the application. Never write a step for looking at, inspecting, checking, explaining,
discussing, preparing for, planning or "being ready to" do something; put what to look for in the preceding step's check line instead. Never repeat an operation already written for the
same moment. If nothing is performed in a stretch (only talk, or only the cursor moving), write no step for it.
"""


# v10-preds = v10 plus the three newer kinds of expected state. In the v10 runs on gemini-3.6-flash only about half of the mechanics steps had an end state (Blender 66 %, Houdini 46 %,
# Maya 43 %), and the missing ones were renames, option toggles, parameter edits and connections: nothing the seven older kinds could say.
_PREDICATE_RULES = """
EXPECTED STATE FOR MORE STEPS. Besides the kinds listed above you may use three more in expected_state (and only when the video makes the result visible):
  name_exists: name = the exact name the learner types for a node, object, bone or joint, e.g. "leftToe" or "jnt_L_hip". Use it for every rename step.
  attribute_exists: name = "object.attribute" as shown in the Channel Box, Attribute Editor, Properties editor or parameter pane, e.g. "l_switch_GEO.FK_IK_Switch". Use it when a step adds an attribute or a parameter.
  node_count: name = the node or object type, expected_value = a whole number: at least that many exist, e.g. {"kind": "node_count", "name": "joint", "expected_value": 9} after the learner has made nine joints.
A setting or toggle that is switched on or off or given a value is property_equals with the property path and the value. A step that only moves, rotates or scales has no expected state. Give every mechanics
step an expected_state when one of these kinds fits; leave it empty only when none fits. Never invent a name, count or attribute the video does not show.
"""


# v10-hou = v10 plus, for HOUDINI ONLY, a rule that spells out what counts as one step in a node network (for the other applications it is the same text as v10). In the labelled Houdini runs the
# misses were parameter edits (promotion groups set to "*", naming the skeleton, applying a configuration), viewport state keys (F for Modify mode, Enter or Esc to start and stop a Skeleton
# tool) and node connections ("connect Scene Add Character after Configure Controls"); words found was 29 to 59 % (docs/evaluation_report_2026-11-09.md, sections 1.5 and 4).
_HOUDINI_RULES = """
HOUDINI NODE NETWORK. This tutorial builds a network of nodes, so these are all separate steps, each with its own times:
  - a node created (normally with the Tab menu in the network editor): the node's label as the network editor shows it, and what it is placed after or connected to;
  - each connection between two nodes: "Connect <node A> to <node B>", naming both nodes;
  - each parameter changed in the parameter pane: one step per parameter, naming the node, the parameter and the exact value, expression or option typed or chosen ("set Component Source to FK Transform", "type jnt_* in Target Pattern");
  - each flag switched on a node (display, bypass, template);
  - each viewport state change: a key that starts, finishes or changes a tool or state (Enter or Esc for the Skeleton tool, F for Modify mode), and each switch of the pane that is shown (scene view, network editor, geometry spreadsheet);
  - selecting a node, when later steps act on that selection.
Use the node label as the video shows it, without internal prefixes. When the tutorial types a value, name or expression, copy it exactly into the step. Do not fold several parameters, or a node and its parameters, into one step.
"""


PROMPT_NAMES_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "prompt_names.json"


def menu_lines(app: str, entries) -> list[str]:
    """The menu-location lines the knowledge base gives for one application, as the prompt prints them (an entry's menu path and its official option names)."""
    lines = []
    for e in entries:
        if app not in e.apps:
            continue
        for u in e.ui:
            opts = u.get("options") if u.get("options_tier") == "official" else None
            lines.append(f"  - {u['path']}" + (f"  [options: {', '.join(opts)}]" if opts else ""))
    return lines


def frozen_menu_lines(app: str) -> list[str]:
    """The lines the prompt uses. They come from the FROZEN snapshot `knowledge/prompt_names.json`, not from the live knowledge base: the knowledge base grows (every new entry adds paths), and a
    prompt that changes with it would silently invalidate cached runs and make earlier measurements describe a different prompt. Refresh deliberately with `python scripts/freeze_prompt_names.py`,
    and say so in the report, because that changes the prompt text. Without the snapshot file the live knowledge base is used (so a fresh checkout still works)."""
    import json
    try:
        return list(json.loads(PROMPT_NAMES_PATH.read_text(encoding="utf-8"))["apps"].get(app, []))
    except (OSError, ValueError, KeyError):
        from .rigging_knowledge import load as knowledge
        return menu_lines(app, knowledge().entries)


def _knowledge_notes(profile: AppProfile) -> str:
    """v6: the menu paths and option names the researched documentation gives for this application (knowledge/rigging_knowledge.json). They help the model spell what it
    sees the way the application does, and make clear that anything neither seen nor listed must not be written. Official names only; community advice is not put in a prompt."""
    lines = frozen_menu_lines(profile.name)
    if not lines:
        return ""
    return (f"""
Menu locations and option names reported for {profile.name} (from its documentation and from tutorials; they differ between versions, so write what the video SHOWS and use these spellings only when the video shows the same thing):
""" + "\n".join(lines) + """
If the video shows a different menu or label from the one above, write the video's. Never write a name that the video does not show and this list does not give.
""")


def _knowledge_outlines(profile: AppProfile) -> str:
    """v10-outline (experiment): the typical order of operations the researched knowledge base gives for each topic of this application, one line per topic. The aim is to remind the
    model of small operations that usually occur (a state key, an options box, a rename) so it LOOKS for them; the rule below says it must write only what the video shows, because
    a model given an outline can copy it instead of watching. Only official and tutorial statements are used."""
    from .rigging_knowledge import load as knowledge
    lines = []
    for e in knowledge().entries:
        if profile.name not in e.apps:
            continue
        steps = [x.text.rstrip(".") for x in e.outline if x.tier in ("official", "tutorial")][:6]
        if len(steps) >= 2:
            lines.append(f"  - {e.id.split('.', 1)[-1].replace('_', ' ')}: " + " -> ".join(steps))
    if not lines:
        return ""
    return ("\nTypical order of operations for common topics in " + profile.name + " (from its documentation and tutorials). Use them ONLY to remember small operations that usually happen "
            "(a key that starts a tool, an options box, a rename) and to look for them in the video. A tutorial may skip, reorder or do things differently: write ONLY what the video shows "
            "or says, never a step because it is on this list.\n" + "\n".join(lines) + "\n")


NODE_EXAMPLES = {            # v7: what a node_exists name looks like in each application (checked against the real installs by tests/test_app_vocab.py)
    "maya": "for example joint, ikHandle, skinCluster: Maya's node type names",
    "houdini": "for example Skeleton, Rig Doctor, Joint Deform: the label the node type has in the network editor, without any internal prefix",
    "blender": "for example ARMATURE or BONE (objects and bones), CONSTRAINT_IK or CONSTRAINT_COPY_ROTATION (a constraint on a bone or object), MODIFIER_ARMATURE (a modifier): Blender's upper-case type names, with CONSTRAINT_ or MODIFIER_ in front",
}
RIGGING_APPS = ("maya", "houdini")


# The prompt to use when extracting steps from a VIDEO, chosen by measurement (docs/evaluation_report_2026-11-09.md, section 1.13; Gemini 3.6 Flash, three complete repeats per setting):
#   houdini: v10-hou    recall 26 % to 33 % and words found 76 % to 84 % against v10 on the two Houdini videos (the state kinds added nothing on Houdini);
#   maya and blender: v10-preds    steps that can be pointed at AND auto-checked 54 % to 61 % against v10 on the six videos, higher in all three repeats.
# Measured on rigging videos only, so Blender gets it only for rigging; a Blender video that is not about rigging keeps the modelling baseline. Written text is NOT video: it keeps `default_prompt_version`.
# Replaced on 2026-11-22 by v11 for every application (docs/extraction_v11_report_2026-11-22.md; the same six labelled videos, gemini-3.6-flash, three repeats): steps 17 -> 7, steps that only switch a
# mode or select something 15 % -> 0 %, example names copied from the prompt 4 to 5.5 per Houdini video -> 0, steps matching something the instructor did 89 % -> 98 %, labelled core actions found
# in a step 73 % -> 84 %. v11 is not about rigging alone, so a Blender video that is not about rigging gets it too.
# Then v12 the same day: v11's steps were too big for the learner ("each step is so many mini steps"). v12 = v11 with one visible result per step (same videos, three repeats): 12.5 steps,
# 98 % matching something the instructor did, no copied names, every step with its reason; Blender 18 steps, close to the earlier division.
# Houdini then v13 (v12 with Houdini steps as small as the other applications'), with the gap pass in the app: docs/extraction_v11_report_2026-11-22.md, Houdini section.
RECOMMENDED_VIDEO_PROMPT = {"houdini": "v15", "maya": "v15", "blender": "v14"}      # 2026-11-25, three runs on each of the six labelled videos: Blender v14 (words found 94.2% against v12 90.9% and v15 91.2%); Maya and Houdini v15 (87.7% and 72.2% against v14 81.7% and 67.3%; v12/v13 78.6% and 64.4%). See docs/guidance_fixes_2026-11-24.md
GAP_PASS_APPS = frozenset({"houdini"})        # the applications whose video extraction gets the gap pass (fill_gaps) in the app


def recommended_video_prompt_version(app: str, rigging: bool = False) -> str:
    return RECOMMENDED_VIDEO_PROMPT.get(app, DEFAULT_PROMPT_VERSION)


def default_prompt_version(app: str, rigging: bool = False) -> str:
    """Rigging and animation is the main use for Maya and Houdini, so they get the newest prompt; Blender keeps the modelling baseline (v2) unless the caller says the video is about rigging."""
    return "v7" if rigging or app in RIGGING_APPS else DEFAULT_PROMPT_VERSION


def _rigging_rules(profile: AppProfile, version: str = "v6") -> str:
    """v4 addition for character rigging and animation tutorials: the feature list the model may tag steps with."""
    from .features import CRAFT_FEATURES, load_catalog
    cat = load_catalog()
    feats = "\n".join(f"  {f.id}: {f.name}" for f in cat.supported(profile.name, ("N", "P", "C")))
    # v6 and earlier gave Maya examples to every application (a Houdini or Blender prompt told the model "joint, ikHandle, skinCluster"); v7 gives each its own.
    node_example = NODE_EXAMPLES[profile.name] if version in ("v7", "v8", "v9", "v10") else "for example joint, ikHandle, skinCluster"
    return f"""
This is a character rigging and animation tutorial for {profile.name}.
- feature_id: when a step teaches one of the features below, set feature_id to its id exactly; otherwise null. Never invent an id.
{feats}
- video_start_s and video_end_s: give them for EVERY step ("MM:SS" or "H:MM:SS"), because the learner is taken to that moment in the video; use null only when you truly cannot locate it.
- expected_state: when a step creates a node or object of one of the node types listed in the node_exists line above ({node_example}), add
  {{"kind": "node_exists", "name": "<that type exactly>"}}. Leave it empty for steps whose result cannot be read from the application.
- kind: "craft" when the result is judged by eye (timing, arcs, weight, feel; for example {", ".join(sorted(CRAFT_FEATURES))}); otherwise "mechanics".
  A craft step has no expected_state.
- Name the rig's parts as the tutorial does ("bone" in Blender, "joint" in Maya and Houdini). Do not translate between applications.
"""


# The first live v5 run (2026-10-16) showed that a model filling a JSON schema SKIPS optional fields however firmly the prompt asks for them: it returned no
# how_to, check, result, times or expected_state at all. These are therefore REQUIRED in the schema the model sees (empty list / null are still allowed answers).
# Parsing stays lenient, so older recorded outputs and fakes that omit them still load.
MODEL_REQUIRED = ("actions", "expected_state", "video_start_s", "video_end_s", "result", "how_to", "check")


def _schema(prompt_version: str | None = None) -> dict:
    model = _draft_model(prompt_version) if prompt_version else DraftStepList
    sch = model.model_json_schema()
    step_def = {DraftStepListV11: "DraftStepV11", DraftStepListExt: "DraftStepExt"}.get(model, "DraftStep")
    req = sch["$defs"][step_def]["required"]
    req += [f for f in MODEL_REQUIRED if f not in req]
    if model is DraftStepListV11 and "why" not in req:
        req.append("why")                                   # an optional field is skipped by the model (see MODEL_REQUIRED); null stays an allowed answer
    return sch


def _to_steplist(
    draft: DraftStepList, *, source_type: Literal["youtube", "written"], app: str,
    video_id: str | None, model_id: str, prompt_version: str,
) -> StepList:
    steps = []
    for i, d in enumerate(draft.steps, start=1):
        steps.append(
            Step(
                id=f"s{i:02d}",
                order=i,
                review_status="drafted_automatically",
                model_confidence=d.confidence,
                **{
                    **d.model_dump(exclude={"start_state", "expected_state"}),
                    "start_state": [p.to_state() for p in d.start_state],
                    "expected_state": [p.to_state() for p in d.expected_state],
                },
            )
        )
    return StepList(
        source_type=source_type, app=app, app_version_tutorial=draft.app_version_tutorial,
        video_id=video_id, title=draft.title, steps=steps, model_id=model_id,
        prompt_version=prompt_version,
    )


def sort_by_time(sl: StepList) -> bool:
    """Put the steps in the order of their start times when every step has one and the model listed them out of order (a stable sort; ids and order renumbered; the steps that
    moved are flagged). Times are what the video shows, so they decide; a list with a missing time is left alone. Returns True when anything moved."""
    steps = sl.steps
    if len(steps) < 2 or any(st.video_start_s is None for st in steps):
        return False
    ordered = sorted(steps, key=lambda st: st.video_start_s)
    if [id(x) for x in ordered] == [id(x) for x in steps]:
        return False
    moved = [x for x, y in zip(ordered, steps) if x is not y]
    for st in moved:
        st.flags.append("the model listed this step out of time order; steps were sorted by their start times")
    for i, st in enumerate(ordered, start=1):
        st.id, st.order = f"s{i:02d}", i
    sl.steps = ordered
    return True


def _retry_note(err: str, issues: list[Issue]) -> str:
    if issues:
        listing = "\n".join(f"- {i}" for i in issues[:20])
        return f"Your previous answer was rejected. Violations:\n{listing}\n"
    return f"Your previous answer was rejected: {err[:800]}\n"


def _run(
    provider: LLMProvider, *, prompt: str, video_url: str | None,
    source_type: Literal["youtube", "written"], app: str, video_id: str | None,
    video_duration_s: float | None, prompt_version: str, max_attempts: int = 2,
    on_attempt: Callable[[dict[str, Any]], None] | None = None, allow_empty: bool = False,
) -> StepList:
    """`allow_empty`: an answer with no steps is accepted as "nothing to extract here" (the gap pass asks about a clip that may hold only talk) instead of being re-asked as an error."""
    profile = get_profile(app)
    system = build_system_prompt(profile, prompt_version)
    schema = _schema(prompt_version)
    prompt_hash = hashlib.sha256((system + "\n--\n" + prompt).encode("utf-8")).hexdigest()[:16]
    current_prompt = prompt
    last_err, last_issues, last_partial = "", [], None
    for attempt in range(1, max_attempts + 1):
        rec: dict[str, Any] = {"attempt": attempt, "prompt_version": prompt_version,
                               "model_id": provider.model_id, "video_id": video_id, "prompt_hash": prompt_hash}
        n_usage = len(getattr(provider, "usage", []))
        try:
            raw = provider.generate_json(
                system=system, prompt=current_prompt, schema=schema, video_url=video_url
            )
            rec["raw"] = raw
            usage = getattr(provider, "usage", [])
            if len(usage) > n_usage:
                rec["usage"] = usage[-1]
            draft = _draft_model(prompt_version).model_validate(raw)
            sl = _to_steplist(
                draft, source_type=source_type, app=app, video_id=video_id,
                model_id=provider.model_id, prompt_version=prompt_version,
            )
            if prompt_version in ("v14", "v15"):
                windows_keys(sl)                           # a Mac tutorial's Command and Option are Ctrl and Alt for the learner
            compose_instructions(sl)                       # before validation, so unknown menu names get the usual "please check" flag
            derive_state(sl)
            sl = sanitize_and_annotate(sl, profile, video_duration_s)
            if prompt_version in ("v14", "v15"):
                resolve_repeats(sl)                        # "do the same thing with this bone": the other bone of the same kind, not an invented name
            last_partial = sl
            if allow_empty and not sl.steps:
                rec["accepted"] = True
                if on_attempt:
                    on_attempt(rec)
                return sl
            check_structure(sl, video_duration_s)
            flag_order_errors(sl)
            rec["accepted"] = True
            rec["events"] = list(getattr(provider, "events", []))[-3:]               # HTTP attempts and their latency: cost AND time are now recorded
            if on_attempt:
                on_attempt(rec)
            return sl
        except (ValidationError, ValidationFailure, ValueError) as e:
            last_err = str(e)
            last_issues = list(e.issues) if isinstance(e, ValidationFailure) else []
            rec.update(accepted=False, error=last_err[:1500], issues=[str(i) for i in last_issues])
            if "raw" not in rec and getattr(provider, "last_raw_text", None):
                rec["raw_text"] = provider.last_raw_text[:30000]  # e.g. truncated/invalid JSON
            if on_attempt:
                on_attempt(rec)
            log.warning("extraction attempt %d/%d invalid: %s", attempt, max_attempts, last_err[:300])
            current_prompt = (
                f"{prompt}\n\n{_retry_note(last_err, last_issues)}"
                "Return corrected JSON that follows the schema and rules. Do not change steps that were not "
                "listed as violations, and do not invent content only to satisfy a rule: use null instead."
            )
        except QuotaError as e:  # quota/rate limit: surfaces unwrapped so callers can stop everything
            rec.update(accepted=False, error=f"provider: {e}"[:1500], provider_error="QuotaError")
            if on_attempt:
                on_attempt(rec)
            raise
        except ProviderError as e:
            rec["events"] = list(getattr(provider, "events", []))[-3:]
            rec.update(accepted=False, error=f"provider: {e}"[:1500], provider_error=type(e).__name__)
            if on_attempt:
                on_attempt(rec)
            raise ExtractionError(f"provider failure: {e}") from e
    # Last resort, only when the ONLY problem is steps listed out of time order: the times are what the video shows, so sort by them (flagged on the steps that moved) and check again.
    # Any other violation, or a second kind next to this one, is still reported and nothing is repaired.
    if last_partial is not None and last_issues and all(i.code == "TS_NOT_MONOTONIC" for i in last_issues) and sort_by_time(last_partial):
        try:
            check_structure(last_partial, video_duration_s)
            flag_order_errors(last_partial)
            return last_partial
        except ValidationFailure as e:
            last_issues = list(e.issues)
    raise ExtractionError(
        f"model output still invalid after {max_attempts} attempts: {last_err[:600]}",
        partial=last_partial, issues=last_issues,
    )


def written_prompt(text: str) -> str:
    """The per-request prompt for written instructions (exposed so the dry run and the cache key use exactly what is sent)."""
    return (
        "Convert these written instructions into step records. "
        "Do not add steps that the text does not imply. "
        "video_start_s/video_end_s must be null.\n\n--- INSTRUCTIONS ---\n" + text.strip()
    )


def extract_from_text(
    provider: LLMProvider, text: str, *, app: str = "blender",
    prompt_version: str = DEFAULT_PROMPT_VERSION, on_attempt=None,
) -> StepList:
    if not text or not text.strip():
        raise ExtractionError("empty instruction text")
    prompt = written_prompt(text)
    sl = _run(
        provider, prompt=prompt, video_url=None, source_type="written", app=app, video_id=None,
        video_duration_s=None, prompt_version=prompt_version, on_attempt=on_attempt,
    )
    for s in sl.steps:  # written input has no video times
        s.video_start_s = s.video_end_s = None
    return sl


def extract_from_video(
    provider: LLMProvider, video_id: str, *, app: str = "blender",
    duration_s: float | None = None, title_hint: str | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION, on_attempt=None, transcript_cues=None,
) -> StepList:
    """transcript_cues: optional user-supplied subtitle cues (ingestion.transcript.parse_cues). They are shown
    to the model as a hint and used to check its evidence quotes. They are never fetched by this code."""
    from .transcript import check_evidence
    from .youtube.metadata import canonical_url

    prompt = video_prompt(prompt_version, duration_s, title_hint, transcript_cues)
    sl = _run(
        provider, prompt=prompt, video_url=canonical_url(video_id), source_type="youtube",
        app=app, video_id=video_id, video_duration_s=duration_s, prompt_version=prompt_version,
        on_attempt=on_attempt,
    )
    return check_evidence(sl, transcript_cues) if transcript_cues else sl


def extract_from_video_part(
    provider: LLMProvider, video_id: str, start_s: float, end_s: float, *, app: str = "blender", duration_s: float | None = None, title_hint: str | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION, on_attempt=None,
) -> StepList:
    """Steps for one part of a long video, in a single call that shows the model only seconds start_s to end_s (`...#t=start,end`). The model counts times from the start of the clip;
    they are shifted back onto the whole video's timeline here, so the steps still line up with the video."""
    from .youtube.metadata import canonical_url

    a, b = int(start_s), int(end_s)
    prompt = video_prompt(prompt_version, float(b - a), title_hint) + (
        f"\nThis video is a clip, seconds {a} to {b} of a longer tutorial. Give every timestamp as MM:SS counted from the START OF THIS CLIP. "
        "Steps before or after the clip are not your concern; do not repeat an operation only because it is half visible at the very start or end of the clip.")
    sl = _run(provider, prompt=prompt, video_url=f"{canonical_url(video_id)}#t={a},{b}", source_type="youtube", app=app, video_id=video_id,
              video_duration_s=duration_s, prompt_version=prompt_version, on_attempt=on_attempt)
    for st in sl.steps:
        for attr in ("video_start_s", "video_end_s"):
            v = getattr(st, attr)
            if v is not None:
                setattr(st, attr, min(float(duration_s or v + a), v + a))
    sl.warnings = [f"only seconds {a} to {b} of the video were read"] + sl.warnings
    return sl


def video_windows(duration_s: float, window_s: float = 60.0, overlap_s: float = 8.0) -> list[tuple[int, int]]:
    """Overlapping (start, end) seconds that together cover the whole video. The last window is never shorter than 15 s (it is folded into the one before)."""
    if duration_s <= window_s:
        return [(0, int(duration_s))]
    step = max(1.0, window_s - overlap_s)
    out, start = [], 0.0
    while start < duration_s:
        end = min(duration_s, start + window_s)
        out.append((int(start), int(end)))
        if end >= duration_s:
            break
        start += step
    if len(out) > 1 and out[-1][1] - out[-1][0] < 15:
        out[-2] = (out[-2][0], out[-1][1])
        out.pop()
    return out


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2}


def merge_window_steps(parts: list[list[Step]], duration_s: float) -> list[Step]:
    """Join the steps of consecutive windows in time order. A step from a later window that repeats one already kept (it starts inside the kept step's span plus 3 s and
    shares at least 60 % of the shorter goal's words) is the same action seen twice in an overlap and is dropped. Ids and order are renumbered."""
    kept: list[Step] = []
    for steps in parts:
        for st in sorted(steps, key=lambda s: (s.video_start_s if s.video_start_s is not None else 1e9)):
            dup = False
            for k in kept[-6:]:
                if st.video_start_s is None or k.video_start_s is None:
                    continue
                if k.video_start_s - 3 <= st.video_start_s <= (k.video_end_s if k.video_end_s is not None else k.video_start_s) + 3:
                    a, b = _words(st.goal), _words(k.goal)
                    if a and b and len(a & b) / min(len(a), len(b)) >= 0.6:
                        dup = True
                        break
            if not dup:
                kept.append(st)
    kept.sort(key=lambda s: (s.video_start_s if s.video_start_s is not None else 1e9))
    for i, st in enumerate(kept, start=1):
        st.id, st.order = f"s{i:02d}", i
        st.depends_on = []
    return kept


def extract_from_video_windows(
    provider: LLMProvider, video_id: str, *, app: str = "blender", duration_s: float, window_s: float = 60.0, overlap_s: float = 8.0,
    title_hint: str | None = None, prompt_version: str = DEFAULT_PROMPT_VERSION, on_attempt=None,
) -> StepList:
    """Extract a long video in short overlapping windows and join the results. Each call shows the model only that clip (`...#t=start,end`), so it cannot summarise or skip a long
    stretch; the model gives times from the start of its clip and they are shifted back to the video's timeline here. A window the model could not answer validly is reported in
    `warnings` and left empty rather than failing the whole video (a provider outage or quota error still raises)."""
    from .youtube.metadata import canonical_url

    wins = video_windows(duration_s, window_s, overlap_s)
    parts: list[list[Step]] = []
    warns: list[str] = []
    first: StepList | None = None
    for a, b in wins:
        if hasattr(provider, "video_seconds"):
            provider.video_seconds = b - a
        prompt = video_prompt(prompt_version, float(b - a), title_hint) + (
            f"\nThis video is a clip, seconds {a} to {b} of a longer tutorial. Give every timestamp as MM:SS counted from the START OF THIS CLIP. "
            "Steps of earlier or later parts are not your concern; do not repeat an operation only because it is half visible at the very start or end of the clip.")
        try:
            sl = _run(provider, prompt=prompt, video_url=f"{canonical_url(video_id)}#t={a},{b}", source_type="youtube", app=app, video_id=video_id,
                      video_duration_s=float(b - a), prompt_version=prompt_version, on_attempt=on_attempt)
        except ExtractionError as e:
            if isinstance(e.__cause__, ProviderError):
                raise
            if e.partial is None:
                warns.append(f"window {a}s to {b}s: no valid answer from the model ({str(e)[:120]})")
                parts.append([])
                continue
            sl = e.partial
            warns.append(f"window {a}s to {b}s: the model's answer had problems and was kept as drafted")
        first = first or sl
        for st in sl.steps:
            for attr in ("video_start_s", "video_end_s"):
                v = getattr(st, attr)
                if v is not None:
                    setattr(st, attr, min(float(duration_s), v + a))
        parts.append(sl.steps)
    merged = merge_window_steps(parts, duration_s)
    out = StepList(source_type="youtube", app=app, app_version_tutorial=first.app_version_tutorial if first else None, video_id=video_id, title=first.title if first else None,
                   steps=merged, model_id=provider.model_id, prompt_version=prompt_version, video_duration_s=duration_s)
    flag_order_errors(out)
    refresh_coverage_warnings(out)
    out.warnings = [f"extracted in {len(wins)} windows of about {window_s:g} s with {overlap_s:g} s overlap"] + warns + out.warnings
    return out


# ---- the gap pass (2026-11-22): a second look at stretches the first pass left without steps
GAP_MIN_S = 25.0          # a stretch inside the tutorial at least this long with no step gets a second look
GAP_PAD_S = 3.0           # seconds of context on each side of the stretch


def find_gaps(sl: StepList, min_gap_s: float = GAP_MIN_S) -> list[tuple[float, float]]:
    """Stretches between steps (never before the first or after the last: intros and outros are talk) of at least `min_gap_s` seconds that no step's time span covers."""
    timed = sorted((s for s in sl.steps if s.video_start_s is not None and s.video_end_s is not None), key=lambda s: s.video_start_s or 0.0)
    out: list[tuple[float, float]] = []
    reach: float | None = None
    for s in timed:
        start, end = float(s.video_start_s or 0.0), float(s.video_end_s or 0.0)
        if reach is not None and start - reach >= min_gap_s:
            out.append((reach, start))
        reach = end if reach is None else max(reach, end)
    return out


def _repeats(st: Step, kept: list[Step]) -> bool:
    """The same operation as a step already there: it starts inside that step's span (3 s either side) and shares at least 60 % of the shorter goal's words."""
    for k in kept:
        if st.video_start_s is None or k.video_start_s is None:
            continue
        if k.video_start_s - 3 <= st.video_start_s <= (k.video_end_s if k.video_end_s is not None else k.video_start_s) + 3:
            a, b = _words(st.goal), _words(k.goal)
            if a and b and len(a & b) / min(len(a), len(b)) >= 0.6:
                return True
    return False


def fill_gaps(provider: LLMProvider, sl: StepList, video_id: str, *, app: str, prompt_version: str, duration_s: float | None = None, title_hint: str | None = None,
              min_gap_s: float = GAP_MIN_S, on_attempt=None) -> StepList:
    """A second look at every stretch inside the tutorial that the steps leave uncovered for `min_gap_s` seconds or more. The video model sees only that clip (`...#t=start,end`), is told which steps
    come just before and after, and may answer with NO steps ("only talk here"), which is accepted, not re-asked: the coverage rule of v9 pushed the model to fill gaps with invented steps, this pass
    lets it say there is nothing. Steps it finds are put in time order, flagged as found by the second look, and dropped when they repeat a step already there. One paid call per stretch.
    A stretch whose call fails is reported in `warnings` and left as it was: the first pass is never lost."""
    from .youtube.metadata import canonical_url
    gaps = find_gaps(sl, min_gap_s)
    if not gaps:
        return sl
    added: list[Step] = []
    notes: list[str] = []
    ordered = sorted((s for s in sl.steps if s.video_start_s is not None), key=lambda s: s.video_start_s or 0.0)
    for a, b in gaps:
        a0 = max(0.0, a - GAP_PAD_S)
        b0 = b + GAP_PAD_S if duration_s is None else min(float(duration_s), b + GAP_PAD_S)
        before = next((s for s in reversed(ordered) if (s.video_end_s or 0.0) <= a + 0.01), None)
        after = next((s for s in ordered if (s.video_start_s or 0.0) >= b - 0.01), None)
        if hasattr(provider, "video_seconds"):
            provider.video_seconds = b0 - a0
        prompt = video_prompt(prompt_version, b0 - a0, title_hint) + (
            f"\nThis video is a clip, seconds {int(a0)} to {int(b0)} of a longer tutorial. Give every timestamp as MM:SS counted from the START OF THIS CLIP. The steps before and after this clip are "
            f"already written: the one just before is \"{before.goal if before else 'the start of the tutorial'}\", the one just after is \"{after.goal if after else 'the end of the tutorial'}\". "
            "Write steps ONLY for operations performed inside this clip that are not those two. If nothing is performed in it (only talk, or only the cursor moving), return an empty list of steps: "
            "that is a correct answer.")
        try:
            part = _run(provider, prompt=prompt, video_url=f"{canonical_url(video_id)}#t={int(a0)},{int(b0)}", source_type="youtube", app=app, video_id=video_id,
                        video_duration_s=b0 - a0, prompt_version=prompt_version, on_attempt=on_attempt, allow_empty=True)
        except Exception as e:                                       # quota, provider, or an answer that stayed invalid: keep the first pass as it is
            notes.append(f"a second look at {_mmss(a0)} to {_mmss(b0)} could not be made ({type(e).__name__}); that stretch is as first extracted")
            continue
        found = 0
        for st in part.steps:
            for attr in ("video_start_s", "video_end_s"):
                v = getattr(st, attr)
                if v is not None:
                    setattr(st, attr, v + a0 if duration_s is None else min(float(duration_s), v + a0))
            if _repeats(st, [*sl.steps, *added]):
                continue
            st.flags.append(f"found by a second look at {_mmss(a0)} to {_mmss(b0)}, a stretch the first pass left without steps: check it against the video")
            st.depends_on = []
            added.append(st)
            found += 1
        notes.append(f"second look at {_mmss(a0)} to {_mmss(b0)}: {found} step(s) added" if found else f"second look at {_mmss(a0)} to {_mmss(b0)}: nothing performed there")
    if added:
        merged = sorted([*sl.steps, *added], key=lambda s: (s.video_start_s if s.video_start_s is not None else 1e9))
        originals = {id(st) for st in sl.steps}                       # the clip's own ids (s01, s02 ...) collide with the first pass's, so only the first pass's ids are remapped
        new_id = {st.id: f"s{i:02d}" for i, st in enumerate(merged, start=1) if id(st) in originals}
        for st in merged:
            if id(st) in originals:
                st.depends_on = [new_id[d] for d in st.depends_on if d in new_id]
        for i, st in enumerate(merged, start=1):
            st.id, st.order = f"s{i:02d}", i
        sl.steps = merged
        flag_order_errors(sl)
    refresh_coverage_warnings(sl)
    sl.warnings = [*notes, *sl.warnings]
    return sl


def video_prompt(prompt_version: str, duration_s: float | None, title_hint: str | None = None,
                 transcript_cues=None) -> str:
    """The per-request (user) prompt for a video. Exposed so experiments can hash it for cache keys."""
    from .transcript import transcript_for_prompt
    prompt_version = prompt_version.partition("-")[0]                  # "v10-nokb" and "v10-outline" differ only in the system prompt

    if prompt_version in ("v12", "v13", "v14", "v15"):
        dur_txt = f"\nThe video is exactly {_mmss(duration_s)} long; every timestamp must be within 00:00 to {_mmss(duration_s)}." if duration_s else ""
        return (
            "Watch the whole tutorial, listening to the narration and reading the screen together, and write the steps a learner needs to reproduce it: one step per operation with a "
            "result they can see, each with 1 to 3 short how_to lines (the keys, menu path, values and names) and the instructor's reason in why. Positions are MM:SS (or H:MM:SS) from the "
            "start of the video. Skip intro, outro and sponsor segments."
            + (f"\nVideo title: {title_hint}" if title_hint else "")
            + dur_txt
            + (
                "\n\nA reference transcript supplied by the user follows (times in seconds). Treat it as a hint about what is said; the video is the source of truth for what is shown.\n"
                + transcript_for_prompt(transcript_cues)
                if transcript_cues else ""
            )
        )
    if prompt_version == "v11":
        dur_txt = f"\nThe video is exactly {_mmss(duration_s)} long; every timestamp must be within 00:00 to {_mmss(duration_s)}." if duration_s else ""
        return (
            "Watch the whole tutorial, listening to the narration and reading the screen together, and write the steps a learner needs to reproduce it. "
            "Before writing, work out the tutorial's stages from start to finish, then write the meaningful steps of each stage in order, each with every click, value and name it "
            "needs in how_to and the instructor's reason in why. Positions are MM:SS (or H:MM:SS) from the start of the video. Skip intro, outro and sponsor segments."
            + (f"\nVideo title: {title_hint}" if title_hint else "")
            + dur_txt
            + (
                "\n\nA reference transcript supplied by the user follows (times in seconds). Treat it as a hint about what is said; the video is the source of truth for what is shown.\n"
                + transcript_for_prompt(transcript_cues)
                if transcript_cues else ""
            )
        )
    if prompt_version in ("v3", "v4", "v5", "v6", "v7", "v8", "v9", "v10"):
        time_fmt = "as MM:SS (or H:MM:SS)"
        dur_txt = (f"\nThe video is exactly {_mmss(duration_s)} long; every timestamp must be within 00:00 to "
                   f"{_mmss(duration_s)}." if duration_s else "")
        scan = (" Scan the whole video in order, and at every point ask: did the instructor perform an operation "
                "here (a key, a click, a menu, a mode or tool change, a selection, an object added, moved, rotated or "
                "duplicated)? If yes it needs a step, even when the narration is about something else.")
    else:
        time_fmt = "in seconds"
        dur_txt = (f"\nThe video is exactly {duration_s:.0f} seconds long; every timestamp must be <= {duration_s:.0f}."
                   if duration_s else "")
        scan = ""
    return (
        f"Watch this tutorial and extract step records. video_start_s/video_end_s are positions {time_fmt} "
        "from the start of the video when the step is shown/performed. If a spoken instruction "
        "is vague ('click this') use what is visible on screen at that moment; if you cannot tell, "
        "lower confidence and say so in evidence. Skip intro/outro/sponsor segments." + scan
        + (f"\nVideo title: {title_hint}" if title_hint else "")
        + dur_txt
        + (
            "\n\nA reference transcript supplied by the user follows (times in seconds). Treat it as a hint about "
            "what is said; the video is the source of truth for what is shown.\n"
            + transcript_for_prompt(transcript_cues)
            if transcript_cues else ""
        )
    )


def _mmss(s: float) -> str:
    s = int(round(s))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"
