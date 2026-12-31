"""The app this computer uses by default for a kind of thing: "open the
browser" opens the default browser, not an app called "browser".

A kind is a word for what an app does (browser, mail, music player), not an
app's name. Without this, `open "browser"` found no such app and the request
went to the planner, which opened every browser it could think of.

`kind_of` reads the kind from the words; `default_app` asks the operating
system which app handles it: the handler of a link (https, mailto, webcal,
maps) or of a file type (mp3, mp4, png, pdf, txt, docx, xlsx). The answer is
the name the client's `open` takes. Only for the computer this brain runs on:
a brain on another machine cannot ask the client's system, so the caller
passes no resolver there and the words go on as before.
"""

from __future__ import annotations

import sys
import time

# kind -> how the system is asked: ("url", a link of that scheme) or ("ext", a file extension).
KINDS: dict[str, tuple[str, str]] = {
    "browser": ("url", "https://example.com"),
    "mail": ("url", "mailto:someone@example.com"),
    "calendar": ("url", "webcal://example.com/calendar.ics"),
    "maps": ("url", "maps://"),
    "music": ("ext", "mp3"),
    "video": ("ext", "mp4"),
    "images": ("ext", "png"),
    "pdf": ("ext", "pdf"),
    "text": ("ext", "txt"),
    "documents": ("ext", "docx"),
    "spreadsheets": ("ext", "xlsx"),
}
# English words that name a kind. Only words no app is called: "Mail",
# "Music", "Maps" and "Calendar" are apps, and a name the user says opens
# that app and nothing else. The kinds that share a word with an app are
# said with "default".
WORDS: dict[str, str] = {
    "browser": "browser",
    "web browser": "browser",
    "default browser": "browser",
    "internet browser": "browser",
    "mail client": "mail",
    "email client": "mail",
    "email": "mail",
    "default mail": "mail",
    "default calendar": "calendar",
    "default maps": "maps",
    "music player": "music",
    "default music player": "music",
    "video player": "video",
    "default video player": "video",
    "image viewer": "images",
    "photo viewer": "images",
    "pdf reader": "pdf",
    "pdf viewer": "pdf",
    "text editor": "text",
    "word processor": "documents",
    "spreadsheet editor": "spreadsheets",
}
_CACHE: dict[str, tuple[float, str | None]] = {}
_CACHE_S = 60.0  # the default can change in System Settings while the brain runs


def kind_of(name: str) -> str | None:
    """The kind `name` says ("the web browser" -> "browser"), or None for an
    app's own name: "Safari", and also "Mail" or "Music"."""
    words = " ".join(name.lower().split()).removeprefix("the ").removeprefix("my ")
    return WORDS.get(words)


def _mac(how: str, what: str) -> str | None:
    import tempfile
    from pathlib import Path

    from AppKit import NSWorkspace
    from Foundation import NSURL

    ws = NSWorkspace.sharedWorkspace()
    if how == "url":
        app = ws.URLForApplicationToOpenURL_(NSURL.URLWithString_(what))
    else:
        # Launch Services goes by the file's name: an empty file of that type is enough.
        with tempfile.TemporaryDirectory(prefix="freefall-kind-") as folder:
            probe = Path(folder) / f"file.{what}"
            probe.touch()
            app = ws.URLForApplicationToOpenURL_(NSURL.fileURLWithPath_(str(probe)))
    path = app.path() if app is not None else None
    # The Mac client finds an app by its file name (OpenTarget.resolve).
    return Path(str(path)).stem if path else None


def _windows(how: str, what: str) -> str | None:
    import ctypes
    from ctypes import wintypes

    # AssocQueryStringW(ASSOCF_NONE, ASSOCSTR_FRIENDLYAPPNAME, "https" or ".pdf", NULL, out, &size)
    query = ctypes.WinDLL("shlwapi").AssocQueryStringW
    query.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    query.restype = ctypes.c_long
    assoc = what.split(":", 1)[0] if how == "url" else "." + what
    size = wintypes.DWORD(260)
    out = ctypes.create_unicode_buffer(size.value)
    if query(0, 4, assoc, None, out, ctypes.byref(size)) != 0:
        return None
    return out.value.strip() or None


def default_app(kind: str) -> str | None:
    """The name of this computer's default app for `kind`, or None when the
    system names none (or this is neither macOS nor Windows)."""
    how = KINDS.get(kind)
    if how is None:
        return None
    now = time.monotonic()
    cached = _CACHE.get(kind)
    if cached is not None and now - cached[0] < _CACHE_S:
        return cached[1]
    try:
        name = _mac(*how) if sys.platform == "darwin" else _windows(*how) if sys.platform == "win32" else None
    except Exception:
        name = None
    if name is not None and not (name.strip() and name.isprintable() and len(name) <= 120):
        name = None
    _CACHE[kind] = (now, name)
    return name
