"""What the learner is told when something fails (product audit I-5): one plain sentence that says what did not work and what to do, never an exception class name or a library's message.
The detail goes to the log (`guidewire.problems`), where whoever supports GuideWire can read it."""
from __future__ import annotations

import logging
import os
import socket

log = logging.getLogger("guidewire.problems")

QUOTA = "You have used today's share of AI help. It comes back tomorrow; meanwhile the written steps and the built-in answers still work."
OFFLINE = "GuideWire could not reach the internet. Check your connection and try again."


def kind(e: BaseException | None) -> str:
    """'quota', 'offline', 'service' (a message GuideWire's own service wrote for the learner) or 'other'."""
    if e is None:
        return "other"
    from ingestion.budget import BudgetExceeded
    from ingestion.providers.base import ProviderError, QuotaError
    if isinstance(e, (QuotaError, BudgetExceeded)):
        return "quota"
    if getattr(e, "plain", False) and isinstance(e, ProviderError):
        return "service"
    if isinstance(e, (ConnectionError, TimeoutError, socket.gaierror)):
        return "offline"
    try:
        import httpx
        if isinstance(e, httpx.TransportError):
            return "offline"
    except ImportError:                                                 # pragma: no cover
        pass
    text = str(e).lower()
    if "quota" in text or "ratelimit" in text or "rate limit" in text:
        return "quota"
    return "other"


def plain(e: BaseException | None, doing: str = "do that") -> str:
    """One sentence for the learner. `doing` finishes "Something went wrong while trying to ...": "search for tutorials", "read the video"."""
    if e is not None:
        log.warning("failed while trying to %s: %s: %s", doing, type(e).__name__, str(e)[:300])
        if log.isEnabledFor(logging.DEBUG):                                  # the full traceback only when someone asks for it (set GUIDEWIRE_LOG=DEBUG)
            log.debug("traceback for the failure above", exc_info=e)
    k = kind(e)
    if k == "quota":
        return QUOTA
    if k == "offline":
        return OFFLINE
    if k == "service":
        return str(e)
    return f"Something went wrong while trying to {doing}. Try again in a moment."


def configure_logging() -> None:
    """Failures are logged as one line each; GUIDEWIRE_LOG=DEBUG adds the full tracebacks."""
    logging.basicConfig(level=os.environ.get("GUIDEWIRE_LOG", "WARNING").upper(), format="%(levelname)s %(name)s: %(message)s")
