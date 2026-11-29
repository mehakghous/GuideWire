"""The tutorial video in the learner's browser, kept at the step they are on, for computers where the embedded player cannot run (Qt WebEngine stops the program on some: see app/ui/player.py).

GuideWire serves one small page on this computer only (127.0.0.1, a port the system picks, a secret in the address). The page holds YouTube's own IFrame player and asks GuideWire every moment where it should be;
when the learner moves to another step, GuideWire says so and the page jumps to that step's exact time. The learner watches in a normal browser window beside Blender, with YouTube's own controls.

Only playback and seeking are used, as with the embedded player: GuideWire reads no frames, sound or captions. The page can be reached only with the secret address, only from this computer, and it serves nothing else.
"""
from __future__ import annotations

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>GuideWire video</title>
<style>html,body{margin:0;height:100%;background:#1b1512;color:#eee;font-family:Segoe UI,sans-serif}#p{width:100%;height:calc(100% - 34px)}#bar{height:34px;line-height:34px;padding:0 12px;font-size:13px;opacity:.85}</style></head>
<body><div id="p"></div><div id="bar">GuideWire moves this video to the step you are on. You can also use the player's own controls.</div><script>
var player = null, seq = -1, vid = null, want = null;
var base = location.pathname.replace(/[^\/]*$/, '');
var tag = document.createElement('script'); tag.src = "https://www.youtube.com/iframe_api"; document.head.appendChild(tag);
function make(id, start) {
  vid = id; if (player) { player.loadVideoById({videoId: id, startSeconds: start || 0}); return; }
  player = new YT.Player('p', {width: '100%', height: '100%', videoId: id, playerVars: {rel: 0, playsinline: 1, start: Math.floor(start || 0), origin: location.origin}});
}
function onYouTubeIframeAPIReady() { poll(); }
function poll() {
  fetch(base + 'state?seq=' + seq).then(function (r) { return r.json(); }).then(function (s) {
    if (s.closed) { document.getElementById('bar').textContent = 'The GuideWire session has ended. You can close this tab.'; return; }
    if (s.seq !== seq && s.video) {
      seq = s.seq;
      if (!player || s.video !== vid) { make(s.video, s.seek); }
      else if (s.seek !== null && player.seekTo) { player.seekTo(s.seek, true); player.playVideo(); }
    }
    if (player && player.getCurrentTime) { fetch(base + 'time', {method: 'POST', body: JSON.stringify({t: player.getCurrentTime()})}).catch(function () {}); }
  }).catch(function () {}).then(function () { setTimeout(poll, 700); });
}
</script></body></html>"""


class VideoCompanion:
    """`set_video(id, seek)` and `seek(seconds)` move the page; `url` is the address to open in the browser; `stop()` ends it. One per session screen."""

    def __init__(self):
        self.token = secrets.token_urlsafe(16)
        self._lock = threading.Lock()
        self._video: str | None = None
        self._seek: float | None = None
        self._seq = 0
        self._closed = False
        self.reported_s: float | None = None         # where the page says the video is now (it reports about once a second)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # ---- control
    def set_video(self, video_id: str | None, seek: float | None = None) -> None:
        with self._lock:
            if video_id == self._video and seek is None:
                return
            self._video, self._seek, self._seq = video_id, None if seek is None else max(float(seek), 0.0), self._seq + 1

    def seek(self, seconds: float | None) -> None:
        if seconds is None:
            return
        with self._lock:
            self._seek, self._seq = max(float(seconds), 0.0), self._seq + 1

    def state(self) -> dict:
        with self._lock:
            return {"seq": self._seq, "video": self._video, "seek": self._seek, "closed": self._closed}

    # ---- the server
    def start(self) -> str:
        """Start serving (once) and return the address to open."""
        if self._server is None:
            handler = self._handler()
            self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            self._thread = threading.Thread(target=self._server.serve_forever, name="video-companion", daemon=True)
            self._thread.start()
        return self.url

    @property
    def url(self) -> str:
        port = self._server.server_address[1] if self._server is not None else 0
        return f"http://127.0.0.1:{port}/{self.token}/"

    @property
    def running(self) -> bool:
        return self._server is not None

    def stop(self) -> None:
        with self._lock:
            self._closed, self._seq = True, self._seq + 1
        if self._server is not None:
            # leave the page a moment to read "closed", then stop serving
            threading.Timer(2.0, self._shutdown).start()

    def _shutdown(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.server_close()

    def _handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a):                          # nothing is printed or kept
                return

            def _ok(self, body: bytes, kind: str) -> None:
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(body)

            def _gone(self) -> None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _route(self) -> str | None:
                path = self.path.split("?", 1)[0]
                prefix = f"/{outer.token}/"
                if not path.startswith(prefix) or self.client_address[0] != "127.0.0.1":
                    return None
                return path[len(prefix):]

            def do_GET(self):  # noqa: N802 (http.server API)
                route = self._route()
                if route == "":
                    self._ok(_PAGE.encode("utf-8"), "text/html; charset=utf-8")
                elif route == "state":
                    self._ok(json.dumps(outer.state()).encode(), "application/json")
                else:
                    self._gone()

            def do_POST(self):  # noqa: N802 (http.server API)
                if self._route() != "time":
                    return self._gone()
                try:
                    n = min(int(self.headers.get("Content-Length") or 0), 200)
                    outer.reported_s = float(json.loads(self.rfile.read(n) or b"{}").get("t"))
                except (ValueError, TypeError):
                    pass
                self._ok(b"{}", "application/json")

        return Handler
