# Manual tests: Maya Quick Rig window and the small guide box (Windows, Maya 2027)

Start Maya with the probe: `powershell -ExecutionPolicy Bypass -File scripts\start_for_testing.ps1 maya` (or press **Connect Maya** in a Maya session, then start Maya). Import any single-mesh biped. Run the app with `python -m app.ui.main_window`, **Add demo tutorials**, open **Maya quick rig**, press Start, switch **Watch my screen** on.
Open **Quick Rig** (Rigging shelf), choose **Step-By-Step**, and create a character, so all five numbered sections show. Keep Maya in front.

| # | Do | Expect |
|---|---|---|
| 1 | Open a Maya session with the **Watch my screen** switch off | a **Connect Maya** button is visible from the start (it was missing before) |
| 2 | Step 3 "Open the Quick Rig tool window" with the Rigging shelf showing | a box on the **Quick Rig** shelf button |
| 3 | Step 4 | a box on the new-character button (small "+" at the top right of Quick Rig) |
| 4 | Step 5 | a box on the **Step-By-Step** radio |
| 5 | Step 6 | a box on the "+" (Add selected meshes) under 1) Geometry; the note ends "(Do the 3D view part of the step first.)" |
| 6 | Step 7 | a box on **Create / Update** under 2) Guides (not the other two) |
| 7 | Step 10 | a box on the left-to-right mirror icon under 3); note ends "(Do the Outliner part of the step first.)" |
| 8 | Step 12 | a box on **Create / Update** under 4) Skeleton and Rig Generation |
| 9 | Steps 13 and 15 | a box on the Binding Method dropdown's label under 5) Skinning |
| 10 | Step 14 | the whole 3D view is outlined: "Work in the 3D view." |
| 11 | Scroll the Quick Rig window so one "Create / Update" is out of sight, then step 7 | no box (the matching needs all three showing); words only |
| 12 | Close Quick Rig, then step 4 | no box; "Open Quick Rig first" |
| 13 | The small guide box on any step that has "how to tell it worked" | the lines show under a "How you can tell it worked:" heading with no button to open first |
| 14 | Minimize the small guide box (the dash) | the tab reads **GuideWire 3 ▸** (the step number only, no "/16") |
| 15 | Ask GuideWire "where do i start rigging in maya" (picker left on Blender) | the card says **Maya**, and Save/Start session opens a Maya session |

What to write down if something fails: the step, which Quick Rig sections show, the Windows display scaling, and the line from `python scripts/vision_check.py --file demo/data/maya_quick_rig_8RqfDcoP0jI.json --app maya --step sNN --no-advance`.
