# Manual tests: the highlight that stopped coming back (2026-11-29)

Causes found and fixed: (1) a session paused because its window was hidden (leaving the page saves the place) was not resumed when the window was shown again, so the watching stayed off until the session was started again;
(2) a screen look that never returned (the reader hung) kept every later look waiting; (3) a screen reader that failed once was never tried again for the whole run.

Setup: Blender open, a Blender tutorial session started with "Watch my screen" on and the highlight showing for the current step.

1. **Minimize and restore.** Minimize GuideWire, wait ten seconds, restore it. The step is still the current one, the state is not "Paused", and the highlight comes back within two seconds with no restart.
2. **Switch to another page and back.** Press Back to Home, open History, Continue the same session. The highlight returns.
3. **Ask a question during a look.** Type a question and press Ask while the highlight is showing. The highlight keeps following Blender while the answer is being made and after.
4. **Move Blender and resize it.** The highlight follows the move and returns after a resize.
5. **A slow screen reader.** (Developer) make `VisionService.look` sleep 60 s once. After 20 seconds the next look starts; the highlight is not lost for the rest of the session.
6. **A failing start.** (Developer) make the vision service factory raise once. The label says screen guidance is not available; after 30 seconds it tries again and the highlight appears without restarting.

If the highlight is missing and none of this explains it, note the label text under the step (for example "Open Blender in front so GuideWire can see it") and the step number.
