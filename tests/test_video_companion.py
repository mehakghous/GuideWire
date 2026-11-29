"""The video in the browser, kept at the learner's step (app/video_companion.py): a local page only, reachable only with its secret, serving nothing else."""
import json
import time
import urllib.error
import urllib.request

import pytest

from app.video_companion import VideoCompanion


@pytest.fixture
def comp():
    c = VideoCompanion()
    c.start()
    yield c
    c._shutdown()


def get(url, data=None):
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.read().decode()


def test_the_page_is_served_at_the_secret_address_on_this_computer_only(comp):
    assert comp.url.startswith("http://127.0.0.1:") and comp.token in comp.url
    status, body = get(comp.url)
    assert status == 200 and "YT.Player" in body and "location.origin" in body
    host, port = comp._server.server_address
    assert host == "127.0.0.1"                                                  # never all interfaces


def test_without_the_secret_nothing_is_served(comp):
    base = comp.url.rsplit(comp.token, 1)[0]
    for path in ("", "state", "wrong/", "wrong/state", f"{comp.token}x/state", "../etc/passwd"):
        with pytest.raises(urllib.error.HTTPError) as e:
            get(base + path)
        assert e.value.code == 404
    with pytest.raises(urllib.error.HTTPError):
        get(comp.url + "other")                                                  # only the page, state and time exist


def test_the_page_is_told_where_to_be_and_jumps_again_on_every_step(comp):
    comp.set_video("abcdefghijk", 75.0)
    s1 = json.loads(get(comp.url + "state")[1])
    assert s1["video"] == "abcdefghijk" and s1["seek"] == 75.0 and s1["closed"] is False
    comp.seek(130.0)
    s2 = json.loads(get(comp.url + "state")[1])
    assert s2["seq"] > s1["seq"] and s2["seek"] == 130.0                         # a new number tells the page there is a new jump
    comp.seek(130.0)
    assert json.loads(get(comp.url + "state")[1])["seq"] > s2["seq"]             # the same step asked for again (the learner went back) still jumps
    comp.seek(None)
    assert json.loads(get(comp.url + "state")[1])["seek"] == 130.0


def test_the_page_reports_where_the_video_is_and_junk_is_ignored(comp):
    assert get(comp.url + "time", json.dumps({"t": 42.5}).encode())[0] == 200 and comp.reported_s == 42.5
    get(comp.url + "time", b"not json")
    get(comp.url + "time", json.dumps({"t": "abc"}).encode())
    assert comp.reported_s == 42.5


def test_stopping_tells_the_page_the_session_ended_then_stops_serving(comp):
    comp.stop()
    assert json.loads(get(comp.url + "state")[1])["closed"] is True
    time.sleep(2.4)
    assert comp.running is False


def test_each_companion_has_its_own_secret():
    assert VideoCompanion().token != VideoCompanion().token
