# Maya highlights: plan and what was measured (Part A, 6 Dec 2026)

Goal and rules: as `docs/houdini_highlights_plan.md`. A box goes on the **one** control a step means, found from Maya's own widgets; anything not found with evidence gets words and the reason, never a guess.
Read-only: nothing here changes the learner's scene. The shipped probe never creates, sets, selects or runs anything (a test checks it).

## What was measured in a real Maya 2027.2 (education), by `scripts/maya_ui_survey.py`
| Area | Finding | Used for |
|---|---|---|
| Qt | Python 3.13.9, PySide6 6.8.3, device pixel ratio 1.0; widget rectangles times the ratio equal the screen pixels (checked against screenshots) | all probe rectangles |
| Menu bar | A QMenuBar of real QActions with exact geometry; submenus are QMenus that fill in on `aboutToShow`. **The menu bar changes with the menu set, and `cmds.menuSet(currentMenuSet=)` does NOT rebuild it: the dropdown calls MEL `setMenuMode`.** `Skeleton`, `Skin`, `Constrain`, `Control` exist only in Rigging; `Key`, `Playback` only in Animation. 5 sets, 42 menus, 2716 items | `knowledge/app_vocab/maya_ui.json` |
| Shelf | tab bar is a QTabBar (exact tab rectangles); button rectangles from `findControl`. **The tab bar shows "Poly Modeling" where Maya's name is "Polygons"**; tutorials use the shown word | tab and button targets |
| Option boxes (Create > Polygon Primitives > Cube Options) | a top-level QWidget `OptionBoxWindow`; every label and every field is a Qt widget with an exact rectangle | Part B |
| Channel Box / Attribute Editor | docked as tabs in one column: **only one is visible at a time** (the other has no rectangles). Channel Box is `QmayaChannelBoxTableView`: row text was not readable through the model in this read; needs a second look with the tab showing | Part B (to measure) |
| Outliner | its rows are not a Qt item view (only the filter popup is); rows probably painted by Maya | Part B (to measure; else words only) |
| Attribute Editor | named layouts (`AEStackLayout`...); attribute controls not yet listed (needs deeper tree with a node selected) | Part B (to measure) |
| Viewport | `M3dView.worldToView` returns view coordinates for a node's pivot; the 3D port widget gives the origin. **Not yet compared with a capture** (two windows covered the viewport during the check; the joint and cube at the same point projected differently, so the read must be fixed first) | Part C |
| Windows UI Automation | not measured | Part B |

## Part A: done
- `ingestion/targets_maya.py` + catalogue: menu paths (with the menu sets that have the menu), shelf tabs, shelf buttons, tool-box tools, the menu-set selector. On the two demo tutorials 7 of 53 phrases now resolve (was 1); the other 46 are Channel Box, Outliner, option-box fields, scene object names and viewport items (Parts B and C). Not guessed: a dialog's "Mirror" is not the shelf's "Mirror".
- Grounder: a menu that is in another menu set points at the menu-set dropdown with "Switch the menu set first"; a shelf button on a tab that is not showing points at that tab; a button the tutorial put on a different tab than Maya has it on is words only.
- Probe: shelf tab rectangles and names. `vision/maya_connect.py` + `vision/maya_pkg`: Connect Maya writes one module file and removes it again; the bridge says why Maya cannot be read (not connected / restart / starting).

## Not in Part A (follow-ups)
- The **Connect Maya button** in the session screen (`app/ui/screens.py`): the module and the status text exist, the button is not wired (that file had uncommitted changes of another piece of work when Part A was written).
- `ingestion/split.py` still treats every Maya action as findable (changing it changes how extraction splits steps, which needs the three-run tests on all three apps).
- Parts B (panels, dialogs), C (viewport, scene objects), D (live suite, display scaling 125/150%).
