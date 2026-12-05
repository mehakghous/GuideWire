"""The app's one door to Ayesha's ingestion code: text in, a step list (or a plain message) out.

This version is OFFLINE: it calls `ingestion.router.route`, which uses the catalog and the parsers and never calls a model or the network
(`api_calls` and `network_calls` stay 0). It understands written instructions (one per line), pasted timed transcripts (SRT/VTT/timed text)
and a hand-made step list in JSON, because `route` detects those forms itself.
A YouTube link needs the AI gateway (keys, `POST /v1/extract`); that connection is not made yet, so a link is answered with a clear message
and nothing is sent anywhere.
"""
from __future__ import annotations

from .problems import plain

import re
from dataclasses import dataclass, field

from ingestion.router import route
from shared.step_record import StepList

APPS = ("blender", "maya", "houdini")
_YOUTUBE = re.compile(r"https?://(?:www\.)?(?:youtube\.com|youtu\.be)/\S+", re.I)
YOUTUBE_MESSAGE = ("YouTube links need the AI gateway, which is not connected to the app yet. "
                   "For now paste the instructions (one per line) or a timed transcript.")


@dataclass
class PipelineResult:
    steps: StepList | None
    message: str = ""                                    # what to tell the user when there are no steps, or the main note when there are
    notes: list[str] = field(default_factory=list)       # assumptions, caveats and questions from the pipeline, in plain words
    route: str = ""
    api_calls: int = 0
    network_calls: int = 0
    needs_part: bool = False                             # the video is longer than one reading: the screen shows it so a part can be picked
    video_s: float | None = None


MAX_VIDEO_S = 25 * 60                                   # a longer video is refused: it would cost more and take too long for the app to wait


def parse_clock(text: str | None) -> float | None:
    """'12:30', '1:02:03' or '750' (seconds) -> seconds; blank -> None. Raises ValueError with a plain message."""
    t = (text or "").strip()
    if not t:
        return None
    try:
        parts = [float(x) for x in t.split(":")]
        if len(parts) > 3 or any(x < 0 for x in parts):
            raise ValueError
    except ValueError:
        raise ValueError(f"'{t}' is not a time: write it like 12:30 or 1:02:03.") from None
    sec = 0.0
    for x in parts:
        sec = sec * 60 + x
    return sec


def default_video_provider():
    """The real model for turning a video into steps: Gemini 3.6 Flash behind the cost guard (cache, ceilings, log). Raises RuntimeError with a plain message when no key is set."""
    from shared.paths import load_env

    from ingestion.budget import BudgetedProvider, BudgetExceeded, Ceilings, api_key_for
    from ingestion.providers.gemini import GeminiProvider
    load_env()
    try:
        return BudgetedProvider(GeminiProvider(api_key=api_key_for("default")), ceilings=Ceilings.from_env(max_usd_run=0.6), label="default")
    except BudgetExceeded as e:
        raise RuntimeError("The AI model is not set up on this computer: put GEMINI_API_KEY in the .env file.") from e


def _gateway_steps(gateway, url: str, vid: str, app: str, duration: float | None, title: str | None, say) -> PipelineResult:
    """The AI service reads the video (first pass, gap pass, label repair and grouping all run there): the same steps the local path gives, with no provider key on this computer."""
    from ingestion.providers.base import ProviderError, QuotaError
    say("The AI is watching the video. This takes about one to two minutes...")
    try:
        sl = gateway.extract(video_url=f"https://www.youtube.com/watch?v={vid}", app=app, duration_s=duration, title_hint=title)
    except QuotaError as e:
        return PipelineResult(None, plain(e, "read the video"))
    except ProviderError as e:
        return PipelineResult(None, plain(e, "read the video"))
    notes = [f"Drafted automatically by {sl.model_id} ({sl.prompt_version}) from the video; review the steps before you use them."]
    if not any(s.group_id for s in sl.steps):
        notes.append("The steps could not be grouped; they are shown one by one.")
    return PipelineResult(sl, f"{len(sl.steps)} steps found" + (f" in {len(sl.groups)} groups." if any(s.group_id for s in sl.steps) else "."), notes, "youtube_video", api_calls=1, network_calls=1)


def video_steps(url: str, app: str = "blender", *, provider_factory=None, fetch_meta=None, group: bool = True, split: bool = True, on_status=None,
                start_s: float | None = None, end_s: float | None = None, gateway=None) -> PipelineResult:
    """A YouTube link in, a step list out: read the video's title and length, have the model watch it (the prompt chosen by measurement for this application), then give the steps display groups.
    Never raises: every failure comes back as a plain message and no steps. `provider_factory` and `fetch_meta` are injected so tests need no network. With a `gateway` (ingestion.gateway_client.GatewayClient) the AI service reads the video and looks it up: no key is needed on this computer."""
    from ingestion.extract import GAP_PASS_APPS, ExtractionError, extract_from_video, extract_from_video_part, fill_gaps, recommended_video_prompt_version
    from ingestion.grouping import group_steps
    from ingestion.youtube.metadata import fetch_metadata, parse_video_id
    say = on_status or (lambda _m: None)
    if provider_factory is None and gateway is None:
        return PipelineResult(None, YOUTUBE_MESSAGE, route="youtube")
    if app not in APPS:
        return PipelineResult(None, f"Unknown application {app!r}: choose one of {', '.join(APPS)}.")
    m = _YOUTUBE.search(url or "")
    try:
        vid = parse_video_id(m.group(0) if m else url)
    except Exception:
        return PipelineResult(None, "That does not look like a YouTube link. Paste the full address of the video.")
    say("Looking up the video...")
    title, duration = None, None
    try:
        if gateway is not None and fetch_meta is None:
            from .remote import video_metadata
            fetch_meta = lambda v: video_metadata(gateway, v)      # noqa: E731
        md = (fetch_meta or fetch_metadata)(vid)
        if md.privacy_status != "public":
            return PipelineResult(None, f"The video is '{md.privacy_status}': GuideWire can only read public videos.")
        title, duration = md.title, md.duration_s
    except Exception:
        pass                                                # no YouTube key or no network: go on without the length (the steps still work, the cost estimate is rougher)
    if gateway is not None and (start_s is not None or end_s is not None):
        return PipelineResult(None, "Reading one part of a video is not available through the AI service yet. Leave From and To empty and use a video of up to "
                              f"{MAX_VIDEO_S // 60} minutes, or ask for this to be added.")
    if gateway is not None and duration and duration > MAX_VIDEO_S:
        return PipelineResult(None, f"That video is {duration / 60:.0f} minutes long. Through the AI service GuideWire reads videos up to {MAX_VIDEO_S // 60} minutes for now: choose a shorter one.")
    part = start_s is not None or end_s is not None
    a = float(start_s or 0.0)
    b = float(end_s) if end_s is not None else (float(duration) if duration else None)
    if part:
        if b is None:
            return PipelineResult(None, "GuideWire could not read this video's length, so fill in both From and To.")
        if duration:
            b = min(b, float(duration))
        if b - a < 30:
            return PipelineResult(None, "The part must be at least 30 seconds long: check From and To.")
        if b - a > MAX_VIDEO_S:
            return PipelineResult(None, f"That part is {(b - a) / 60:.0f} minutes long. GuideWire reads up to {MAX_VIDEO_S // 60} minutes at a time: make From and To closer together.")
    elif duration and duration > MAX_VIDEO_S:
        return PipelineResult(None, f"That video is {duration / 60:.0f} minutes long and GuideWire reads up to {MAX_VIDEO_S // 60} minutes at a time. Fill in From and To (for example 10:00 to 30:00) to read one part of it.", needs_part=True, video_s=float(duration))
    if gateway is not None:
        return _gateway_steps(gateway, url, vid, app, duration, title, say)
    try:
        provider = provider_factory()
    except RuntimeError as e:                               # the factory's own message ("the AI model is not set up on this computer ...") is written for the person who sets it up
        return PipelineResult(None, str(e))
    except Exception as e:
        return PipelineResult(None, plain(e, "start the AI model"))
    if hasattr(provider, "video_seconds"):
        provider.video_seconds = (b - a) if part else duration
    say("The AI is watching the video. This takes about one to two minutes...")
    try:
        version = recommended_video_prompt_version(app, True)
        if part:
            sl = extract_from_video_part(provider, vid, a, b, app=app, duration_s=duration, title_hint=title, prompt_version=version)
        else:
            sl = extract_from_video(provider, vid, app=app, duration_s=duration, title_hint=title, prompt_version=version)
        if app in GAP_PASS_APPS:
            say("Taking a second look at the parts of the video without steps...")
            sl = fill_gaps(provider, sl, vid, app=app, prompt_version=version, duration_s=duration, title_hint=title)      # never raises: a failed look keeps the first pass, with a warning
            from ingestion.label_repair import repair_labels
            if any("is not a parameter of" in f for s in sl.steps for f in s.flags):
                say("Checking the parameter names against Houdini...")
                repair_labels(provider, sl, vid, duration)                     # one look per step whose label Houdini does not have on that node; never raises
    except ExtractionError as e:
        plain(e, "read the video")  # logs the detail
        return PipelineResult(None, "The AI could not turn that video into valid steps. Try another video.")
    except Exception as e:                                   # quota, network, budget stop
        return PipelineResult(None, plain(e, "read the video"))
    if title and not sl.title:
        sl = sl.model_copy(update={"title": title})
    notes = ([f"Only {int(a) // 60}:{int(a) % 60:02d} to {int(b) // 60}:{int(b) % 60:02d} of the video was read."] if part else []) + [f"Drafted automatically by {sl.model_id} ({sl.prompt_version}) from the video; review the steps before you use them."]
    if split:
        from ingestion.split import split_steps
        sl = split_steps(sl)                                    # one step per how-to line, the original goal as the group label; no model call, no new words
    if group and not any(s.group_id for s in sl.steps):         # split already gave every step a display group (its original goal): a model call to regroup would only coarsen them again
        say("Grouping the steps...")
        try:
            sl = group_steps(sl, provider_factory())
        except Exception:
            pass
        if not any(s.group_id for s in sl.steps):               # group_steps never raises: on a failure it returns the steps unchanged with a warning
            notes.append("The steps could not be grouped; they are shown one by one.")
    return PipelineResult(sl, f"{len(sl.steps)} steps found" + (f" in {len(sl.groups)} groups." if any(s.group_id for s in sl.steps) else "."), notes, "youtube_video", api_calls=1, network_calls=1)


def request_steps(text: str, app: str = "blender", *, duration_s: float | None = None) -> PipelineResult:
    text = (text or "").strip()
    if not text:
        return PipelineResult(None, "Paste the tutorial steps first.")
    if app not in APPS:
        return PipelineResult(None, f"Unknown application {app!r}: choose one of {', '.join(APPS)}.")
    if _YOUTUBE.search(text):
        return PipelineResult(None, YOUTUBE_MESSAGE, route="youtube")
    try:
        b = route(text, app=app, duration_s=duration_s)
    except ValueError as e:                              # for example malformed JSON or an invalid step list
        plain(e, "read that input")  # logs the detail
        return PipelineResult(None, "That text could not be read as a list of steps. Check it and try again.")
    notes = [*b.assumptions, *b.caveats, *b.questions]
    if b.steps is not None and b.steps.steps:
        return PipelineResult(b.steps, f"{len(b.steps.steps)} steps found.", notes, b.route, b.api_calls, b.network_calls)
    reason = b.clarification or b.fallback_reason or next((e.text for e in b.explanations), "") or "No steps were found in that text."
    return PipelineResult(None, reason, notes, b.route, b.api_calls, b.network_calls)
