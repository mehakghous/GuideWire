"""PyQt6 user interface for GuideWire (screens are thin; logic lives in app/accounts.py, app/db.py and the session engine)."""

# Qt WebEngine (the embedded video player) must be imported BEFORE the QApplication is created, or the import fails later and the player is wrongly reported as not installed. Importing is safe; whether a web
# view can be shown is found out separately (app/ui/player.py).
try:
    from PyQt6 import QtWebEngineWidgets  # noqa: F401
except Exception:                                  # not installed: the video opens in the browser instead
    pass
