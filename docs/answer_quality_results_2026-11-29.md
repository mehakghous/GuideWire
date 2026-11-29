# Answers inside a session: what was asked and what came back (2026-11-29)

Method: `scripts/session_question_eval.py` on the saved tutorial "How to Rig a Leg with Inverse Kinematics in Blender" (36 steps, a video made with the extraction), asking 14 kinds of question the way the session screen does (a StepPosition on the step, model on or off). Steps asked on: 25 (set bone Roll to 90), 19 (IK constraint), 29 (parent foot bone). Judged by reading each answer against the step's own content. One tutorial, three steps, read by one person: this finds failure kinds, it is not a score.

## Before (step 25, model on)

| Question | Answer | Problem |
|---|---|---|
| why do I need to do this? | "setting the bone roll to 90 degrees aligns the local rotation axes ... so the knee bends correctly ... I also checked 3 parts of the video ... not shown" | its own reason stated as fact, before admitting the tutorial gives none |
| is there another way? | "press Ctrl+R to roll them interactively ... Alt+R to clear the roll ... Viewport Overlays" | several keys from memory, one of them wrong |
| is there a shortcut? | "press N ... then click the Item tab to find ... Roll" | the Roll field is on the Bone tab, not Item |
| nothing happened | "... you are using Blender version 4.0 as shown in the tutorial" | invented version |
| will this work in an older version? | "The tutorial shows Blender version 3.x" | invented version |
| what does he say here? | the how-to steps, not what he says | no quote |

## Before (step 25, model off: the rules route)

| Question | Answer |
|---|---|
| how do I do this step? | "I do not have a procedure in progress or a view of your screen. Paste the steps you are following..." (in the middle of a session) |
| what does he say at this point? | "Which Blender operation do you mean? I can answer about: switch between Object and Edit Mode, ..." |
| how do I know it worked? | the same "Which Blender operation do you mean?" |
| I'm lost | the same "I do not have a procedure in progress..." |
| is there another way? | "No alternative is documented for this step in my sources; I will not invent one." |
| is there a shortcut? | "No keyboard shortcut is documented for this step in my sources." |
| why do I need this? | "The source does not say why this step is needed, and it is not an operation I can look up, so I will not guess." |

## After (model on)

| Step | Question | Answer |
|---|---|---|
| 25 | why | "The tutorial does not say why. In general, setting the bone roll correctly aligns the local axes of the bones so that the inverse kinematics solver and pole target bend the knee in the correct direction. I also checked 3 parts of the video ... not shown in any of them." |
| 25 | another way | "The tutorial shows one way: selecting the thigh and shin bones in Edit Mode and setting Roll to 90 in the Sidebar / Bone properties panel under Transform. In general, you can also roll bones using the shortcut Ctrl+R in Edit Mode ..." |
| 25 | nothing happened | names what the step needs and what you should see ("the local X axis arrow points straight forward toward the pole target"), then asks "What does your screen show right now?" |
| 25 | what does he say | `The instructor says: "In edit mode, select the bone and then under roll... type in 90."` |
| 25 | how do I know it worked | "...when the local X axis arrow points straight forward toward the pole target." |
| 25 | I'm lost | "You are on step 25 of 36, which asks you to set the bone Roll to 90 degrees ... The next step is to switch to Pose Mode to verify bone orientation." |
| 25 | older version? | "The tutorial does not cover this. The tutorial appears to be for Blender 4.x. Menus and tool names can differ ..." |
| 19 | why | "The tutorial does not say why. In general, adding an Inverse Kinematics constraint lets you control the entire leg chain by moving just the ankle controller bone ..." |
| 19 | another way | "The tutorial shows one way: ... In general, you can also add an IK constraint from the Bone Constraint Properties panel by clicking Add Bone Constraint and choosing IK." |
| 19 | what does he say | `"select this bone, hold Shift, select this bone, then press Shift I and then to active bone."` |
| 29 | nothing happened | (after a prompt fix) the step's how-to, what you should see, and "tell me what your screen shows"; no stray "does not say why" |
| 29 | what does he say | `"select this bone, Control or Command P, parent and keep offset."` |

## After (model off, step 25)

| Question | Answer |
|---|---|
| why | "The tutorial does not say why it does "Set bone Roll to 90 degrees ...". Right before it you did: Switch to Edit Mode to align bone roll. Turn on the AI model in Privacy for a general explanation, or watch the video at this step. It starts at 03:39 in the video." |
| how | "To set bone Roll to 90 degrees for leg bones in Edit Mode: 1. Select the thigh and shin bones in Edit Mode. 2. In Sidebar / Bone properties panel under Transform, set Roll to 90." |
| what does he say | `At 03:39 he says: "In edit mode, select the bone and then under roll... type in 90."` |
| how do I know it worked | "You should see: Verify local X axis arrow points straight forward toward pole target." |
| another way | "The tutorial shows one way: Select the thigh and shin bones in Edit Mode. Turn on the AI model in Privacy to ask for other ways." |
| shortcut | "The tutorial does not mention a keyboard shortcut for this step. Turn on the AI model in Privacy to ask about shortcuts." |
| I'm lost | "You are on step 25 of 36: ... After that comes: Switch to Pose Mode to verify bone orientation. Press Done when you have finished it." |
| undo / a word's meaning / version / nothing happened | left to the rules route or the model (kept on purpose: they are not about the step's own content) |

## What a fix found along the way

- "why" answers began with the missing-reason sentence even for unrelated questions (step 29, "nothing happened" and "what does he say"). The prompt rule now says to mention a missing part only when the learner asked about it.
- A question like "how do I undo this?" and "what does that word mean?" matched the "how"/"what" kinds. They are now excluded and go to the rules route or the model.
- In the first no-model run the existing test suite had pinned the old robotic wording in `tests/test_demo_kit.py`; updated.

## Still weak

- The model's "what does he say" answers quote the video but do not give the time; the no-model answer does.
- "In general, you can also press Ctrl+R" (step 25) is labelled as general knowledge but was not checked against the Blender manual.
- When the step does not contain the answer, the video re-check adds "I also checked 3 parts of the video ... not shown in any of them": honest, but long.
- "term" questions ("what does that word mean?") without the model still get the rules route's step line, not a definition.
- Only the leg-IK tutorial was asked; Maya and Houdini tutorials were not.
