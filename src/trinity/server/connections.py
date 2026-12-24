"""The apps the user has connected on the dashboard, and how each one is reached.

- "own":  signed in once in Trinity's own browser; she uses it in the background.
- "mine": the user's own browser, where they are signed in already (WhatsApp Web).
- "key":  a key or private address, saved in the keys file like the AI keys.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any
from urllib.parse import urlparse

from trinity.core.paths import get_config_dir
from trinity.server import own_browser

_LOCK = threading.Lock()

APPS: list[dict[str, Any]] = [
    {
        "id": "chatgpt", "name": "ChatGPT", "how": "own", "url": own_browser.CHATGPT,
        "does": "Writes your scripts in your own ChatGPT account",
    },
    {
        "id": "ytstudio", "name": "YouTube Studio", "how": "own", "url": "https://studio.youtube.com/",
        "does": "Reads your channel's dashboard and reports on it",
    },
    {
        "id": "instagram", "name": "Instagram", "how": "own", "url": "https://www.instagram.com/",
        "does": "Reads your pages' followers and this week's posts",
    },
    {
        "id": "gmail", "name": "Gmail", "how": "key", "url": "https://mail.google.com/",
        "does": "Reads new mail and drafts replies",
        "help": "https://myaccount.google.com/apppasswords",
        "hint": "Use an App password from Google, not your normal password.",
        "fields": [
            {"name": "GMAIL_ADDRESS", "label": "Gmail address", "secret": False},
            {"name": "GMAIL_APP_PASSWORD", "label": "App password", "secret": True},
        ],
    },
    {
        "id": "calendar", "name": "Google Calendar", "how": "key", "url": "https://calendar.google.com/",
        "does": "Knows your events and reminds you",
        "help": "https://calendar.google.com/calendar/r/settings",
        "hint": "In Google Calendar: Settings, your calendar, \"Secret address in iCal format\".",
        "fields": [{"name": "GOOGLE_CALENDAR_ICS", "label": "Secret iCal address", "secret": True}],
    },
    {
        "id": "whatsapp", "name": "WhatsApp", "how": "mine", "url": "https://web.whatsapp.com/",
        "does": "Writes messages, and sends them after your yes",
    },
]  # fmt: skip


def _file():  # noqa: ANN202
    return get_config_dir() / "connections.json"


def _load() -> dict[str, dict[str, Any]]:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(ident: str, **new: Any) -> None:
    with _LOCK:
        data = _load()
        data[ident] = {**data.get(ident, {}), **new}
        _write(data)


def _write(data: dict[str, Any]) -> None:
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(_file())


def everything() -> list[dict[str, Any]]:
    """Every app for the dashboard, with whether it works. Never a key."""
    saved, out = _load(), []
    for app in [*APPS, *(v for v in saved.values() if v.get("custom"))]:
        mine = saved.get(app["id"], {})
        ok = bool(mine.get("ok"))
        if app["how"] == "key":
            ok = (
                all(os.environ.get(f["name"], "").strip() for f in app["fields"])
                and mine.get("ok") is not False
            )
        out.append(
            {
                **{
                    k: app.get(k)
                    for k in (
                        "id",
                        "name",
                        "how",
                        "url",
                        "does",
                        "help",
                        "hint",
                        "fields",
                    )
                },
                "custom": bool(app.get("custom")),
                "connected": ok,
                "note": mine.get("note", ""),
            }
        )
    return out


def get(ident: str) -> dict[str, Any] | None:
    return next((a for a in everything() if a["id"] == ident), None)


def connected(ident: str) -> bool:
    app = get(ident)
    return bool(app and app["connected"])


def named(name: str) -> dict[str, Any] | None:
    """The connected app a request means by "my YouTube Studio"."""
    want = re.sub(r"\W+", "", name.lower())
    for app in everything():
        if want and want in (app["id"], re.sub(r"\W+", "", app["name"].lower())):
            return app
    return next(
        (
            a
            for a in everything()
            if want and want in re.sub(r"\W+", "", a["name"].lower())
        ),
        None,
    )


def add_site(name: str, url: str) -> dict[str, Any]:
    url = url.strip()
    if not re.match(r"https?://", url, re.I):
        url = f"https://{url}"
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if (
        u.scheme not in ("http", "https")
        or "." not in host
        or u.username
        or re.fullmatch(r"[\d.]+", host)
    ):
        raise ValueError("That isn't a website address")
    name = " ".join(name.split())[:40] or host.removeprefix("www.")
    ident = "site-" + re.sub(r"[^a-z0-9]+", "-", host)
    if any(a["id"] == ident for a in everything()):
        raise ValueError("That website is already here")
    _save(
        ident,
        id=ident,
        name=name,
        url=url,
        how="own",
        custom=True,
        ok=False,
        does="Reads it and reports back when you ask",
    )
    return get(ident)  # type: ignore[return-value]


def connect(ident: str) -> str:
    """Start connecting: open the place where the user signs in. What to do next."""
    app = get(ident)
    if app is None:
        raise ValueError("Unknown app")
    if app["how"] == "own":
        own_browser.sign_in(app["url"])
        return f"Sign in to {app['name']} in the window that opened, then press Check."
    if app["how"] == "mine":
        return check(ident)
    raise ValueError("Fill in the fields instead")


def check(ident: str) -> str:
    """Does it work now? Raises NeedsUser with what is missing."""
    app = get(ident)
    if app is None:
        raise ValueError("Unknown app")
    try:
        if ident == "whatsapp":
            _whatsapp()
        elif app["how"] == "key":
            _key(ident)
        else:
            own_browser.finish_sign_in()
            with own_browser.Tab(app["url"]) as tab:
                if ident == "chatgpt":
                    own_browser.chatgpt_ready(tab)
                elif ident == "instagram":
                    from trinity.server import creator, instagram

                    instagram.ready(tab)
                    creator._CACHE["at"] = 0.0  # her pages are read anew, signed in
                else:
                    tab.settle(4)
                    tab.refuse_if_blocked(app["name"])
    except own_browser.NeedsUser as why:
        _save(ident, ok=False, note=str(why))
        raise
    finally:
        if app["how"] == "own":
            own_browser.rest()
    _save(ident, ok=True, note="", at=time.time())
    return f"{app['name']} is connected."


def _whatsapp() -> None:
    import uiautomation as auto

    from trinity.server import whatsapp

    with auto.UIAutomationInitializerInThread():
        try:
            whatsapp._open()
        except whatsapp._Stuck as why:
            raise own_browser.NeedsUser(str(why)) from why


def _key(ident: str) -> None:
    from trinity.server import assistant_tools, trinity_brain

    try:
        if ident == "gmail":
            trinity_brain.check_email(1)
        else:
            assistant_tools._CAL_CACHE.update(at=0.0, cal=None)
            assistant_tools.calendar_events("today")
    except Exception as exc:  # noqa: BLE001 - said in the user's terms, without the key
        what = "address and App password" if ident == "gmail" else "secret iCal address"
        raise own_browser.NeedsUser(
            f"That didn't work. Check the {what} and try again."
        ) from exc


def set_keys(ident: str, values: dict[str, str]) -> str:
    from trinity import first_run

    app = get(ident)
    if app is None or app["how"] != "key":
        raise ValueError("Unknown app")
    new = {}
    for f in app["fields"]:
        v = values.get(f["name"], "").strip()
        if not v or len(v) > 500 or re.search(r"[\r\n]", v):
            raise ValueError(f"Fill in: {f['label']}")
        new[f["name"]] = v
    if ident == "calendar" and not re.match(
        r"https://calendar\.google\.com/", new["GOOGLE_CALENDAR_ICS"]
    ):
        raise ValueError("The address starts with https://calendar.google.com/")
    before = {k: os.environ.get(k) for k in new}
    os.environ.update(new)
    try:
        done = check(ident)
    except own_browser.NeedsUser:
        for k, v in before.items():  # a refused one isn't saved
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        raise
    first_run.write_keys({**first_run.read_keys(), **new})
    return done


def disconnect(ident: str) -> None:
    """Forget it here. Its sign-in in her browser stays until the user signs out there."""
    from trinity import first_run

    app = get(ident)
    if app is None:
        return
    if app["how"] == "key":
        gone = {f["name"]: "" for f in app["fields"]}
        first_run.write_keys({**first_run.read_keys(), **gone})
        for k in gone:
            os.environ.pop(k, None)
    with _LOCK:
        data = _load()
        data.pop(ident, None)
        _write(data)
