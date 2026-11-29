# Manual tests: a tutorial keeps its video link (2026-11-29)

Bug: a video pasted into New tutorial was turned into steps, but the tutorial was saved WITHOUT the link, so its session could not show or open the video. Fixed: the link travels with the steps to the review screen and is saved.

1. New tutorial, paste a YouTube link, Create steps, Save on the review screen. Open that tutorial from Home and press Start: the "Watch this step in the video" button is there and opens the right video at the step's time.
2. Open the saved tutorial in the review screen (Edit), change a step's text, Save: the video link is still there afterwards (open the session: the button is still there).
3. A tutorial made from pasted text has no link, as before.

Tutorials saved BEFORE this fix have no link stored (it was never kept): open them in a session and use "Add the video link" in the video tile (session video PR), or paste the link into New tutorial again.
