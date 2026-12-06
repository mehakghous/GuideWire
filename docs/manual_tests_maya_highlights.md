# Manual tests: Maya highlights, Part A (Windows, Maya 2027)

Start Maya the usual way after pressing nothing, or with `powershell -ExecutionPolicy Bypass -File scripts\start_for_testing.ps1 maya` (probe loaded). Sign in to Autodesk if asked. Open a new scene. Use the project's venv.
Run the app with `python -m app.ui.main_window`, log in, **Add demo tutorials**, open **Maya leg IK** (or **Maya quick rig**) and press Start. Keep Maya in front and not covered by other windows.

| # | Do | Expect |
|---|---|---|
| 1 | Step "Select the Joint tool from the Animation shelf" with the **Poly Modeling** shelf showing | a box on the **Rigging** shelf tab (not on a button): "Open the Rigging shelf tab first, then click Create Joints" |
| 2 | Click the Rigging tab | the step's words stay (the tutorial named the Animation shelf and Maya has the button on Rigging): **no box** on the button, only words |
| 3 | Step "Skeleton > Mirror Joints" with the **Modeling** menu set | a box on the menu-set dropdown: "The Skeleton menu is in the Rigging menu set. Switch the menu set first." |
| 4 | Switch the menu set to **Rigging** by the dropdown | a box on the **Skeleton** menu in the menu bar: "Click Skeleton, then Mirror Joints" |
| 5 | Open Skeleton and hover Mirror Joints | the box follows the open menu (read from the screen text) |
| 6 | Maya quick rig, step "Rigging Shelf Tab" | a box on the Rigging tab; if Rigging is showing it says "The Rigging shelf is already showing" |
| 7 | Step "Quick Rig Icon" | with the Rigging tab showing: a box on the Quick Rig button; with another tab showing: a box on the Rigging tab |
| 8 | Move or resize the Maya window while a box is shown | the box disappears at once (the old snapshot is refused) and comes back in the right place after a moment |
| 9 | Close Maya and start a session | the guide says GuideWire cannot see inside Maya, with the reason (not connected / restart Maya), never "Open Maya in front" while it is in front |
| 10 | Any step with Channel Box, Outliner, a dialog field or a viewport item | words only, no box (Parts B and C) |

What to write down if something fails: the step, the menu set and shelf tab showing, the Windows display scaling, and the line from `python scripts/vision_check.py`.

## Part B (panels, windows, open menus)
Select a cube (Create > Polygon Primitives > Cube) so the Channel Box and Attribute Editor have something to show.

| # | Do | Expect |
|---|---|---|
| 11 | A step "Channel Box > Translate X" with the **Channel Box** showing | a box on the Translate X **value** cell |
| 12 | Click the **Attribute Editor** tab on the right edge, same step | no box; words: "Open the Channel Box ... click its tab on the right edge" |
| 13 | Step "Mirror Joint Options > Search For" with Skeleton > Mirror Joints > option box **closed** | words only: "Open Mirror Joint Options first" |
| 14 | Open the option box (Skeleton > Mirror Joints, the small box beside it) | a box on the Search for field; "Replace with" the same; the Mirror button for "Mirror Joint Options > Mirror" |
| 15 | Move the option window | the box follows within a second |
| 16 | Step "Attribute Editor > Tessellation Attributes" with a mesh selected and the Attribute Editor showing | a box on that section header; scroll it out of view: no box |
| 17 | Step "Outliner" | a region box on the Outliner panel; "Outliner > <a node>" stays words only |
| 18 | Open Create (leave it open) with a step "Create > Polygon Primitives > Cube" | a box on Polygon Primitives; open it: a box on Cube |
| 19 | Type quickly in the Channel Box while the guide runs | Maya stays responsive (the probe reads at most once a second); if it stutters, write it down |

## Part C (objects in the 3D view)
Make a cube and a joint (Skeleton > Create Joints, click twice, Enter) so there are objects with names (`pCube1`, `joint1`).

| # | Do | Expect |
|---|---|---|
| 20 | A step that selects `joint1` with the joint in view | a small square on the joint (not a big box) |
| 21 | A step that selects `pCube1` | a box around the cube, within a few pixels of its drawn outline |
| 22 | Orbit or zoom, keep the step | the box follows within a second |
| 23 | Pan the joint out of the view | the whole 3D view is outlined with "select it and press F" |
| 24 | Rename the joint, same step | no box; "There is no joint1 in the scene yet" |
| 25 | Two objects with the same short name under different parents | no box |
| 26 | Put a small cube inside a bigger sphere (both visible, smooth-shaded), step selects the cube | the cube's place is outlined and the note says it is behind the sphere, naming it (Part D) |

## Part D (hidden behind other objects)
Smooth-shaded view, a big `pSphere1` with a small `pCube1` fully inside it.

| # | Do | Expect |
|---|---|---|
| 27 | Step selects `pCube1` | outline where the cube is; note "behind pSphere1. Hide pSphere1 (select it, Ctrl+H), or orbit..." |
| 28 | Move the cube out of the sphere (or hide the sphere) | the normal "Select pCube1" box, no "behind" |
| 29 | Press 4 (wireframe) with the cube inside the sphere | normal box; nothing is called hidden in wireframe |
| 30 | Turn on X-ray (Shading > X-Ray), cube inside | normal box |
| 31 | Give the sphere a see-through material (transparency up), cube inside | the cube is not called hidden (a see-through blocker hides nothing) |
| 32 | A joint inside a mesh with X-ray joints on | normal square at the pivot |
| 33 | A cube half out of the sphere | normal box (some rays get through) |

## Display scaling and Connect
| # | Do | Expect |
|---|---|---|
| 34 | (125% was checked live on 6 Dec 2026: all matched. Still worth 150% on a screen that offers it.) Windows Settings > Display > Scale 150%, restart Maya, start Maya, repeat tests 2, 9, 21 | boxes still on the same things (menu, Channel Box row, cube); if off by a constant ratio, write the ratio down |
| 35 | Press Connect Maya with Maya closed, then start Maya | the probe comes up without typing anything; the session says connected |
| 36 | Press Disconnect Maya | the file is gone; the running Maya keeps the probe until restarted (the message says so) |
