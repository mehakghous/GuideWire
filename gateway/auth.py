"""Who is calling the gateway: the learner's own Supabase login instead of a secret every installation shares (product audit H-2).

The app sends the access token Supabase gave the learner at sign-in. The gateway asks Supabase's own `/auth/v1/user` who the token belongs to: Supabase checks the signature, the expiry and that the account still exists,
so a deleted or signed-out account stops working at once and the gateway holds no signing secret. Only the project URL and the public anon key are needed here. Answers are remembered for a short time so
a burst of requests is one lookup.
"""
from __future__ import annotations

import hashlib
import os
import time
from typing import Callable

import httpx
from fastapi import HTTPException

TTL_S = 60.0                  # how long a good answer is trusted: a signed-out learner loses access within this time
BAD_TTL_S = 10.0              # a refused token is remembered too, so a flood of bad tokens is not a flood of lookups
MAX_CACHE = 2000


class SupabaseVerifier:
    """`verifier(token)` -> the learner's user id, or None when Supabase does not accept the token. Raises HTTPException 503 when Supabase cannot be asked (never lets an unverified token through)."""

    def __init__(self, url: str, anon_key: str, *, get: Callable | None = None, now: Callable[[], float] = time.time):
        self._url, self._key, self._now = url.rstrip("/"), anon_key, now
        self._get = get or (lambda u, headers: httpx.get(u, headers=headers, timeout=5.0))
        self._seen: dict[str, tuple[float, str | None]] = {}                 # sha256(token) -> (when, user id or None): the token itself is never kept

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "SupabaseVerifier | None":
        env = os.environ if env is None else env
        url, key = (env.get("SUPABASE_URL") or "").strip(), (env.get("SUPABASE_ANON_KEY") or "").strip()
        return cls(url, key) if url and key else None

    def __call__(self, token: str) -> str | None:
        if not token or len(token) > 4096:
            return None
        h, t = hashlib.sha256(token.encode()).hexdigest(), self._now()
        hit = self._seen.get(h)
        if hit and t - hit[0] < (TTL_S if hit[1] else BAD_TTL_S):
            return hit[1]
        try:
            r = self._get(f"{self._url}/auth/v1/user", {"apikey": self._key, "Authorization": f"Bearer {token}"})
        except Exception as e:
            raise HTTPException(503, "sign-in service unavailable, retry shortly") from e
        if r.status_code in (401, 403):
            uid = None
        elif r.status_code == 200:
            uid = str(r.json().get("id") or "") or None
        else:
            raise HTTPException(503, "sign-in service unavailable, retry shortly")
        if len(self._seen) >= MAX_CACHE:
            self._seen = {k: v for k, v in self._seen.items() if t - v[0] < TTL_S}
            if len(self._seen) >= MAX_CACHE:
                self._seen.clear()
        self._seen[h] = (t, uid)
        return uid
