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
| Channel Box / Attribute Editor | docked as tabs in one column: **only one is visible at a time** (the other has no rectangles). The Channel Box table's model cannot be reached from Python, **but Qt accessibility (`QAccessible`) names every row and gives the label's and the value's exact rectangle** | Part B: done |
| Outliner | its rows are not a Qt item view and not in the accessibility tree either (`TpanelDagOutliner` paints them); only the pane's rectangle is known | pane only; items words only (Part C idea: OCR inside the pane against the scene's own node names) |
| Attribute Editor | Maya lists its frames and controls by path (`cmds.lsUI`) and each has a Qt rectangle; frames and buttons carry labels. Accessibility sees only its menus and buttons. Rows must be clipped to the scroll area (frames below it are hidden behind the Notes box) | Part B: frames, buttons; attribute fields inside an opened frame not yet read |
| Viewport | `QmayaGLWidget` gives the 3D port's exact rectangle; `M3dView.worldToView` (y counted from the bottom) gives a node's pivot. **Compared with a capture: a cube and three locators land within 2 px of where Maya drew them.** The earlier odd read came from an uninitialised pointer | Part C |
| Open menus | an open menu is a top-level `QMenu`; `actionGeometry` gives every row's exact rectangle (read without opening anything; the survey popped one up to test) | Part B: done |
| Windows UI Automation | not measured (Qt accessibility already answers) | - |

## Part A: done
- `ingestion/targets_maya.py` + catalogue: menu paths (with the menu sets that have the menu), shelf tabs, shelf buttons, tool-box tools, the menu-set selector. On the two demo tutorials 7 of 53 phrases now resolve (was 1); the other 46 are Channel Box, Outliner, option-box fields, scene object names and viewport items (Parts B and C). Not guessed: a dialog's "Mirror" is not the shelf's "Mirror".
- Grounder: a menu that is in another menu set points at the menu-set dropdown with "Switch the menu set first"; a shelf button on a tab that is not showing points at that tab; a button the tutorial put on a different tab than Maya has it on is words only.
- Probe: shelf tab rectangles and names. `vision/maya_connect.py` + `vision/maya_pkg`: Connect Maya writes one module file and removes it again; the bridge says why Maya cannot be read (not connected / restart / starting).

## Not in Part A (follow-ups)
- The **Connect Maya button** in the session screen (`app/ui/screens.py`): the module and the status text exist, the button is not wired (that file had uncommitted changes of another piece of work when Part A was written).
- `ingestion/split.py` still treats every Maya action as findable (changing it changes how extraction splits steps, which needs the three-run tests on all three apps).
- Parts B (panels, dialogs), C (viewport, scene objects), D (live suite, display scaling 125/150%).

## Part B: done (6 Dec 2026)
- Probe `panels` block (read through Qt accessibility and Maya's own `lsUI`; cached 1 s because reading everything costs about 0.25 s on Maya's main thread): Channel Box rows, Attribute Editor frames and buttons, every open window's controls and buttons, open menus' rows.
- Targets: `pane` (Channel Box, Attribute Editor, Outliner, Time Slider, Range Slider, Status Line, Command Line) and `parm` (a Channel Box or Attribute Editor row, or a control of an open window such as "Mirror Joint Options > Search For"). On the demo tutorials 22 of 53 phrases resolve (was 7).
- Grounders: a row is pointed at only when the label matches exactly one real row; a window that is not open says "Open X first"; a pane that is not showing says where to click (the Channel Box and Attribute Editor share a column); an open menu is read from Maya's own rows (the deepest open menu on the path).
- Checked live in Maya 2027.2: Channel Box rows, the Polygon Cube Options window's fields and buttons, and a name that is not in the window.
- Known limits: the full probe read takes 0.26 to 0.42 s and runs on Maya's main thread (Part D: cut it with revision counters); Outliner rows are words only; Attribute Editor fields inside an opened frame are not read yet; dialog labels are matched after dropping the trailing colon, so "Mirror across YZ" (a tutorial's own words for a radio button) is words only.

## Part C: done (6 Dec 2026) - scene objects in the 3D view
- Probe: a node name that rides in the probe's `attributes` list (the same list that answers "does it exist") is also projected: the active 3D view's exact rectangle (`QmayaGLWidget`) plus `M3dView.worldToView` for its pivot, and for real geometry (mesh, NURBS surface or curve) its projected bounding box. A joint or a locator gets a 28 px square at its pivot (its own box is far larger than what Maya draws). Read only; one name that matches two nodes is reported ambiguous.
- Targets: `node` for names that read as names ("joint1", "leftThigh", "L_arm", "Viewport > leftThigh"); plain words ("Mesh", "hip") are left to the words. Whether the scene has the node is the grounder's question.
- Grounder: exactly one node with the name and its point inside the view: a box. Not in the scene: "There is no X in the scene yet". More than one node: no box. Outside the view: the whole 3D view as a region with "select it and press F". The bridge adds the step's node names to what the probe is asked.
- Checked live in Maya 2027.2 against a capture: a cube's projected box matches the drawn cube (685..709 against 686..711 on screen), three locators' pivots within 2 px.
- Not done, by design: viewport manipulator handles (the screen never names them; any box would be approximate), occlusion (an object hidden behind another is still boxed), Outliner rows (not readable; words only), Hypershade and Node Editor contents (a floating window shows through the `dialogs` block by title only; its nodes are painted), materials (Attribute Editor swatches are not read), components (vertices, edges, faces).

## Part D: occlusion and probe cost (6 Dec 2026)
- Probe `occlusion(node)` per projected node, read only: rays from the camera (`M3dView.getCamera`, `MFnCamera.eyePoint`) to the node's centre and eight points just inside its bounding box (a joint/locator: its pivot) tested against every other visible, non-intermediate mesh with `MFnMesh.closestIntersection`. `blocked` only when every ray is stopped by another mesh (the blockers are named); `clear` when any ray passes; `unknown` (never called hidden) for wireframe/bounding-box display, X-ray, X-ray joints, more than 60 visible meshes, or any Maya error; a see-through blocker is simply not counted.
- Grounder: `blocked` gives state container_hidden with the node's own rectangle and "X is here, but it is behind Y. Hide Y (select it, Ctrl+H), or orbit the camera".
- Checked live in Maya 2027.2 (a sphere, a cube inside it, a cube outside, a cube half out, a joint inside the inner cube): the inner cube `blocked` by the sphere, the outside and half-out cubes `clear` (matches the screenshot), the joint `blocked` by the inner cube and the sphere, wireframe and X-ray `unknown`, a transparent sphere stops counting as a blocker, a hidden sphere stops blocking. The ray test costs 13 to 17 ms for five nodes (the first call 218 ms with imports); the projection alone 2 ms.
- Probe cost: the panels read measured 74 to 98 ms in a plain scene (0.26 to 0.42 s in the survey scene). It is now cached for ten times as long as the last read took (at least one second), so Maya's main thread spends at most about a tenth of its time on it however big the scene.
- Out of reach (checked, not attempted): Outliner rows (no accessible rows), components (vertices/edges/faces) and manipulator handles (drawn by the viewport, not exposed).
