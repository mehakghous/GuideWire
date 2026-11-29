# Manual tests: the video in a session (audit V-1, V-2)

Setup: open a tutorial made from a YouTube video (History, or turn a video link into steps), then press Start.

**Times (V-2)**
1. The step's detail starts with "In the video: 02:14-02:31" for a step with a stored time, and the video button says "Watch this step in the video (02:14-02:31)".
2. Press the button: the browser opens the video at that second (`&t=134s` in the address).
3. Move to a step that has no time (or whose time was flagged as overlapping): no "In the video" line, the button says "Open the video (this step has no reliable time in it)", and it opens the video from the start. No time is invented.
4. Click another step in the "All steps" list without moving: the button now names that step's time and opens the video there.

**Embedded player (V-1)** (needs `pip install -r requirements.txt` so PyQt6-WebEngine is present)
5. The first time a session opens, wait a few seconds: a "The video" tile appears under the question box and the video plays inside GuideWire. If Qt WebEngine cannot run on this computer, nothing appears and step 2's browser button is the way to watch (no crash, no error text).
6. Press Done: the video jumps to the new step's start. Click another step in the list: it jumps there. A step with no reliable time leaves the video where it is.
7. Press Back (leave the session): the video's sound stops at once. Open the session again: the video is back at the current step.
8. Make the window narrow: the video tile sits at the bottom, below the steps list, with no sideways scrolling.
9. Watch for 30 minutes while following the steps: no crash.

Not done yet: highlighting the current step while the video plays on its own (the player's clock is not read), and trying the player on other computers (the audit's three-machine check).

## When the embedded player cannot run (the video in your browser, kept at your step)

On a computer where Qt WebEngine stops the program (the probe says so), the "The video" tile is a card instead of a player. Its button now opens the video in your normal browser on a page GuideWire controls.

10. Press "Open the video beside GuideWire (it follows your step)". Your browser opens a tab titled "GuideWire video" at an address starting `http://127.0.0.1:` and the video is cued at the current step's time (press play yourself: browsers do not let a page start sound).
11. Put the browser window beside Blender. Press Done in GuideWire: within a second the video jumps to the new step's time. Click another step in the list (without moving): the video jumps there. A step with no reliable time leaves it where it is.
12. Leave the session (Back): the tab shows "The GuideWire session has ended. You can close this tab." and the address stops working a moment later.
13. Copy the address into another computer's browser or change one character of the secret part: nothing loads (it answers only this computer, and only with the exact address).
