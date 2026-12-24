"""An Instagram page's numbers, read in Trinity's own browser.

Instagram shows a page's numbers to a browser and not to a plain request, and often only
to a signed-in one. So she opens the page in her own browser (where the user signed in by
hand: dashboard, Connections, Instagram) and reads what the page itself was given: the
profile and its newest posts. She sends nothing, follows nobody and opens nothing else.

When Instagram asks to sign in, or to prove there is a human, she stops and says so: that
is for the user.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from typing import Any
from urllib.parse import urlparse

from trinity.server import own_browser
from trinity.server.own_browser import NeedsUser

logger = logging.getLogger(__name__)

HOME = "https://www.instagram.com/"
FRESH_S = 1800  # a page is opened at most every half hour, however often she is asked
_FLOOR_S = 300  # ... and "update now" at most every five minutes
_ONE = threading.Lock()  # one page at a time: she is a visitor, not a crawler
_SEEN: dict[str, tuple[float, dict[str, Any]]] = {}
OPENED = 0  # pages opened since the start (tells whether her browser was used at all)

SIGN_IN = (
    "Instagram wants a sign-in to show this. On the dashboard open Connections, press Connect on Instagram "
    "and sign in once."
)
PROVE = (
    "Instagram wants to check that it's you. On the dashboard open Connections, press Connect on Instagram, "
    "do that yourself, then try again."
)
WAIT = "Instagram asked me to wait a few minutes. I'll read it again later."

# Addresses on instagram.com that are not a page of somebody's
_NOT_PAGES = set(
    "p reel reels explore accounts direct stories about developer legal tv challenge web api graphql static "
    "privacy terms press blog help directory lite sessions emails oauth ads business your_activity".split()
)
_KEYS = ("follower_count", "edge_followed_by", "taken_at")


class NotFound(Exception):
    """Instagram has no such page; worded for the user."""


# -- which page --------------------------------------------------------------------------

_KIND = r"(?:instagram|insta)"
_WORD = r"(?:page|account|handle|id|profile|channel)"


def handle(who: str) -> str:
    """The page a request names: its link, "instagram @name", "name on Instagram".
    "" when the words name no Instagram page (then it is a YouTube channel)."""
    who = " ".join(str(who or "").split())
    if m := re.search(
        r"instagram\.com/(?:#!/)?@?(?P<h>[A-Za-z0-9._]{1,30})(?=[/?#]|$)", who, re.I
    ):
        name = m["h"]
    elif m := re.fullmatch(
        rf"(?i)(?:(?:my|our)\s+)?{_KIND}\b(?:\s+{_WORD})?(?:\s+(?:is|called|named))?[\s:]+(?P<h>.+)",
        who,
    ):
        name = m["h"]
    elif m := re.fullmatch(
        rf"(?i)(?P<h>.+?)\s+(?:on|in)\s+{_KIND}|(?P<g>.+?)\s+{_KIND}(?:\s+{_WORD})?",
        who,
    ):
        name = m["h"] or m["g"]
    else:
        return ""
    # said aloud a name has spaces, written it has none: "fire lab" is tried as firelab
    name = re.sub(r"[^a-z0-9._]", "", name.lower()).strip(".")[:30]
    return "" if not name or name in _NOT_PAGES else name


def about_instagram(who: str) -> bool:
    """The words are about Instagram, whether or not they name a page she can find."""
    return bool(re.search(rf"(?i)instagram\.com|\b{_KIND}\b|इंस्टा", str(who or "")))


# -- reading the page --------------------------------------------------------------------

_API = re.compile(r"^https://(?:www\.)?instagram\.com/(?:api/|graphql)")
_EMBEDDED_JS = """() => [...document.querySelectorAll('script[type="application/json"]')]
  .map(s => s.textContent || '')
  .filter(t => t.length < 4000000 &&
               (t.includes('follower_count') || t.includes('edge_followed_by') || t.includes('taken_at')))"""
_META_JS = """() => [...document.querySelectorAll('meta[property="og:description"], meta[name="description"]')]
  .map(m => m.getAttribute('content') || '')"""
_HEADER_JS = """() => [...document.querySelectorAll('header li, header section ul > *')].slice(0, 12)
  .map(li => ({text: (li.innerText || '').trim().slice(0, 80),
               title: (li.querySelector('[title]') || {getAttribute: () => ''}).getAttribute('title') || ''}))"""
_GRID_JS = """() => [...document.querySelectorAll('main a[href*="/p/"], main a[href*="/reel/"]')].slice(0, 30)
  .map(a => a.getAttribute('href') || '')"""
_SIGNED_JS = """() => ({
  out: document.querySelectorAll(
    'input[type="password"], a[href^="/accounts/login"], a[href^="/accounts/emailsignup"]').length,
  in_: document.querySelectorAll('a[href^="/direct/"], a[href="/explore/"], a[href^="/accounts/edit"]').length,
})"""


def _load(p: Any, name: str) -> dict[str, Any]:
    """Open the page and keep what it was given. Runs on her browser's own thread."""
    seen: list[Any] = []

    def keep(r: Any) -> None:
        try:
            if r.request.resource_type in ("xhr", "fetch") and _API.search(r.url):
                seen.append(r)
        except Exception:  # noqa: BLE001 - a response that went away
            pass

    p.on("response", keep)
    try:
        p.goto(f"{HOME}{name}/", wait_until="domcontentloaded", timeout=40000)
        p.wait_for_timeout(5500)
        got: dict[str, Any] = {
            "url": p.url,
            "title": p.title(),
            "body": p.inner_text("body")[:3000],
            "meta": p.evaluate(_META_JS),
            "header": p.evaluate(_HEADER_JS),
            "signed": p.evaluate(_SIGNED_JS),
            "grid": p.evaluate(_GRID_JS),
            "json": list(p.evaluate(_EMBEDDED_JS)),
        }
        for r in seen[:60]:
            try:
                if int(r.headers.get("content-length") or 0) > 4_000_000:
                    continue
                text = r.text()
            except Exception:  # noqa: BLE001 - the page let go of it
                continue
            if any(k in text for k in _KEYS):
                got["json"].append(text)
        return got
    finally:
        p.remove_listener("response", keep)


def _walk(o: Any):  # noqa: ANN202
    stack = [o]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            yield x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)


def _n(*xs: Any) -> int | None:
    """The first of these that is a count: a number, or Instagram's {"count": n}."""
    for x in xs:
        if isinstance(x, dict):
            x = x.get("count")
        if isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0:
            return int(x)
    return None


def _user(docs: list[Any], name: str) -> dict[str, Any] | None:
    best: dict[str, Any] | None = None
    for doc in docs:
        for o in _walk(doc):
            if str(o.get("username") or "").lower() != name:
                continue
            followers = _n(o.get("follower_count"), o.get("edge_followed_by"))
            if followers is None:
                continue
            row = {
                "followers": followers,
                "following": _n(o.get("following_count"), o.get("edge_follow")),
                "posts": _n(
                    o.get("media_count"), o.get("edge_owner_to_timeline_media")
                ),
                "name": str(o.get("full_name") or "").strip(),
                "private": bool(o.get("is_private")),
                "exact": True,
            }
            if best is None or (best["posts"] is None and row["posts"] is not None):
                best = row
    return best


def _caption(o: dict[str, Any]) -> str:
    c = o.get("caption")
    if isinstance(c, dict):
        c = c.get("text")
    if not isinstance(c, str):
        c = ""
        for edge in (o.get("edge_media_to_caption") or {}).get("edges") or []:
            c = str(((edge or {}).get("node") or {}).get("text") or "")
            break
    return " ".join(c.split())[:200]


def _posts(docs: list[Any], name: str) -> list[dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for doc in docs:
        for o in _walk(doc):
            code = o.get("code") or o.get("shortcode")
            at = o.get("taken_at")
            if not isinstance(at, (int, float)) or isinstance(at, bool):
                at = o.get("taken_at_timestamp")
            if (
                not isinstance(code, str)
                or not re.fullmatch(r"[\w-]{5,40}", code)
                or not isinstance(at, (int, float))
                or isinstance(at, bool)
                or at < 1_000_000_000
            ):
                continue
            owner = o.get("user") if isinstance(o.get("user"), dict) else o.get("owner")
            who = (
                str((owner or {}).get("username") or "").lower()
                if isinstance(owner, dict)
                else ""
            )
            with_us = any(
                str((c or {}).get("username") or "").lower() == name
                for c in o.get("coauthor_producers") or []
                if isinstance(c, dict)
            )
            if who and who != name and not with_us:
                continue  # someone else's post that the page happened to show
            reel = o.get("product_type") == "clips"
            out[code] = {
                "id": code,
                "title": _caption(o),
                "at": float(at),
                "views": _n(o.get("play_count"), o.get("ig_play_count"), o.get("view_count"),
                            o.get("video_view_count")) or 0,
                "likes": _n(o.get("like_count"), o.get("edge_liked_by"), o.get("edge_media_preview_like")) or 0,
                "comments": _n(o.get("comment_count"), o.get("edge_media_to_comment")) or 0,
                "short": reel,
                "url": f"{HOME}{'reel' if reel else 'p'}/{code}/",
            }  # fmt: skip
    return sorted(out.values(), key=lambda v: v["at"], reverse=True)[:24]


_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def when(code: str) -> float:
    """The moment a post went up, which its own address carries: the first 11 letters are
    its number, and that number starts with the time. 0 when it doesn't read as one."""
    n = 0
    for ch in code[:11]:
        at = _ALPHABET.find(ch)
        if at < 0:
            return 0.0
        n = n * 64 + at
    at = ((n >> 23) + 1314220021721) / 1000
    return at if len(code) >= 11 and 1_300_000_000 < at < time.time() + 86400 else 0.0


def _grid(links: list[str], name: str) -> list[dict[str, Any]]:
    """The posts in the page's grid, from their links alone (no caption, no counts)."""
    out = []
    for href in links:
        m = re.fullmatch(rf"(?:https://www\.instagram\.com)?/(?:{re.escape(name)}/)?(p|reel)/([\w-]{{5,40}})/?(?:\?.*)?",
                         href or "", re.I)  # fmt: skip
        if not m or not (at := when(m[2])):
            continue
        reel = m[1].lower() == "reel"
        out.append({"id": m[2], "title": "", "at": at, "views": 0, "likes": 0, "comments": 0, "short": reel,
                    "url": f"{HOME}{'reel' if reel else 'p'}/{m[2]}/"})  # fmt: skip
    return out


_COUNT = r"([\d][\d.,]*\s?[KMB]?)"


def _count(text: str) -> tuple[int, bool]:
    """ "1,234" -> (1234, exact); "104M" -> (104000000, rounded)."""
    t = text.replace(",", "").replace(" ", "").upper()
    size = {"K": 1e3, "M": 1e6, "B": 1e9}.get(t[-1:], 0)
    try:
        return (int(float(t[:-1]) * size), False) if size else (int(float(t)), True)
    except ValueError:
        return 0, False


def _from_text(got: dict[str, Any]) -> dict[str, Any] | None:
    """The numbers as the page words them, when it kept its data to itself."""
    for line in got.get("meta") or []:
        m = re.search(
            rf"{_COUNT} Followers?, {_COUNT} Following, {_COUNT} Posts?", line, re.I
        )
        if m:
            (followers, exact), (following, _), (posts, _) = (
                _count(m[i]) for i in (1, 2, 3)
            )
            who = re.search(r"from (.+?) \(@", line)
            return {"followers": followers, "following": following, "posts": posts, "exact": exact,
                    "name": who[1].strip() if who else "", "private": False}  # fmt: skip
    found: dict[str, tuple[int, bool]] = {}
    for item in got.get("header") or []:
        m = re.fullmatch(
            rf"{_COUNT}\s+(posts?|followers?|following)", item.get("text", ""), re.I
        )
        if not m:
            continue
        key = (
            {"p": "posts", "f": "followers"}[m[2][0].lower()]
            if m[2].lower() != "following"
            else "following"
        )
        exact = re.fullmatch(r"[\d,]+", item.get("title") or "")
        found[key] = _count(exact[0]) if exact else _count(m[1])
    if "followers" in found:
        return {"followers": found["followers"][0], "exact": found["followers"][1],
                "following": found.get("following", (None, 0))[0], "posts": found.get("posts", (None, 0))[0],
                "name": "", "private": False}  # fmt: skip
    return None


def figures(name: str, got: dict[str, Any]) -> dict[str, Any]:
    """What the loaded page says about @name. NeedsUser / NotFound when it says neither."""
    path = urlparse(got.get("url") or "").path
    words = f"{got.get('title', '')}\n{got.get('body', '')}"
    if path.startswith("/challenge") or own_browser._HUMAN.search(words[:700]):
        raise NeedsUser(PROVE)
    if path.startswith("/accounts/"):
        raise NeedsUser(SIGN_IN)
    docs = []
    for text in got.get("json") or []:
        try:
            docs.append(json.loads(text))
        except ValueError:
            continue
    user, worded = _user(docs, name), _from_text(got)
    if user and worded:  # the page's own words fill in what its data left out
        user = {
            **user,
            **{k: worded[k] for k in ("posts", "following") if user[k] is None},
        }
        user["name"] = user["name"] or worded["name"]
    user = user or worded
    if user is None:
        if re.search(
            r"isn.t available|page not found|may have been removed", words, re.I
        ):
            raise NotFound(f"Instagram has no page called @{name}.")
        if re.search(r"wait a few minutes|try again later", words, re.I):
            raise RuntimeError(WAIT)
        if (got.get("signed") or {}).get("out") and not (got.get("signed") or {}).get(
            "in_"
        ):
            raise NeedsUser(SIGN_IN)
        raise RuntimeError("Instagram didn't show this page's numbers just now.")
    posts = _posts(docs, name)
    have = {v["id"] for v in posts}
    posts = sorted(
        [
            *posts,
            *(v for v in _grid(got.get("grid") or [], name) if v["id"] not in have),
        ],
        key=lambda v: v["at"],
        reverse=True,
    )[:24]
    return {
        "id": f"ig:{name}",
        "kind": "instagram",
        "name": user["name"] or f"@{name}",
        "handle": f"@{name}",
        "url": f"{HOME}{name}/",
        "subscribers": user["followers"],
        "subscribers_text": "" if user["exact"] else _short(user["followers"]),
        "views": 0,
        "videos": user["posts"] if user["posts"] is not None else len(posts),
        "following": user["following"] or 0,
        "private": user["private"],
        "posts": posts,
        "signed_in": bool((got.get("signed") or {}).get("in_")),
    }


def _short(n: int) -> str:
    for size, letter in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= size:
            return f"{n / size:.1f}".rstrip("0").rstrip(".") + letter
    return str(n)


def read(name: str, fresh: bool = False) -> dict[str, Any]:
    """@name's numbers and newest posts, from her own browser. A page read in the last
    half hour is not opened again (five minutes when *fresh*)."""
    name = name.lower()
    with _ONE:
        hit = _SEEN.get(name)
        if hit and time.time() - hit[0] < (_FLOOR_S if fresh else FRESH_S):
            return hit[1]
        global OPENED
        OPENED += 1
        with own_browser.Tab("about:blank") as tab:
            got = tab.do(lambda p: _load(p, name), timeout=100)
        out = figures(name, got)
        _SEEN[name] = (time.time(), out)
        return out


def forget(name: str = "") -> None:
    """Read it anew next time (a page was removed, or the user just signed in)."""
    _SEEN.pop(name.lower(), None) if name else _SEEN.clear()


def ready(tab: own_browser.Tab) -> None:
    """Is her browser signed in to Instagram? NeedsUser says what is missing."""
    tab.settle(4)
    url, title, body, signed = tab.do(
        lambda p: (p.url, p.title(), p.inner_text("body")[:700], p.evaluate(_SIGNED_JS))
    )
    path = urlparse(url).path
    if path.startswith("/challenge") or own_browser._HUMAN.search(f"{title}\n{body}"):
        raise NeedsUser(
            "Instagram wants to check that it's you. Press Connect, do that yourself, then press Check."
        )
    if signed.get("in_") and not path.startswith("/accounts/login"):
        forget()
        return
    if signed.get("out") or path.startswith("/accounts/"):
        raise NeedsUser(
            "I'm not signed in to Instagram. Press Connect and sign in once."
        )
    raise NeedsUser(
        "Instagram didn't show its home page. Press Connect and look at it once."
    )
