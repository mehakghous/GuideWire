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
