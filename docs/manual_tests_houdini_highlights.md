# Manual tests: Houdini highlights, Part A (Connect Houdini and the session path)

Branch `ayesha/houdini-highlights-a`. Needs Houdini 22.0.466 (Apprentice is fine) and the GuideWire app on this computer. Plan: `docs/houdini_highlights_plan.md`.

## What Part A does
- **Connect Houdini** (a button on the session screen) writes one file, `Documents\houdini22.0\packages\guidewire.json`. Houdini reads it at startup and runs `vision/houdini_pkg/python3.13libs/pythonrc.py`, which starts GuideWire's read-only probe (127.0.0.1 only, random token). The probe writes `%LOCALAPPDATA%\GuideWire\probe.houdini.json`. Houdini's own settings are never edited. The same button reads **Disconnect Houdini** while the file is there and removes it.
- Blender keeps `probe.json`; Houdini and Maya write `probe.<app>.json`, so Blender and Houdini can run together.
- While Houdini is in front but the probe is not answering, the guide says why instead of the old "open it in front".
- A box is drawn only with evidence. If the label of a parameter cannot be read, there is **no outline of the whole parameter pane**: words only. If another window (the Houdini Console, Start Here) lies over a node, there is no box on top of that window.

## Results already seen on the development computer (4 Dec 2026, Houdini 22.0.466, 1366x728, 100% scale)
Run through the real vision service, with Houdini in front and nothing covering it. Capture: `runs/houdini_partA_live.png`.
- The probe started by itself from the package file, with no typed commands. The first read can take ~15 s while Houdini loads.
- Node `packfolder1`: box on the tile. Replace Method, Pack Output, Reload Names: a box on each row (about 14 px high, label to the pane's right edge). "Target Pattern" (not a label of Pack Folder): no box.
- A parameter of a node that is not selected: no box, "Select the ... node first".
- Tab in the network editor: the editor outlined, key named.
- With Houdini's Console window over the network editor, the node's box is withheld (unit-tested; the earlier live run drew it over the Console, which is what this fixes).
- **Not seen live:** the Start Here window being detected (it appeared once at the first start and not again). Unit-tested only.

## Set-up for the tests
1. Close Houdini. Start the app from the project folder (`venv\Scripts\python -m app`, or as you normally do).
2. Make sure `Documents\houdini22.0\packages\guidewire.json` does **not** exist, and `%LOCALAPPDATA%\GuideWire\probe.houdini.json` does not exist.
3. Have a Houdini tutorial in your list (any with `app = houdini`). For tests 5 to 8 have a scene with a Pack Folder node (`packfolder1`) in `/obj/geo1`, shown in the network editor, **and Houdini fully in front**.
4. Start a session on the tutorial. Leave "Watch my screen" on.

## Tests
| # | Do | Expect |
|---|---|---|
| 1 | Houdini closed. | The guide line says "Open Houdini in front so GuideWire can see it". No Connect button (the window is not there yet). |
| 2 | Start Houdini (not connected yet). Bring it to the front. | Guide line: "GuideWire cannot see inside Houdini yet. Press Connect Houdini, then start Houdini." A **Connect Houdini** button shows. No box anywhere. |
| 3 | Press **Connect Houdini**, answer **No** to the notice. | Nothing is written: `packages\guidewire.json` does not exist. The button stays. |
| 4 | Press it again, answer **Yes**. | The line says "GuideWire is set to connect when Houdini starts. Start (or restart) Houdini." (or "Houdini is still starting" if a probe file exists). The file `Documents\houdini22.0\packages\guidewire.json` exists. The button now reads **Disconnect Houdini**. |
| 5 | Close Houdini and start it again, typing nothing in it. Wait up to 30 seconds. | The connect line goes away and the step's normal hint shows. `probe.houdini.json` exists. Houdini's own preferences are as before (open `Documents\houdini22.0`: only the new `packages\guidewire.json` was added). |
| 6 | Step "select the Pack Folder node" with the node on screen. | A box on that node's tile only. Select the node: the step completes. |
| 7 | Step names a parameter of the selected node (for example Replace Method). Houdini in front. | A box on that row only. Zoom the Houdini UI or scroll so the row is out of the pane: no box, the guide says to scroll or open the folder; **never** an outline of the whole pane. |
| 8 | Select a different node than the step names. | No box on a parameter; "Select the <node> node first". |
| 9 | Step "press Tab in the network editor". | The network editor is outlined and the key is named in words. |
| 10 | Drag another window (for example File Explorer) over the node's tile in Houdini, with the step still "select the node". | No box (words say another window covers it). Move the window away: the box returns within a second or two. |
| 11 | Open Houdini's Console window over the network editor (Windows menu > Houdini Console) or let it open itself. | The same as 10 for nodes under it. |
| 12 | Start Houdini fresh so the **Start Here** window shows (a new preferences folder, or "Show this window on startup" on). | While it is open: no box for node, parameter or Tab; the guide says "Close the Houdini Start Here window first". Close it: boxes work. If it does not show on your computer, write "not reproducible" and skip. |
| 13 | Open Blender with its add-on and Houdini at the same time. | Both sessions highlight. Two files exist: `probe.json` and `probe.houdini.json`. Closing one does not break the other. |
| 14 | If you have your own `pythonrc.py`, `123.py` or `456.py` in `Documents\houdini22.0` (`python3.13libs` or `scripts`), start Houdini. | Yours still run (GuideWire adds its own `pythonrc.py` beside them; it does not replace them). |
| 15 | In the session press **Disconnect Houdini**, answer Yes. Restart Houdini. | `packages\guidewire.json` is gone; no `probe.houdini.json` after the restart; the session offers **Connect Houdini** again. |
| 16 | While Houdini is busy (a heavy cook or a menu open), the guide may read nothing for a moment. | It says "Houdini is still starting" or keeps the last state; it never shows a wrong box. Houdini's Console does not fill with errors (a reader that gives up early is now ignored). |

## Known not done in Part A
- Python 3.13 only (`python3.13libs`): another Houdini version needs its own folder.
- The installed app (PyInstaller) path for `GUIDEWIRE_ROOT` is not handled yet.
- The Start Here check is a window-title check, seen once and unit-tested; not repeated live.
- Menus, shelf, the Tab menu's entries, other display scaling and a second monitor are Parts B and C.
