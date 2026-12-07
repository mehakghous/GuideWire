# Demo script: one tutorial per app, with chat and step questions

One block per app, about 3 minutes each. Same flow every time, so the demo video stays consistent:
**Home → Ask (general, no tutorial) → Review steps → Ask about a step → Start session (first steps only) → one AI question**.

Setup: `python scripts/demo_setup.py --reset`, `$env:GUIDEWIRE_DB = "C:\dev\GuideWire\local_data\demo.sqlite"`, `python -m app.ui.main_window`, sign in as `demo@guidewire.test` / `guidewire-demo-2026`.
Needs `GEMINI_API_KEY` in `.env` only for the "Use the AI model" questions. Everything else works offline.
For screenshots of the mini box and highlight: `$env:GUIDEWIRE_RECORDABLE = "1"` before launching (local edit, do not commit).

Step numbers below are the real `order` numbers in `demo/data/*.json`. Times are where the step starts in the video.

---

## 1. Maya: "How to Rig a Character in Maya, Quick Rig" (3:10, 16 steps, 5 groups)

**Ask with no tutorial chosen** (Ask screen, application *maya*)
1. `where do i start rigging in maya` → a staged plan from the knowledge base. Click **Save these N steps as a tutorial**, then **Back**.
2. `recommend a tutorial for rigging a leg in maya` → suggestions in the chat (needs YouTube key). Vague version: `rig something` → it asks which application.

**Ask about this tutorial** (About list: the Quick Rig tutorial)
3. `explain step 3` → Open the Quick Rig tool window: goal, how to do it, how to tell it worked, time 0:25. Its common mistake is shown.
4. `what does the instructor do in step 12` → generates the skeleton and HumanIK control rig from the guides (1:50).
5. `what is the difference between a skeleton and a control rig` → general answer, labelled as not from the tutorial.
6. Tick **Use the AI model**: `why does the tutorial re-bind the skin in step 15` → a real explanation, with the tutorial's steps as the source.
7. Ask something the video never shows: `how do I add facial blendshapes` → it should say it is not shown in this tutorial.

**Review steps**: click step 13 (bind skin, two common mistakes) and show **Part of: <group>**, "can GuideWire check this", the warnings. Try **Edit text**, **Move up/down**. Do not Save.

**Start session**: **Start** on steps 1 to 3 (Rigging menu set, Rigging shelf, Quick Rig window), **Done**, **Skip**, **Previous step**. Switch **Watch my screen** on with Maya open in front. Then **Ask about this tutorial** from inside the session.

---

## 2. Blender: "Basic Rigging, Simple Armature and Automatic Weights" (4:27, 18 steps, 8 groups)

**Ask with no tutorial chosen** (application *blender*)
1. `where do i start rigging in blender` → plan from the knowledge base; save it.
2. `what is automatic weights` (general answer, labelled).

**Ask about this tutorial**
3. `explain step 2` → Add a cylinder mesh object (0:36).
4. `what does the instructor do in step 16` → parents the mesh to the armature with automatic weights (2:44). Two common mistakes appear.
5. `explain step 9` → Add a single bone armature (1:39); one common mistake.
6. `why is the armature displayed in front` with **Use the AI model** ticked → answered from step 10.
7. `how do i add IK to this` → should say it is not covered here.

**Review steps**: step 16 (checkable, two mistakes). Step 1 explains why **Before you start** may offer deleting the default cube.

**Start session** (the best one for the highlight): steps 1 and 2 point at **Add > Mesh > Cylinder**, step 9 at **Add > Armature > Single Bone**. Do the action yourself, then **Done**.

---

## 3. Houdini: "Rigging in Houdini with APEX: 01, Simple FK" (6:37, 15 steps, 4 groups)

Houdini is the weakest app in your own measurements (about 33% recall), so keep this block short and stay on the first steps.

**Ask with no tutorial chosen** (application *houdini*)
1. `where do i start rigging in houdini` → plan from the knowledge base.
2. `what is APEX` (general answer, labelled).

**Ask about this tutorial**
3. `explain step 2` → Skeleton SOP and drawing joints (0:17); two common mistakes.
4. `what does the instructor do in step 4` → APEX AutoRig Component set to FK (1:00).
5. `explain step 12` → Attribute Wrangle for unique joint names (5:00); four common mistakes, the most of any step.
6. `why do the target patterns change in steps 13 and 14` with **Use the AI model** ticked.
7. `how do i do IK` → not in this video. Mention that the Simple IK video (02) is the next one.

**Review steps**: look at the groups (4 goals for 15 steps). **Start session**: steps 1 to 3 only.

---

## What each question shows

| Question type | Capability |
|---|---|
| `where do i start...` with no tutorial | Plan from the knowledge base, no AI, saved as a tutorial |
| `recommend a tutorial...` | Find tutorials, ranked, honest that GuideWire has not watched them |
| `explain step N` | Answer built only from that step: goal, how to, check, time |
| `what does the instructor do in step N` | Answered from the steps |
| General concept (`what is IK`) | Labelled general knowledge, not from the tutorial |
| AI model ticked + `why...` | Real explanation grounded in the tutorial |
| A thing the video never shows | Says it is not shown, no invented answer |

## Not checked

Written from the step files, not run in the app. The exact wording of answers and the group names will differ. Check each question once before recording, and re-record the AI-model ones if the answer is poor. Step numbers could shift if the demo tutorials are regenerated.
