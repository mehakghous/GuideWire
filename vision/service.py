"""The single entry point the app calls for vision. Observes only: it never sends input.

    svc = VisionService("Blender")
    guidance = svc.ground("File > Import > Wavefront (.obj)")   # where to point, in screen pixels
    observed = svc.observe()                                     # state for ingestion.evaluator

`ground` returns a `shared.grounding.GroundingResult` (the app draws only when status is "ok").
`observe` returns the dict `ingestion.evaluator` reads; keys that cannot be read are absent, which
the evaluator treats as unverifiable rather than wrong. When the Blender probe add-on is running
its exact values override what OCR read from the screen.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from shared.grounding import CaptureGeometry, GroundingResult, Rect, to_screen
from vision.locate import Located

if TYPE_CHECKING:
    from vision.uimodel import FrameMapper, UiModel


@dataclass(frozen=True)
class Guidance:
    grounding: GroundingResult          # screen point to point at (centre of the element)
    rect: Rect | None = None            # screen rect of the element, for a highlight
    complete: bool = False              # True when the last part of the path is the one found
    ambiguous: bool = False             # several equally good matches: ask instead of guessing
    matched: str = ""                   # the path part that was found
    observed: dict[str, Any] = field(default_factory=dict)


def ground_located(geometry: CaptureGeometry, window: Rect, found: Located | None) -> Guidance:
    """Turn a located element (frame pixels) into screen coordinates. Pure."""
    if found is None:
        return Guidance(to_screen(geometry, None, None, target=window))
    r = found.rect
    result = to_screen(geometry, r.x + r.w / 2, r.y + r.h / 2, target=window)
    if result.status != "ok":
        return Guidance(result)
    m = geometry.monitor
    sx, sy = m.w / geometry.image_w, m.h / geometry.image_h
    rect = Rect(round(m.x + r.x * sx), round(m.y + r.y * sy), round(r.w * sx), round(r.h * sy))
    return Guidance(result, rect, found.complete, found.alternatives > 0, found.matched)


def find_target(words, pixels, ui_element: str, mode_hint: str | None = None, toolbar: bool = True) -> Located | None:
    """Text first (menus, panels); icon-only toolbar tools by name when the text search fails."""
    from vision.locate import locate, parse_path
    from vision.regions import default_layout, detect_layout
    from vision.toolbar import find_cells, locate_tool, modes_matching
    found = locate(words, ui_element)
    if found is not None and found.complete or not toolbar:
        return found
    layout = detect_layout(pixels)
    viewport = (layout if layout.confidence >= 0.5 else default_layout(pixels.shape[1], pixels.shape[0])).get("viewport")
    if viewport is None:
        return found
    cells = find_cells(pixels, viewport)
    path = parse_path(ui_element)
    for mode in modes_matching(cells, mode_hint):
        rect = locate_tool(cells, mode, path[-1]) if path else None
        if rect is not None:
            return Located(rect, path[-1], len(path) - 1, len(path), 1.0)
    return found


SETTLE_SECONDS = 1.2        # Blender animates a toolbar scroll for about a second; cell positions are not trusted until the interface has been unchanged this long


class VisionService:
    """One capture and one OCR pass are shared by `ground` and `observe`: `SceneReader` (vision/scene.py) decides on every call whether the pixels changed, and reads only what did."""

    def __init__(self, title: str | None = None, use_probe: bool = True, app: str = "blender") -> None:
        from vision.apps import profile
        from vision.scene import SceneReader
        self.profile = profile(app)
        self.title = title or self.profile.title
        self.use_probe = use_probe
        self._reader = SceneReader(self._read_text, self._detect_layout)
        self.ui: UiModel | None = None            # vision.uimodel.UiModel from the add-on at the last look, or None (no add-on, an older one, or the snapshot is for another window size)
        self._probe: dict | None = None                           # the add-on's state read for the current look
        self._ui_seen: tuple[Any, float] = (None, 0.0)            # (interface revision at the last look, when it last changed)
        self._above: list = []
        self._popups: list = []
        self.mapper: FrameMapper | None = None        # vision.uimodel.FrameMapper for that look; None whenever `ui` cannot be trusted for the captured frame

    @staticmethod
    def _read_text(pixels, scale):
        from vision import ocr
        return ocr.read_text(pixels, scale)

    def _detect_layout(self, pixels):
        """The areas of the window: from what Blender reported when it can be trusted for this very frame, else guessed from pixel gaps (which failed on a plain default frame in a live check)."""
        from vision.regions import default_layout, detect_layout
        from vision.scene import layout_from_model
        if self.ui is not None and self.mapper is not None:
            return layout_from_model(self.ui, self.mapper, pixels.shape[1], pixels.shape[0])
        layout = detect_layout(pixels)
        return layout if layout.confidence >= 0.5 else default_layout(pixels.shape[1], pixels.shape[0])

    def _frame(self):
        from vision import winplatform
        from vision.capture import grab, mask_occluders
        winplatform.enable_dpi_awareness()
        win = None
        if self.use_probe:                                   # with two Blenders open, the one running the add-on is the one to read
            from vision.probe_client import probe_info
            info = probe_info(self.profile.key)
            if info and isinstance(info.get("pid"), int):
                win = winplatform.find_window_cached(self.title, self.profile.exe, info["pid"])
        win = win or winplatform.find_window_cached(self.title, self.profile.exe)
        if win is None:
            return None, None
        frame = grab(win.rect)
        above = winplatform.windows_above(win.hwnd)
        self._popups = self._houdini_popups(win) if self.profile.key == "houdini" else []
        shown = [(p.x, p.y, p.w, p.h) for p in self._popups]
        above = [r for r in above if (r.x, r.y, r.w, r.h) not in shown]       # a Houdini menu is part of Houdini: its words are read, not blanked
        self._above = above                                  # windows over the application: a rectangle the probe reports under one of them is not shown
        pixels = mask_occluders(frame.pixels, win.rect, above)
        return win, (frame, pixels)

    def _read_ui(self, win, frame, pixels, properties=None, attributes=None, keys=None) -> None:
        """Read the add-on ONCE for this look (`self._probe`, with the paths and keys the step asked for) and build the interface model from it: `self.ui`, and `self.mapper` only when the snapshot and the capture
        describe the same window (same size, client area inside the frame)."""
        self.ui = self.mapper = None
        self._probe = None
        if not self.use_probe:
            return
        from vision import uimodel, winplatform
        from vision.probe_client import read_probe
        self._probe = read_probe(timeout=1.0 if self.profile.key == "maya" else 0.5, properties=properties, attributes=attributes, app=self.profile.key, keys=keys)      # Maya reads every panel on its main thread: up to ~0.4 s
        if not getattr(frame, "region", None):
            return
        model = uimodel.parse(self._probe)
        if model is None:
            return
        client = winplatform.client_rect(win.hwnd)
        mapper = None if client is None else uimodel.mapper_for(model, client, frame.region, pixels.shape[1], pixels.shape[0])
        self.ui, self.mapper = (model, mapper) if mapper is not None and mapper.valid else (None, None)

    def _scene(self, properties=None, attributes=None, keys=None):
        """(window, frame, pixels, words, layout) for the screen as it is now; only what changed since the last call is read. (None, ...) when the window is not visible."""
        win, grabbed = self._frame()
        if win is None:
            self._reader.reset()
            self.ui = self.mapper = None
            return None, None, None, [], None
        frame, pixels = grabbed
        self._read_ui(win, frame, pixels, properties, attributes, keys)
        busy = []
        if self.mapper is not None:                          # the 3D viewport redraws while the learner orbits or drags: that is not text
            viewport = self.ui.region("VIEW_3D", "WINDOW")
            if viewport is not None:
                busy.append(self.mapper.to_frame(viewport.rect))
        scene = self._reader.read(pixels, win.rect, busy=busy or None)
        return win, frame, pixels, scene.words, scene.layout

    def _look_probe_app(self, win, frame, pixels, words, probe):
        """(observed, context) for an application whose interface the probe describes (Maya). The Maya model is used only while it matches the window as it is on screen."""
        from vision import winplatform
        from vision.grounders import GroundContext
        from vision.mayaui import MayaUi
        from vision.probe_client import merge_observed
        observed = merge_observed({}, probe)
        maya = MayaUi.parse(probe) if self.profile.key == "maya" else None
        if maya is not None and not maya.valid_for(winplatform.client_rect(win.hwnd)):
            maya = None                                                                  # the window moved or was resized since the probe looked: its rectangles mean nothing now
        last = self._reader.last
        epoch = (observed.get("ui_rev"), (win.rect.x, win.rect.y, win.rect.w, win.rect.h), last.serial if last is not None else 0, True)
        return observed, GroundContext(None, None, frame.geometry, pixels, words, None, observed.get("mode"), last.box if last is not None and last.how == "area" else None, epoch, True, maya)

    def region_rect(self, region: str, anchor: str = "center"):
        """Where a named part of the application is, for pointing at "where it happens". Maya only (from the probe)."""
        if self.profile.key != "maya" or not self.use_probe:
            return None
        from vision import winplatform
        from vision.mayaui import MayaUi
        from vision.probe_client import read_probe
        win = winplatform.find_window(self.title, self.profile.exe)
        ui = MayaUi.parse(read_probe(app="maya")) if win is not None else None
        if ui is None or win is None or not ui.valid_for(winplatform.client_rect(win.hwnd)):
            return None
        return ui.region({"toolbar": "toolbox", "properties": "channelbox"}.get(region, region))

    def _houdini_look(self, win, frame, pixels, words, layout, probe):
        """Houdini: the observed state is the probe's; the grounding context carries the probe's interface snapshot (`houdini`) and the words read from the window (for parameter labels). Without
        the probe the context has no snapshot: grounders then say what to look for, in words, and point at nothing."""
        from vision.grounders import GroundContext
        from vision.probe_client import merge_observed
        observed = merge_observed({}, probe)
        last = self._reader.last
        epoch = (observed.get("ui_rev"), observed.get("scene_rev"), (win.rect.x, win.rect.y, win.rect.w, win.rect.h), last.serial if last is not None else 0, True)
        words = self._popup_words(frame, pixels, words)
        ui = (probe or {}).get("ui")
        if ui is not None:
            ui = dict(ui, covered_by=[(r.x, r.y, r.w, r.h) for r in self._above], start_here=self._start_here_open(win), popups=[(r.x, r.y, r.w, r.h) for r in self._popups])
        ctx = GroundContext(None, None, frame.geometry, pixels, words, layout, None, None, epoch, True, houdini=ui)
        return observed, ctx

    def _popup_words(self, frame, pixels, words):
        """The words of each open Houdini menu, read from the menu's own small image. Read with the whole window, the selected row (white text on a bright colour) was missed (measured 5 Dec 2026:
        "Skeleton Blend" was not read, the same row cropped was); the words of the window read before are replaced by these."""
        if not self._popups:
            return words
        from vision import ocr
        from vision.ocr import Word
        g = frame.geometry
        m = g.monitor
        sx, sy = g.image_w / m.w, g.image_h / m.h
        out = list(words)
        for p in self._popups:
            fx, fy, fw, fh = round((p.x - m.x) * sx), round((p.y - m.y) * sy), round(p.w * sx), round(p.h * sy)
            crop = pixels[max(fy, 0):fy + fh, max(fx, 0):fx + fw]
            if crop.size == 0:
                continue
            new = [Word(w.text, Rect(w.rect.x + max(fx, 0), w.rect.y + max(fy, 0), w.rect.w, w.rect.h), w.line) for w in ocr.read_text(crop, 3.0)]
            out = [w for w in out if not (fx <= w.rect.x + w.rect.w / 2 <= fx + fw and fy <= w.rect.y + w.rect.h / 2 <= fy + fh)] + new
        return out

    @staticmethod
    def _houdini_popups(win) -> list:
        """Houdini's own menus (the Tab menu, its submenus, context menus) are small top-level windows of Houdini's process titled with the program name (measured 5 Dec 2026: 'happrentice'). Windows with a
        real title (the Console, Start Here) are not menus: they cover Houdini and stay masked."""
        try:
            from vision import winplatform
            names = ("happrentice", "hindie", "houdinicore", "houdinifx", "houdini")
            return [w.rect for w in winplatform.list_windows() if w.pid == win.pid and w.hwnd != win.hwnd and not w.minimized and w.title.lower() in names]
        except Exception:
            return []

    @staticmethod
    def _start_here_open(win) -> bool:
        """Houdini's welcome window ("Start Here") is open: it belongs to Houdini's process and covers the middle of the screen at every start until it is closed."""
        try:
            from vision import winplatform
            return any(w.title == "Start Here" and w.pid == win.pid and not w.minimized for w in winplatform.list_windows())
        except Exception:
            return False

    def reset(self) -> None:
        """Forget what was read, so the next look reads the whole window."""
        self._reader.reset()

    def ground(self, ui_element: str, mode_hint: str | None = None) -> Guidance:
        win, frame, pixels, words, _ = self._scene()
        if win is None:
            return Guidance(GroundingResult("none", reason=f"no visible window titled '{self.title}'"))
        from vision.probe_client import read_probe
        probe = read_probe(app=self.profile.key) if self.use_probe else None
        found = find_target(words, pixels, ui_element, mode_hint or (probe or {}).get("mode"), toolbar=self.profile.toolbar)
        return ground_located(frame.geometry, win.rect, found)

    def observe(self, properties: list[str] | None = None, attributes: list[str] | None = None) -> dict[str, Any]:
        """State for the evaluator. `properties` / `attributes` are the paths the active step needs read by the Blender probe (ignored when the probe is not running)."""
        return self.look(properties, attributes)[0]

    def look(self, properties: list[str] | None = None, attributes: list[str] | None = None, keys: list[str] | None = None):
        """One look at the application: (observed, GroundContext). `observed` is the dict the evaluator reads (the add-on's state, with what the screen showed filling the gaps); the context is everything a grounder
        needs for this very frame. The context is None when the window is not visible (observed may still hold what the add-on reports). One capture serves both."""
        from vision.grounders import GroundContext
        from vision.observe import observe_blender
        from vision.probe_client import merge_observed
        win, frame, pixels, words, layout = self._scene(properties, attributes, keys)
        probe = self._probe if self.use_probe else None                     # read once, in `_scene`, for this very frame
        if self.profile.key == "houdini" and win is not None:             # Houdini: its probe reports where nodes and panes are (docs/houdini_grounding.md)
            return self._houdini_look(win, frame, pixels, words, layout, probe)
        if win is None or not self.profile.validated:      # hidden, or an app whose screen layout is not built yet
            return merge_observed({}, probe), None
        if self.profile.key != "blender":                  # Maya: its own widgets say where things are; no screen-only reading, so the probe answers
            return self._look_probe_app(win, frame, pixels, words, probe)
        have = probe is not None and all(k in probe for k in ("mode", "workspace", "active_tool"))
        screen = {} if have else observe_blender(words, pixels, layout, mode_hint=(probe or {}).get("mode"))      # the add-on knows exactly: the screen is only read for what it cannot say
        observed = merge_observed(screen, probe)
        last = self._reader.last
        import time
        now = time.monotonic()
        rev = (observed.get("ui_rev"), (win.rect.x, win.rect.y, win.rect.w, win.rect.h))
        if rev != self._ui_seen[0]:
            self._ui_seen = (rev, now)                                       # the interface or the window just changed
        settled = now - self._ui_seen[1] >= SETTLE_SECONDS
        epoch = (observed.get("ui_rev"), observed.get("scene_rev"), (win.rect.x, win.rect.y, win.rect.w, win.rect.h), last.serial if last is not None else 0, settled)
        ctx = GroundContext(self.ui, self.mapper, frame.geometry, pixels, words, layout, observed.get("mode"), last.box if last is not None and last.how == "area" else None, epoch, settled)
        return observed, ctx
