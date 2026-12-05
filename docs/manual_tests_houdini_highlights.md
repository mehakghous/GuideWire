# Manual tests: Houdini highlights (Parts A to D)

Plan: `docs/houdini_highlights_plan.md`. Branches: `ayesha/houdini-highlights-a`, `-b`, `-c` (each builds on the one before; D's script changes are on `-c`).
Each test says **Do** (exact clicks and commands), **Expect** (what you should see) and **Why** (what it proves, so you know what a failure means). Write PASS or FAIL in the last column. A FAIL with a screenshot is more useful to me than a description.

## 0. Before you start (once)

**What you need:** Windows, Houdini Apprentice 22.0.466, this repository with its `venv`.

**0.1 Build the test scene** (a small Houdini file the tests rely on). In PowerShell:
```powershell
cd C:\dev\GuideWire
& "C:\Program Files\Side Effects Software\Houdini 22.0.466\bin\hython.exe" scripts\make_houdini_test_scene.py
```
Expect: `saved C:\dev\GuideWire\local_data\houdini_test_scene.hip ['box1', 'packfolder1', 'skeleton1']`.
Why: the steps below name `packfolder1`, `box1` and `skeleton1`. The scene is the same for everyone, so a failure is about GuideWire and not about your scene.

**0.2 Make the test account and tutorial:**
```powershell
venv\Scripts\python scripts\seed_houdini_highlights_test.py
```
Expect: `added: Houdini highlight test (5 steps)` and a login file `local_data\houdini_highlights_test_login.txt` (open it to read the email and password).
Why: a separate database, so your own tutorials are untouched. The tutorial has 5 steps: (1) go inside `geo1` (a freshly opened scene shows /obj, so the nodes inside geo1 are not on screen until you double-click it), (2) select `packfolder1`, (3) set Replace Method, (4) press Tab in the network editor, (5) create a Skeleton Blend node.

**0.3 Start the app with that database:**
```powershell
$env:GUIDEWIRE_DB = "C:\dev\GuideWire\local_data\houdini_highlights_test.sqlite"
venv\Scripts\python -m app.ui.main_window
```
Log in with the email and password from the login file. In the list, click **Houdini highlight test (5 steps)**.

**0.4 Make sure nothing is left from earlier:** close Houdini. Delete `guidewire.json` from your Houdini preferences `packages` folder if it exists. On this computer that folder is `C:\Users\Ayesha Raza\OneDrive\Documents\houdini22.0\packages` (Windows redirects Documents to OneDrive; the app prints the exact path after you press Connect). Delete `%LOCALAPPDATA%\GuideWire\probe.houdini.json` if it exists.
Why: test 3 needs the "not connected" state.

**0.5 Screen layout (important; the second most common reason for "no highlights").** GuideWire refuses to draw a box on a part of Houdini that another window lies over, and cannot read words under another window. So: keep Houdini **in front and fully visible**, and put GuideWire's window next to it or minimise it (the session has "Minimize GuideWire (the small guide stays on screen)"). Do not leave Chrome, Explorer, VS Code or the Claude app over Houdini. In particular the network editor is at the **bottom right** of Houdini's default layout: a window on the right half of the screen hides it, so nodes get no box. (Windows that cannot be clicked, such as screen-share borders, are ignored.) When a box is withheld because of a window, the guide says "Cannot reach <node> yet" and "Another window covers this part of Houdini: move or close it". This is a safety rule, not a bug; test 13 checks it.

## Part A: Connect Houdini and the session path

| # | Do | Expect | Why | Result |
|---|---|---|---|---|
| A1 | In the app press **Start session**, then **Start**. Houdini is closed. Leave "Watch my screen and highlight the next click" ticked. | The status line under "On your screen" says to open Houdini in front ("Open Houdini in front so GuideWire can see it"). No **Connect Houdini** button. | Before Houdini exists there is nothing to connect to, and the message must say that, not blame the connection. | |
| A2 | Start Houdini (Windows Start menu > Houdini Apprentice). Click through its **Start Here** window if shown (close it). Bring Houdini to the front. | The status line changes to: "GuideWire cannot see inside Houdini yet. Press Connect Houdini, then start Houdini." and a **Connect Houdini** button appears. No box anywhere. | Houdini is open but its probe is not running: the guide must name that exact reason and offer the fix. | |
| A3 | Press **Connect Houdini**. In the notice press **No**. | Nothing changes. Check in File Explorer: `guidewire.json` does **not** exist in the `packages` folder named in 0.4. | Nothing may be written to your Houdini preferences without a yes. | |
| A4 | Press **Connect Houdini** again, press **Yes**. | Status line: "GuideWire is set to connect when Houdini starts. Start (or restart) Houdini." (or "Houdini is still starting" if a probe file exists). The status line also prints the file's path. That file now exists (open it in Notepad: it names `C:/dev/GuideWire/vision/houdini_pkg`). **Houdini only reads this file when it starts: a Houdini that was already open must be closed completely (File > Quit) and opened again. This is the most common reason for "no highlights".** The button now reads **Disconnect Houdini**. | The connect action wrote exactly one file, and the same button can undo it. | |
| A5 | Close Houdini completely (File > Quit). Start it again from the Start menu and type nothing in it. Open `local_data\houdini_test_scene.hip` (File > Open). In the network editor (bottom right) double-click the **geo1** box. Click **packfolder1**. Wait up to 30 seconds. | The "cannot see inside" line and the Connect button go away. The file `%LOCALAPPDATA%\GuideWire\probe.houdini.json` exists. In your Houdini preferences folder only `packages\guidewire.json` was added by GuideWire. | Houdini started the probe by itself from the package file: no typed commands. The first read can take ~15 s while Houdini loads. | |
| A6 | In the app, step 2 "Select the Pack Folder node" is active (after step 1: double-click geo1). Look at Houdini (in front). Click **packfolder1** if it is not selected. | A coloured box on the **packfolder1** tile in the network editor, and nothing else. When it is selected the step completes by itself ("Done" is not needed). | The node's rectangle comes from Houdini itself (exact), and the step completes only when Houdini reports the node selected. | |
| A7 | Step 2 "Set Replace Method on Pack Folder" is active with **packfolder1** selected and the parameter pane showing **Pack Folder**. | A box on the **Replace Method** row of the parameter pane (the label to the right edge of the pane), not on the whole pane. | The row is found by reading the words in the parameter pane and matching them to Pack Folder's own list of labels. | |
| A8 | Click empty space in the network editor so **no node** is selected (the parameter pane goes empty or shows /obj). | No box on Replace Method. The guide says to select the Pack Folder node first. | A parameter must never be boxed when its node is not the one shown. | |
| A9 | Step 3 "Open the Tab menu" is active. | The network editor is outlined, with the words "Press Tab with the mouse over the network editor." | A pane is a declared place ("work here"), never a stand-in for a control that was not found. | |
| A10 | Drag **File Explorer** (or any window) so it covers **packfolder1**'s tile. Select step 1 again (click it in the step list) if needed. | The box on the node disappears and the words say another window covers this part of Houdini. Move the window away: the box returns within a second or two. | GuideWire knows where the node is from Houdini, but a box over another window would point at the wrong thing. | |
| A11 | Start Houdini fresh with a new empty preferences folder so **Start Here** shows (or, if you see it at a normal start, leave it open). | While it is open: no boxes; the guide says "Close the Houdini Start Here window first". Close it: boxes work. If Start Here never shows on your computer write "not reproducible". | Start Here covers the middle of Houdini at first starts. (Seen once as a window titled Start Here; the check is also unit-tested.) | |
| A12 | Open **Blender** with the GuideWire add-on and Houdini at the same time, one session in each. | Both highlight. Two files exist in `%LOCALAPPDATA%\GuideWire`: `probe.json` and `probe.houdini.json`. | Each application has its own connection file, so one does not overwrite the other. | |
| A13 | (Only if you have your own `pythonrc.py`, `123.py` or `456.py` in `Documents\houdini22.0\scripts` or `python3.13libs`.) Start Houdini. | Yours still run. | GuideWire adds its own `pythonrc.py` beside them and does not replace them. | |
| A14 | In the session press **Disconnect Houdini**, press **Yes**. Close and restart Houdini. | `guidewire.json` is gone from the `packages` folder. No `probe.houdini.json` after the restart. The guide offers **Connect Houdini** again. | Undo is complete and leaves Houdini as it was. | |

## Part B: the Tab menu and parameter tabs

Set-up: connect again (A4), restart Houdini, open the scene, double-click **geo1**, click empty space in the network editor.

| # | Do | Expect | Why | Result |
|---|---|---|---|---|
| B1 | Step 4 "Create a Skeleton Blend node" is active. Hover the network editor (bottom right) and press **Tab**. Do not type anything yet. | A list of categories (Animation, Attribute, Character FX, ...) opens. No box on any category. The words ask you to find Skeleton Blend. | Categories are not the node the step means. A box on one would be a wrong box. | |
| B2 | Type **Skeleton Blend** (the Tab menu searches as you type). A second list appears to the right ("Skeleton", "Skeleton Blend", "Skeleton Mirror", ...). | A box on the row that reads exactly **Skeleton Blend**: not on "Skeleton", not on "Skeleton Mirror", not on the text you typed. Words: "Click Skeleton Blend in the Tab menu (or press Enter)". | Whole rows are compared, so a longer name that contains the word is not mistaken for it. | |
| B3 | Press **Escape** twice (closes the menu). Press **Tab**, click the category **Character FX**. | A submenu opens. If it lists the node, the box is on its row; if it does not, no box. | A submenu is a window of its own; the same rule applies to it. | |
| B4 | Press Tab, type **Skeleton** only. | The box is on the row that reads exactly "Skeleton" in the results (the first row), and not on "Skeleton Blend". | Same rule in the other direction. | |
| B5 | Press **Enter** to create the node. Step 4 completes (a Skeleton Blend node exists). | The box disappears and the step is marked done. | The step completes only when Houdini reports the node, not because the menu was opened. | |
| B6 | (Needs a node whose parameters sit on tabs; many APEX nodes do. Create one, select it, and make sure the parameter pane shows its first tab. If you cannot find a node whose parameter is on a different tab than the one showing, write "not testable" and skip.) Use a step that sets a parameter that lives on another tab. | The guide says "Open the <tab name> tab (or section), then set <parameter>". No box on the pane or the tab. | The probe reports which tab holds a parameter; GuideWire cannot see which tab is open, so it says which, and draws nothing it cannot verify. | |

Not built yet in Part B (so do not test): dragging a connection between two nodes (words only, the source node still gets its box), shelf buttons, main menus. In the recorded rigging tutorials these are rare (about 6% of actions are drags; menus and shelf almost none).

## Part C: window and display conditions

Set-up: connect, restart Houdini, open the scene, double-click **geo1**, select **packfolder1**, start session step 1 or 2 so a box shows.

| # | Do | Expect | Why | Result |
|---|---|---|---|---|
| C1 | Un-maximise Houdini (the middle button at the top right), drag it to another part of the screen and drag its edges to make it smaller (about 800 x 640). | In each new position and size the box is still on the same node tile or parameter row, within about a second. | Boxes come from Houdini's reported positions plus the window position every time: nothing is remembered. | |
| C2 | Maximise Houdini again. | Same. | | |
| C3 | In the network editor scroll the mouse wheel to zoom in until **packfolder1** leaves the editor. | No box. The words say packfolder1 is not in the part of the network that is shown (create it or pan to it). Zoom out: the box returns. | A node off screen has nothing to point at: no box is better than a box in the wrong place. | |
| C4 | Parameter pane: collapse or scroll it so **Replace Method** is out of sight. | No box on the pane. The guide says to scroll or open the folder. | Same rule. | |
| C5 | **Display scaling 125%.** Windows Settings > System > Display > Scale: 125%. Sign out and in if Windows asks. Restart Houdini and GuideWire. Repeat A6, A7. | Boxes on the same targets (the tile, the row). If a box is off by more than a few pixels, take a screenshot. | The probe reports Houdini's logical pixels; GuideWire multiplies by the display scale. This is the test that the multiplication is right. | |
| C6 | **Display scaling 150%.** Repeat C5 at 150%. | Same. | | |
| C7 | **Second monitor.** Press Win+P > Extend. Drag Houdini onto the second monitor. Repeat A6, A7, B2. Then put the second monitor to the left of the first (Settings > Display > drag the screens) and repeat. | Boxes land on the right targets on either monitor, including when screen coordinates are negative (left of the main screen). | Window and monitor offsets are added to each rectangle. | |
| C8 | Put Windows back to 100% and one screen when you finish. | | Leave the computer as you found it. | |

Seen already on this computer (100%, one screen): the window moved and resized to 801 x 633 at x = 7: node box, parameter row box and the network-editor outline all landed correctly (`runs/houdini_partC_resized.png`). Scaling and a second monitor were **not** measured: they need your display settings.

## Part D: the live suite and the decision to promote

| # | Do | Expect | Why | Result |
|---|---|---|---|---|
| D1 | Houdini in front and fully uncovered, the scene open, **geo1** shown, **packfolder1** selected, the parameter pane showing Pack Folder. In PowerShell: `venv\Scripts\python scripts\houdini_live_check.py runs\houdini_live` | The last lines read `correct boxes 4, WRONG boxes 0, missed 0` (or higher "correct"). The script exits with 0. `runs\houdini_live\houdini_live.png` is saved. | The bar for promoting Houdini is **zero wrong boxes**: every box is compared with Houdini's own rectangles (nodes, panes) or with the words read in the parameter row. | |
| D2 | Open `runs\houdini_live\houdini_live.png` and look at every coloured box (red nodes, orange panes, green parameter rows). | Each box sits on the thing its line in the output names. | A person confirms the comparison the script did. | |
| D3 | With a window of another program over Houdini, run D1 again. | "capture not saved: a window of another program covers Houdini" and boxes withheld, `WRONG boxes 0`. | Failing safe: nothing wrong is drawn when the screen cannot be trusted. | |
| D4 | Real session on the APEX FK demo tutorial (from **Add demo tutorials**) with the video of that tutorial playing next to it: follow the first 10 steps. For each step compare the box with what the video shows being clicked. | Boxes agree with the video, or there is no box and words. Write each step number where a box was wrong or missing. | The extraction text and the screen both matter: only the video shows what the author really did. | |
| D5 | Repeat D4 on the APEX IK tutorial. | Same. | | |

**Promotion rule:** `vision/apps.py` keeps Houdini as `validated=False` until A to D all pass on your computer. I have not changed it. (The Houdini path does not depend on that flag, but it is the honest label until D4 and D5 are done by hand.)

## What I ran myself (so you know what is not new information)
- Offline: all Houdini, bridge and vision tests pass; the full suite passed on the Part A code (1949 passed, 2 skipped) before Parts B and C were added.
- Live on this computer's Houdini, through the real vision path: the probe starting by itself from the package file; boxes on `packfolder1` and the Replace Method, Pack Output and Reload Names rows; no box for a label the node does not have; the Tab menu entry (the red box on the "Skeleton Blend" row, `runs/houdini_tabmenu_boxed.png`); a moved and resized window.
- **Not run live:** display scaling, a second monitor, zooming the network out of view, tab-name guidance on a real node with tabs, D4 and D5. Part D's clean full run could not be done in my session because my own tool's window lay over Houdini; the script fails safe in that case, as D3 expects.

## What I found when I ran it myself (5 Dec 2026, after you reported no highlights)
Run through the real session code (`SessionEngine` + `VisionBridge` + the real vision service) on the seeded tutorial, against a Houdini started from the Start menu route with no test settings:
- **Cause 1 (yours, most likely):** your open Houdini was started at 5:09:57 PM; the Connect file was written at 5:11:18 PM. Houdini only reads that file at startup, so that Houdini could never connect. A second Houdini started normally connected within 12 seconds.
- **Cause 2 (a bug I fixed):** when a box was withheld (another window over the node, Start Here open) the guide replaced the reason with "Do this in the 3D view", Blender wording. It now says what is wrong ("Cannot reach ... yet", "Do this in Houdini", "Press Tab with the mouse over the network editor").
- **Cause 3 (a bug I fixed):** a full-screen click-through overlay (the one my own tool puts up) counted as a window covering Houdini, which withheld every box. Click-through overlays of other programs are now ignored.
- **Cause 4 (a bug I fixed):** the selected row of the Tab menu (white text on red) was not read, so no box. Each open menu is now read from its own image.
- **Result after the fixes, in the real session path:** step 1 "Found packfolder1" with a box on its tile; step 2 "Found Replace Method" with a box on its row; step 4 "Found Skeleton Blend" with a box on the Tab menu row. Step 3 (Tab) was not re-run in the session path: its outline was seen earlier.
- **Not tested by me:** the drawing of the box on screen by the app's overlay window (I ran the decision logic, not the Qt overlay). Your eyes on A6, A7 and B2 cover that.


**Layout warning:** GuideWire (and any other window) must not sit over Houdini's network editor or parameter pane. A box is withheld on purpose while a window covers it, and the step title now says so ("Another window covers this part of Houdini: move or close it."). Put Houdini on the left and the app on the right, or shrink Houdini so they do not overlap.
