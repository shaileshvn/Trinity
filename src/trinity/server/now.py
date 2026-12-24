"""What she is doing this moment, in words: typed under her floating face while she works."""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from typing import Any
from urllib.parse import urlparse

_LOCK = threading.Lock()
_LINES: deque[dict[str, Any]] = deque(maxlen=4)
_NOW: dict[str, Any] = {"goal": "", "busy": 0, "at": 0.0, "n": 0, "hindi": False}
_JOBS: dict[str, str] = {}  # background work: report id -> its step
_WINDOW = {"phase": "", "at": 0.0}


def _short(text: Any, most: int = 70) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


def begin(goal: str, hindi: bool) -> None:
    with _LOCK:
        _LINES.clear()
        _NOW.update(
            goal=_short(goal, 90), busy=_NOW["busy"] + 1, at=time.time(), hindi=hindi
        )


def step(text: str) -> None:
    text = _short(text, 110)
    with _LOCK:
        if not text or (_LINES and _LINES[-1]["text"] == text):
            return
        _NOW["n"] += 1
        _NOW["at"] = time.time()
        _LINES.append({"n": _NOW["n"], "text": text})


def end(text: str = "") -> None:
    if text:
        step(text)
    with _LOCK:
        _NOW.update(busy=max(0, _NOW["busy"] - 1), at=time.time())


def job(ident: str, text: str = "") -> None:
    with _LOCK:
        if text:
            _JOBS[ident] = _short(text, 110)
        else:
            _JOBS.pop(ident, None)


def window(phase: str) -> None:
    """The open Trinity window's own state (listening, thinking, speaking)."""
    _WINDOW.update(phase=phase, at=time.time())


def snapshot() -> dict[str, Any]:
    with _LOCK:
        return {
            "goal": _NOW["goal"],
            "busy": _NOW["busy"] > 0,
            "at": _NOW["at"],
            "hindi": _NOW["hindi"],
            "lines": list(_LINES),
            "jobs": list(_JOBS.values()),
            "window": _WINDOW["phase"] if time.time() - _WINDOW["at"] < 90 else "",
        }


def describe(name: str, args: dict[str, Any]) -> str:
    """A tool call in plain words, in the language of the request."""
    hi = _NOW["hindi"]

    def say(english: str, in_hindi: str) -> str:
        return in_hindi if hi else english

    def arg(*keys: str) -> str:
        return next((_short(args[k], 60) for k in keys if args.get(k)), "")

    if name == "open_app":
        app = arg("name")
        if app.islower():
            app = {"whatsapp": "WhatsApp", "youtube": "YouTube"}.get(app, app.title())
        return say(f"Opening {app}", f"{app} खोल रही हूँ")
    if name == "open_website":
        raw = str(args.get("url_or_search", ""))
        host = (urlparse(raw).hostname or "").removeprefix("www.")
        if m := re.search(r"[?&](?:q|k|search_query|search)=([^&]+)", raw):
            from urllib.parse import unquote_plus

            what = _short(unquote_plus(m[1]), 50)
            return say(
                f"Searching {host} for “{what}”", f"{host} पर “{what}” सर्च कर रही हूँ"
            )
        if host or "." in raw:
            return say(f"Opening {host or raw}", f"{host or raw} खोल रही हूँ")
        return say(
            f"Searching Google for “{_short(raw, 50)}”",
            f"Google पर “{_short(raw, 50)}” सर्च कर रही हूँ",
        )
    if name in ("desktop_elements", "browser_read", "read_screen"):
        where = arg("app")
        return say(
            f"Looking at {where or 'the screen'}", f"{where or 'स्क्रीन'} देख रही हूँ"
        )
    if name in ("desktop_click", "browser_click"):
        what = arg("name", "text")
        return (
            say(f"Clicking “{what}”", f"“{what}” पर क्लिक कर रही हूँ")
            if what
            else say("Clicking", "क्लिक कर रही हूँ")
        )
    if name == "desktop_point":
        return say(f"Looking for {arg('target')}", f"{arg('target')} ढूँढ रही हूँ")
    if name in ("desktop_type", "browser_type"):
        return say(f"Typing “{arg('text')}”", f"“{arg('text')}” लिख रही हूँ")
    if name in ("desktop_keys", "browser_key"):
        return say(f"Pressing {arg('keys', 'key')}", f"{arg('keys', 'key')} दबा रही हूँ")
    if name == "desktop_scroll":
        return say("Scrolling the page", "पेज स्क्रॉल कर रही हूँ")
    if name == "whatsapp_message":
        who = arg("contact")
        return say(f"Looking for {who} in WhatsApp", f"WhatsApp में {who} को ढूँढ रही हूँ")
    if name == "web_search":
        return say(
            f"Searching the web for “{arg('query')}”",
            f"इंटरनेट पर “{arg('query')}” देख रही हूँ",
        )
    if name == "play_on_youtube":
        return say(
            f"Finding “{arg('query')}” on YouTube",
            f"YouTube पर “{arg('query')}” ढूँढ रही हूँ",
        )
    if name == "creator_desk":
        return say("Checking your channels", "आपके चैनल देख रही हूँ")
    if name == "idea_desk":
        return say("Looking at your ideas", "आपके आइडिया देख रही हूँ")
    if name == "claude_status":
        return say("Looking at Claude's sessions", "Claude के सेशन देख रही हूँ")
    if name == "claude_video":
        return say(
            f"Starting a video job in Claude: {arg('topic')}",
            f"Claude में वीडियो शुरू कर रही हूँ: {arg('topic')}",
        )
    if name == "background_research":
        return say(
            "Starting the research in the background", "बैकग्राउंड में रिसर्च शुरू कर रही हूँ"
        )
    if name in ("check_email", "draft_email"):
        return say("Working in your mail", "आपकी मेल देख रही हूँ")
    if name.endswith(("_file", "_files", "_folder")):
        return say("Going through your files", "आपकी फ़ाइलें देख रही हूँ")
    return _short(name.replace("_", " ").capitalize())
