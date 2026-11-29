# Manual tests: questions inside a session (audit S-9 / A-1)

Setup: open a tutorial from History (one with at least 5 steps), press Start, finish steps 1 to 3 with Done so you are on step 4. If the AI model is allowed in Privacy, also run the model checks.

1. **About this step.** In "Ask about this step" type `why do I need this?` and press Ask. Expect an answer about step 4 (its goal or reason), not a general explanation of the software and not about step 1.
2. **Knows what came before.** Type `what did I just do?`. Expect a reference to step 3 (or an honest "I cannot tell"), never to a step you have not reached.
3. **A question never moves you.** Type `done`, then `skip`, then `next`, then `go to step 6`. Expect each time: "Questions do not move you through the tutorial. Use the Done, Skip and Previous step buttons...". The progress line, the highlighted step and the step shown do not change.
4. **Follows you back.** Click Previous step to go to step 3, ask `why do I need this?` again. Expect the answer to be about step 3 now.
5. **A general question still works.** Type `what is edit mode?`. Expect a general answer, marked as not from the tutorial.
6. **Screen note (needs the Blender add-on or screen watching).** With "Watch my screen" on and nothing selected in Blender, ask `why is nothing highlighted?`. With the model on, the answer can refer to what GuideWire saw on the screen.
7. **Leaving the screen.** Press Ask with an empty box: nothing happens. Ask with AI off in Privacy: you get the answer from the built-in rules, no error text.

Not covered yet: the question box in the small floating guide (it stays in the session screen).

## Answer quality (2026-11-29)

Ask each of these on a step of a tutorial made from a video, once with the AI model allowed (Privacy) and once with it off:

| Ask | Expected with the model | Expected with the model off |
|---|---|---|
| `why do I need to do this?` | If the tutorial gives no reason: first sentence "The tutorial does not say why.", then a second sentence beginning "In general," | "The tutorial does not say why it does ..." plus the step before it and what you can do (turn on the model, watch the video, the time) |
| `what does he say at this point in the video?` | A quote from the video's own words for this step | "At 03:39 he says: ..." or, with no quote, "I only have the notes GuideWire made from the video..." |
| `how do I do this step?` | The step's own how-to | The step's how-to, numbered |
| `how do I know it worked?` | The step's "how you can tell it worked" | The same, or "The tutorial does not say what you should see" |
| `is there another way?` / `is there a shortcut?` | "The tutorial shows one way: ..." and at most one well-known alternative marked "In general," | "The tutorial shows one way ..." / "does not mention a keyboard shortcut ..." |
| `I'm lost` | "You are on step N of M, which asks you to ...; the next step is ..." | The same with the how-to and "Press Done when ..." |
| `will this work in an older version?` | No version number written from memory; "appears to be" only if the tutorial gives one | the rules ask which version you use |

None of the answers may contain: "documented", "my sources", "I will not invent", a version number you did not give, or "The tutorial does not say why" in an answer to a question that was not about why.

Developer check against a saved tutorial (paid with `--model`):
`python scripts/session_question_eval.py --db local_data/tester_copy.sqlite --tutorial 2 --steps 25,19,29 [--model]`
