# The app talks to the AI gateway (audit H-2)

**What changed (2026-11-28).** With `GUIDEWIRE_GATEWAY_URL` set (and the learner signed in online), the app needs no provider key on the learner's computer:

| Feature | Before | With the gateway |
|---|---|---|
| Video link to steps | Gemini called from the app | `POST /v1/extract` (first pass, gap pass, label repair and grouping all run on the gateway) |
| Questions in Ask and in a session | Gemini called from the app | `POST /v1/answer` (`model=true`, with the tutorial and the current step) |
| Find a tutorial | YouTube API called from the app | `GET /v1/youtube/search` and the new `GET /v1/youtube/videos?ids=a,b` |
| "Is this video a good fit" (the model watches the first two minutes of the top three suggestions) | Gemini called from the app | new `POST /v1/fit` (one paid call per video, counted against the daily cap) |

With neither variable set, nothing changes: the app uses the keys in `.env` (development).

**Where the code is.** `ingestion/gateway_client.py` (the client: idempotency key per request, 503 retried, 429 never, plain messages for 401/502/no network), `app/remote.py` (the app adapters), `app/pipeline.py` (`video_steps(..., gateway=)`),
`app/ui/main_window.py` (`main()` chooses gateway or local keys), `gateway/app.py` (`read_video`, `/v1/youtube/videos`).

**Who is calling (no shared secret).** The app sends the learner's own Supabase access token. The gateway (`gateway/auth.py`) asks Supabase's `/auth/v1/user` who it belongs to, so Supabase checks the signature, the expiry and that the account still exists, and the gateway holds no signing secret: it needs only `SUPABASE_URL` and the public `SUPABASE_ANON_KEY`. Answers are remembered for 60 seconds (a refused token for 10), a learner signed out elsewhere loses access within a minute, and when Supabase cannot be reached the gateway answers 503 and lets nothing through. After a 401 the app renews the token once with the refresh token (`app/remote.py: use_login`). Usage caps and rate limits are counted per learner id. Learners with only an offline account get a plain message asking them to sign in online.

In production leave `GATEWAY_TOKENS` empty: that turns the fixed development tokens off. `GUIDEWIRE_GATEWAY_TOKEN` in the app is for development only.

**Not done yet (stated, not hidden).**
- Counters, tokens and idempotency are in the gateway's memory (one worker), as before.
