# Houdini highlights: plan (revised 3 Dec 2026)

Goal: while a learner follows a Houdini tutorial in GuideWire, the overlay boxes the **one** control the step means (a node, a parameter row, a shelf button, a menu entry) and says in words what to do. When the target cannot be found with evidence, it draws nothing and says what is blocking. Accuracy before coverage: a correct parameter row is worth more than a panel outline.

Starting point (`docs/houdini_grounding.md`, Houdini 22.0.466 Apprentice, checked live 23 Nov): the probe reports exact rectangles for nodes and panes; parameters are found by OCR inside the parameter pane and matched against the node's own label list; the resolver turns 552 of 672 recorded Houdini actions into targets. That was done by a script, **not through the session screen**, and the Houdini profile in `vision/apps.py` is still `validated=False`.

---

## 1. What the learner gets (in user terms)

| Moment | Today | After this plan |
|---|---|---|
| Starting | Learner must open Houdini's Python Shell and type two lines | Press **Connect Houdini** once (with a consent line saying what it adds and how to remove it). From then on every Houdini start connects by itself |
| Session starts, Houdini closed or not connected | Generic "Open Houdini in front" | Says which of three things it is: Houdini not running / running but GuideWire not connected (shows the Connect button) / connected |
| "Select the Pack Folder node" | Box on the node tile (script only) | Same, from the real session screen; follows the node when the network is panned or the window moves; clears when it scrolls out of view and says where to look |
| "Set Replace Method to ..." | Box on that parameter row (script only) | Same, from the session screen. Wrong node showing: "Select Pack Folder first", box on that node |
| "Press Tab, type Skeleton" | Outline of the network editor | Outline of the editor; after Tab opens the menu, a box on the **Skeleton entry** |
| "Click the Rigging shelf, then APEX Auto Rig" | Words only | Box on the shelf tab, then on the tool button, found by words in the shelf bar and matched to a closed list |
| "File > Save", other menus | Words only | Box on each menu item as it opens (existing menu grounder, Houdini's menu bar) |
| "Start Here" window covers the centre | A box under it points at nothing | The guide says "Close the Start Here window"; no box |
| Display at 125%/150%, second monitor, resized window | Never tried | Measured with the probe's rectangles as ground truth; fixed or declared unsupported |
| Pan or zoom the network so the node is off screen | Not handled | No box, words name the network and the node |
| Anything not confidently found | Guess risk | Never a guess: words only, with the reason |

Not promised: viewport gizmo handles and 3D scene objects (no reliable signal), timeline frame fields and the geometry spreadsheet cells (see §3, priority "later"). These stay words-only rather than approximate.

---

## 2. Investigation findings (what exists, what is reusable)

Read: `vision/service.py`, `vision/grounders.py` (Houdini section), `vision/probes/houdini_probe.py`, `vision/probes/probe_core.py`, `vision/probe_client.py`, `vision/apps.py`, `app/vision_bridge.py`, `app/step_state.py`, `ingestion/targets_houdini.py`, `docs/houdini_grounding.md`, `docs/later.md`.

**Reused unchanged**
- Capture + OCR + change detection (`vision/capture.py`, `vision/ocr.py`, `vision/scene.py`): one capture per look, only changed regions re-read.
- The gate (`vision/verify.py`) and the `Grounded` result: no rectangle without two signals or an exact probe rectangle; ambiguity draws nothing.
- Target schema `TargetRef` with kinds `node`, `parm`, `pane` (schema 0.16); the step resolver (`ingestion/targets_houdini.py`).
- Overlay and coordinate conversion (`vision/overlay.py`, `shared/grounding.py`), the `GroundCache` and probe revision counters (`ui_rev`, `scene_rev`) in the bridge: cached rectangles are dropped when the revision, the window rectangle or the words change.
- Houdini grounders `ground_houdini_node / pane / parm`, the guide logic for "Tab part done when the node exists", "node part done when selected".

**Differences from Blender that matter**
- Houdini draws its own widgets (OpenGL), so there is no Qt widget tree for parameters, shelf or menus: exact rectangles exist only for panes and network nodes (via `hou`). Parameters, shelf, menus and the Tab menu need OCR matched against a **closed list** (the node's own label list, `knowledge/app_vocab/houdini.json`).
- Blender's add-on is installed once as an add-on; Houdini has no installed state in GuideWire: the probe is started by hand (the gap this plan closes first).
- `probe.json` is a single file for all applications (`probe_core.info_path`): Blender and Houdini open together overwrite each other. Needs a per-application file name (small change, Part A).
- `validated=False` applies to Blender's toolbar/area reading. The Houdini path in `VisionService._houdini_look` does not use it, but `VisionBridge.look` still says "Screen checking is available for Blender only" whenever the service returns no context; the Houdini message must not take that path.

**Identification methods, for Houdini 22.0.466 (measured 23 Nov unless marked)**

| Method | Works for | Limit |
|---|---|---|
| HOM (`hou`) via the probe | node tiles (`posToScreen`), pane rectangles (`qtScreenGeometry`), parameter pane's node and label list, viewport state, selection, scene counts | Cannot report parameter fields, shelf, menus, Tab menu |
| Houdini's Qt top-level windows (by object name) | pane contents (`parmdialog`, `DM_ViewLayout`, `playbar`) | Popups (Tab menu, menus) are not guaranteed to be Qt windows: to be measured in Part B |
| Windows UI Automation | not measured | Expected to show one custom window; **to measure** in Part B before relying on it |
| OCR (Windows OCR, already used) inside a known pane rectangle | parameter labels, shelf tab and tool words, menu bar words, Tab menu entries | Icon-only shelf buttons have no words: use the tool's tooltip-free name from the probe list when it exists, else words-only |
| Pixel/layout detection | not used for Houdini | Blender-specific |

---

## 3. Coverage by interface area

Priority is how often tutorials use it and how reliably it can be found.

| Area | Target | Method | Granularity | Priority |
|---|---|---|---|---|
| Network editor | node by name or type | probe tile | precise | done, A wires it |
| Network editor | several nodes (connect A to B) | two probe tiles, drawn as a pair | grouped | B |
| Network editor | connection points | tile edges only if the probe reports inputs; else the two nodes | grouped | later |
| Network editor | "go to /obj/geo1" | probe network path | words | A |
| Parameter pane | label row | pane rect + OCR matched to the node's labels | precise | done, A wires it |
| Parameter pane | value field, checkbox, dropdown, button on that row | same row, right side of the row; box only the row | precise (row) | B |
| Parameter pane | folder (tab) that holds the parameter | folder names are in the template: OCR tab words in the pane | precise | B |
| Viewport | pane, tool state (`F`, `Enter`) | probe pane rect | contextual (declared) | done |
| Shelf | tab, tool button | OCR in the shelf bar vs closed list | precise or words | B |
| Menus | menu bar item, entries as opened | existing menu grounder over Houdini's bar | precise | B |
| Tab menu | entry for the node the step creates | OCR of the popup, matched to the node's label | precise | B |
| Timeline | playbar pane | probe pane rect | contextual | B (pane only) |
| Spreadsheet | pane | probe pane rect | contextual | later (cells need new probe fields) |
| Viewport gizmos, scene objects | | no reliable signal | words only | not planned |

Granularity rule (already in the gate, kept): precise when exact evidence exists; grouped when one action needs several targets (each still individually verified); contextual (a pane) only when the step itself names a place, never as a fallback for a failed precise lookup. A failed precise lookup is words plus the reason.

## 4. Confidence and validation (per target kind)

| Target | Evidence required for a box |
|---|---|
| node | probe reports the tile AND the node is in the shown network (two signals); several of the same type: the selected one, else ambiguous, no box |
| parm | parameter pane shows the step's node AND the label is in that node's list AND the label was read exactly once inside the pane rectangle with score >= 0.85 |
| shelf / menu / Tab entry | label read exactly once in the expected region AND the label is in the closed list for it |
| pane | probe rectangle (declared contextual, drawn as an outline, key named in words) |
| anything | the window belongs to houdini.exe / happrentice.exe / hindie.exe and is not covered; the rectangle is inside the window; the revision has not changed since it was found |

Invalidation: the cache key already includes `ui_rev`, `scene_rev`, the window rectangle and the words read; a change to any of them re-grounds. The Part C work adds scroll (parameter pane) and zoom/pan (network editor) to the probe's `ui` so a moved target clears at the next look, with look rate throttled (existing `SETTLE_SECONDS`, 1 look per second on a still screen).

---

## 5. Parts (one branch/PR each, many commits)

### Part A: make it work in the app
1. **Connect Houdini.** `vision/houdini_connect.py`: writes a Houdini **package** file (`<houdini pref dir>/packages/guidewire.json`) that adds `vision/houdini_pkg` to `HOUDINI_PATH`; that folder holds `python3.13libs/pythonrc.py`, which imports the probe and calls `register()` once. **Measured 4 Dec 2026:** `scripts/pythonrc.py`, `uiready.py` did not run; `python3.13libs/pythonrc.py` does, and Houdini runs every `pythonrc.py`, while `123.py`/`456.py` run only the first found (they would replace the learner's own). Packages are Houdini's supported way to add startup code without editing the learner's own settings. Functions: `status()` (not installed / installed, restart Houdini / probe live), `connect()`, `disconnect()`. Consent text shown first. No admin rights.
2. **Per-application `probe.json`** (`probe.houdini.json`, `probe.blender.json`; old name still read for Blender) so both can run.
3. **Honest states** in `VisionBridge.look` for Houdini: not running / not connected (Connect button) / connected / Start Here covering the window (words, no box). Remove the "Blender only" message for Houdini.
4. **Session UI**: the Connect button and status line on the guide card for a Houdini session (wording through the existing guide-line code).
5. **Done when**: start a session on the APEX FK video; the box follows steps 1 to 5 with no typed commands; offline tests for `status()`/`connect()`/`disconnect()` (temp pref dir) and the bridge states.

### Part B: the missing targets (focused on character rigging: APEX and KineFX)
Scope rule: GuideWire's content is character rigging, so rigging is the **priority, not a filter**. Closed lists stay the full vocabulary (`knowledge/app_vocab/houdini.json`): rigging and animation also need basic Houdini (Transform, Null, Merge, Box, the timeline and playbar, the Animation Editor, the Geometry Spreadsheet, File/Edit menus), and a rigging-only list would fail on those. Rigging nodes, shelf tabs and parameter folders are built, tested and measured first and break ties when the evidence is otherwise equal; they never force a match. A **basic-needs tier** (Tab menu for any node, main menus, playbar/timeline pane, Animation Editor pane, common general nodes) ships in Part B ahead of the long tail of rigging shelf tools. Same confidence rules for every target. Test videos are the APEX FK and IK rigs. A per-node-type label cache avoids re-matching the parameter pane on every look.
1. **Tab menu entries**: after Tab is pressed the popup's words are read; the entry matching the step's node label (closed list) is boxed.
2. **Shelf tabs/tools and main menus**: measure OCR on Houdini's top bars first, then ground through the existing header grounder with `knowledge/app_vocab/houdini.json` as the closed list. If not confident: words only.
3. **Parameter folders** that hold a parameter ("open the Transform tab first").
4. **Grouped node pairs** for "connect A to B".
5. **Unresolved 120 actions**: classify by cause; fix node-name and list-entry cases generically (no per-video tuning). Gizmos stay words only.

### Part C: display conditions
Measure and fix with the probe's rectangles as ground truth: 125% and 150% scaling, second monitor (left of and above the primary), window resized and maximised, custom desktop, network zoomed/panned (node off screen: no box, words say where), parameter pane scrolled. Add the Houdini rows to the display matrix on `umaima/demo-integration` (PR #62), not a second matrix.

### Part D: live test and promote
1. Houdini live suite like `scripts/vision_live_suite.py`: test network, every target kind, compared with probe rectangles (nodes, panes) and OCR boxes (parameters). **Zero wrong boxes is the bar.**
2. Real sessions on two videos (FK, IK) by hand, each highlight checked **against the video**, not the model output.
3. Flip `validated=True` only when A to C pass; update `docs/houdini_grounding.md`, `docs/later.md`, `docs/demo_guide.md`.

## 6. Tests

- **Unit** (fake `hou`, measured snapshot, recorded OCR words): connect/disconnect, status, coordinate mapping at scale 1.0/1.25/1.5, rectangle validation, each confidence rule above, ambiguity and missing target, granularity choice, bridge states.
- **Integration** (offline): session engine -> bridge -> grounder -> overlay rectangle, with a fake service carrying a real snapshot; Blender tests untouched and run after every stage.
- **Real Houdini** (this computer, Apprentice): `scripts/houdini_live_check.py` extended per part; screenshots and the probe's recorded numbers kept in `runs/`. Anything not run in a real Houdini is labelled as such in the report.
- **Performance**: look time per step recorded (`Stats` in the bridge); no OCR on an unchanged frame; no model call in the highlight path.

## 7. Manual tests (to write in `docs/manual_tests_houdini_highlights.md`)
1. Fresh Houdini, no typed commands, press Connect Houdini, restart Houdini: guide shows "Houdini connected" within a few seconds.
2. Select Pack Folder, step "set Replace Method": box on that row only. Select a different node: no box, "Select Pack Folder first".
3. Step "press Tab in the network editor": network editor outlined, key named. Press Tab: the entry for the step's node is boxed.
4. Click a shelf tool named in a step: box on that button; a tool not on the shelf: words only.
5. Leave the Start Here window open: the guide says to close it; no box.
6. Set Windows scaling to 150%, repeat 2: box still on the row.
7. Drag Houdini to the second monitor, repeat 2 and 3.
8. Pan the network away from the named node: no box, words say where to look.
9. Disconnect Houdini (button), restart Houdini: no probe, guide offers Connect again, Houdini's own settings unchanged.
10. Open Blender and Houdini together: both sessions highlight.

## 8. Order and risks
- A first (nothing else is usable without it), then B and C in either order, D last.
- Houdini Apprentice is installed here (`Houdini 22.0.466`); its licence must be checked at the start of each live run.
- OCR on menus and shelves is the least precise part; if not confident, Part B ships the Tab menu, node and parameter work and leaves menus as words.
- Package loading was confirmed live (4 Dec): the probe starts with no typed commands; the first read can take ~15 s while Houdini loads.
- Extraction side (finer steps for Houdini) is separate; when tested: three runs on all three apps, no per-video tuning.

## 9. Status (5 Dec 2026)

| Part | Branch | Done | Not done |
|---|---|---|---|
| A | `ayesha/houdini-highlights-a` (3 commits) | Connect/Disconnect Houdini (package file, `python3.13libs/pythonrc.py`), one probe file per application, honest not-connected/starting states, no box over a covering window or the Start Here window, no whole-pane stand-in. Live on Houdini 22.0.466. | Python versions other than 3.13; installed-app root path; Start Here seen once, not repeated. |
| B | `ayesha/houdini-highlights-b` (2 commits) | Tab menu: its own window is read (no longer masked) and the row that reads exactly the node is boxed (live). The probe reports each parameter's folder; a parameter on another tab says which tab, no box. | Drag-to-connect pairs (needs two targets in the guide; ~6% of recorded actions), shelf buttons and main menus (almost absent from the recorded rigging tutorials: re-measure before building). |
| C | `ayesha/houdini-highlights-c` | Live: window moved and resized, boxes stayed correct. Unit: frame scale, probe scale. | 125%/150% scaling, second monitor, network zoomed out of view, parameter pane scrolled: need the learner's display settings; steps are in `docs/manual_tests_houdini_highlights.md`. |
| D | on `-c` | `scripts/houdini_live_check.py` now judges each box against an independent source (probe tile, probe pane, words in the row), counts WRONG boxes and exits non-zero on any; `scripts/make_houdini_test_scene.py`, `scripts/seed_houdini_highlights_test.py`. | A clean full live run (my own tool's window lay over Houdini; the script correctly withheld boxes: 0 wrong); the two by-hand video sessions (D4, D5); `validated=True` stays False until those pass. |

Measured data behind the Part B order (3,767 recorded Houdini actions): set a parameter 1299, select a node 812, press a key 540, click 393, Tab menu about 250, drag 236.
