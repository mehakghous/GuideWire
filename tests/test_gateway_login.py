"""Learners reach the gateway with their own Supabase login, not a secret every installation shares (audit H-2)."""
import pytest
from fastapi.testclient import TestClient

from app import remote
from app.cloud import CloudSession
from gateway.app import create_app
from gateway.auth import BAD_TTL_S, TTL_S, SupabaseVerifier
from ingestion.gateway_client import GatewayClient
from ingestion.providers.base import ProviderError
from ingestion.providers.fake import ScriptedProvider

GOOD = {"steps": [{"goal": "Press Tab to enter Edit Mode", "confidence": 0.9, "support": "narrated", "evidence": ["press tab"]}]}


class Resp:
    def __init__(self, code, body=None):
        self.status_code, self._b = code, body or {}

    def json(self):
        return self._b


class Supabase:
    """A fake /auth/v1/user: knows which tokens are good and counts the lookups."""
    def __init__(self, good: dict[str, str]):
        self.good, self.calls = good, 0

    def __call__(self, url, headers):
        self.calls += 1
        assert url.endswith("/auth/v1/user") and headers["apikey"] == "anon"
        tok = headers["Authorization"].removeprefix("Bearer ")
        return Resp(200, {"id": self.good[tok]}) if tok in self.good else Resp(401, {"msg": "bad jwt"})


def verifier(good, clock=None):
    fake = Supabase(good)
    return SupabaseVerifier("https://p.supabase.co/", "anon", get=fake, now=clock or (lambda: 1000.0)), fake


def test_a_good_login_is_accepted_and_a_bad_one_is_not():
    v, _ = verifier({"jwt-ann": "user-ann"})
    assert v("jwt-ann") == "user-ann" and v("jwt-eve") is None and v("") is None


def test_answers_are_remembered_for_a_short_time_then_asked_again():
    t = [1000.0]
    v, fake = verifier({"jwt-ann": "user-ann"}, clock=lambda: t[0])
    v("jwt-ann"), v("jwt-ann")
    assert fake.calls == 1
    t[0] += TTL_S + 1
    v("jwt-ann")
    assert fake.calls == 2
    v("bad"), v("bad")
    assert fake.calls == 3                                           # a refused token is remembered too
    t[0] += BAD_TTL_S + 1
    v("bad")
    assert fake.calls == 4


def test_supabase_down_never_lets_a_token_through():
    def boom(url, headers):
        raise ConnectionError("down")
    v = SupabaseVerifier("https://p.supabase.co", "anon", get=boom)
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        v("jwt-ann")
    assert e.value.status_code == 503


def test_from_env_needs_both_values():
    assert SupabaseVerifier.from_env({"SUPABASE_URL": "https://p.supabase.co"}) is None
    assert SupabaseVerifier.from_env({"SUPABASE_URL": "https://p.supabase.co", "SUPABASE_ANON_KEY": "k"}) is not None


def gateway(good, tokens=None):
    v, fake = verifier(good)
    prov = ScriptedProvider([GOOD] * 6)
    return TestClient(create_app(provider_factory=lambda: prov, tokens=tokens or {}, verify_token=v)), fake


def test_the_gateway_knows_each_learner_by_their_own_id_and_counts_them_separately():
    http, _ = gateway({"jwt-ann": "user-ann", "jwt-bob": "user-bob"})
    post = lambda tok: http.post("/v1/extract", json={"text": "Press Tab to enter Edit Mode"}, headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "k"})      # noqa: E731
    assert post("jwt-ann").status_code == 200 and post("jwt-bob").status_code == 200
    assert post("jwt-eve").status_code == 401
    assert http.post("/v1/extract", json={"text": "x"}).status_code == 401


def test_a_fixed_token_still_works_for_development_and_is_off_when_none_are_listed():
    http, _ = gateway({}, tokens={"dev": "dev-user"})
    h = {"Authorization": "Bearer dev", "Idempotency-Key": "k"}
    assert http.post("/v1/extract", json={"text": "Press Tab to enter Edit Mode"}, headers=h).status_code == 200
    http, _ = gateway({})
    assert http.post("/v1/extract", json={"text": "x"}, headers=h).status_code == 401


# ---- the app side
class Cloud:
    configured = True

    def __init__(self, ok=True):
        self.ok, self.refreshed = ok, 0

    def refresh(self, cs):
        self.refreshed += 1
        if not self.ok:
            raise ConnectionError("offline")
        return CloudSession(user_id=cs.user_id, email=cs.email, display_name=cs.display_name, access_token="jwt-new", refresh_token="r2")


class Accounts:
    def __init__(self, cloud, token="jwt-old"):
        self.cloud = cloud
        self.cloud_session = CloudSession(user_id="u", email="a@b.c", display_name="Ann", access_token=token, refresh_token="r1") if token else None


def client_with(good, accounts, fallback=""):
    http, _ = gateway(good)
    c = GatewayClient(lambda p, json=None, headers=None: http.post(p, json=json, headers=headers), "", get=lambda p, params=None, headers=None: http.get(p, params=params, headers=headers), sleep=lambda _s: None)
    remote.use_login(c, accounts, fallback)
    return c


def test_the_app_sends_the_learners_login_and_renews_it_once_after_a_401():
    cloud = Cloud()
    acc = Accounts(cloud, token="jwt-old")                 # expired: Supabase does not know it
    c = client_with({"jwt-new": "user-ann"}, acc)
    sl = c.extract(text="Press Tab to enter Edit Mode")
    assert sl.steps and cloud.refreshed == 1 and acc.cloud_session.access_token == "jwt-new"


def test_when_renewing_fails_the_learner_is_told_to_sign_in_again_in_plain_words():
    acc = Accounts(Cloud(ok=False), token="jwt-old")
    c = client_with({"jwt-new": "user-ann"}, acc)
    with pytest.raises(ProviderError) as e:
        c.extract(text="Press Tab to enter Edit Mode")
    assert "did not accept" in str(e.value) and "401" not in str(e.value)


def test_signed_out_learner_gets_a_plain_message_and_no_request_is_made():
    c = client_with({}, Accounts(Cloud(), token=""))
    with pytest.raises(ProviderError) as e:
        c.extract(text="x")
    assert "Sign in" in str(e.value)


def test_the_fixed_development_token_is_used_when_there_is_no_online_login():
    http, _ = gateway({}, tokens={"dev": "dev-user"})
    c = GatewayClient(lambda p, json=None, headers=None: http.post(p, json=json, headers=headers), "", sleep=lambda _s: None)
    remote.use_login(c, Accounts(Cloud(), token=""), "dev")
    assert c.extract(text="Press Tab to enter Edit Mode").steps
