# Manual tests: plain error messages (audit I-5)

Rule: whatever goes wrong, the learner reads one plain sentence that says what did not work and what to do. Never `TypeError`, `ReadTimeout`, `ConnectionError`, a status code, a file path or a key name. The detail goes to the log (`guidewire.problems`, shown on the console).

1. **No internet, Ask.** Turn Wi-Fi off, ask a question that needs the AI model. Expect "GuideWire could not reach the internet. Check your connection and try again." or the answer from the rules with the same sentence in brackets.
2. **No internet, Find a tutorial.** Same, on the Find screen. Expect "...could not reach the YouTube search just now, so only GuideWire's small built-in list was searched...". No `OSError` or other class name.
3. **No internet, video link.** New tutorial, paste a video link. Expect the internet sentence (or the gateway one: "The GuideWire service could not be reached...").
4. **Daily limit.** Use up the daily AI share (or set `GW_MAX_USD_DAY` very low), then ask. Expect "You have used today's share of AI help. It comes back tomorrow; meanwhile the written steps and the built-in answers still work."
5. **A broken step list pasted.** New tutorial, paste `{"steps": [` and press the button. Expect "That text could not be read as a list of steps. Check it and try again." with no JSON error text.
6. **An unexpected failure.** (Developer) make `Asker.ask` raise `KeyError("x")`. Expect "Something went wrong while trying to answer that. Try again in a moment." and the details in the console log.
7. **Screen guidance without the OCR packages.** Uninstall `winrt-Windows.Media.Ocr` and start a session with Watch my screen on. Expect "Screen reading needs the Windows OCR packages..." or the generic "Screen guidance is not available on this computer. Follow the steps by hand...", no package names from Python.
8. **Sync.** Block the sync with a wrong Supabase key. Expect the sync message to say it could not sync, never `SyncError`/HTTP codes.
9. **Look everywhere once.** While doing 1-8 read every red or grey message: none may contain a word ending in `Error` or `Exception`, a number like 401 or 503, or `Traceback`.
