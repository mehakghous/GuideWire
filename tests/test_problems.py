"""What the learner sees when something fails (audit I-5): a plain sentence, never a class name, and the detail goes to the log."""
import logging

import httpx

from app.problems import OFFLINE, QUOTA, kind, plain
from ingestion.budget import BudgetExceeded
from ingestion.providers.base import ProviderError, QuotaError, ServiceError


def test_kinds():
    assert kind(QuotaError("429")) == "quota" and kind(BudgetExceeded("cap")) == "quota"
    assert kind(ConnectionError("x")) == "offline" and kind(httpx.ConnectError("x")) == "offline" and kind(TimeoutError()) == "offline"
    assert kind(ServiceError("Try later.")) == "service" and kind(ProviderError("HTTP 500")) == "other" and kind(None) == "other"


def test_plain_sentences_hide_the_technical_text():
    assert plain(QuotaError("daily cap"), "x") == QUOTA and plain(ConnectionError("getaddrinfo failed"), "x") == OFFLINE
    assert plain(ServiceError("The service is busy."), "x") == "The service is busy."
    out = plain(KeyError("secret_key"), "read the video")
    assert out == "Something went wrong while trying to read the video. Try again in a moment." and "KeyError" not in out and "secret_key" not in out


def test_the_detail_goes_to_the_log(caplog):
    with caplog.at_level(logging.WARNING, logger="guidewire.problems"):
        plain(ValueError("the detail"), "read the video")
    assert "ValueError" in caplog.text and "the detail" in caplog.text
