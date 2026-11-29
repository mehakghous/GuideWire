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

## A tutorial saved without its video link (made before 2026-11-29)

14. Open such a tutorial (for example one made with New tutorial earlier) and press Start. The video tile under the step says "This tutorial was saved without its video link..." and shows a box "Paste the YouTube link of this tutorial".
15. Paste something that is not a YouTube link and press "Add the video link": the tile says it does not look like a YouTube link, nothing is saved.
16. Paste the real link and press the button: the box disappears, the video appears in the tile, and "Watch this step in the video" shows. Leave the session and open it again: the link is still there.
