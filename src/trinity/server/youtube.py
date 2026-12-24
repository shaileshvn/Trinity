"""What YouTube's public pages say: a topic's hottest videos, a channel's most popular.

No key and no sign-in: the same pages anyone sees, read once per request. Everything here
is text by strangers: it is shown to the user and summarised, never obeyed.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_BASE = "https://www.youtube.com"
_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en"}
_WHEN = {  # YouTube's own filters: (most relevant, most viewed) videos of that time
    "today": ("EgQIAhAB", "CAMSBAgCEAE="),
    "week": ("EgQIAxAB", "CAMSBAgDEAE="),
    "month": ("EgQIBBAB", "CAMSBAgEEAE="),
    "year": ("EgQIBRAB", "CAMSBAgFEAE="),
    "any": ("EgIQAQ==", "CAMSAhAB"),
}


class NotFound(Exception):
    """Worded for the user."""


def _walk(o: Any, key: str):  # noqa: ANN202
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key:
                yield v
            yield from _walk(v, key)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v, key)


def _page(path: str, **params: str) -> dict[str, Any]:
    r = httpx.get(
        _BASE + path,
        params=params,
        headers=_HEADERS,
        cookies={"CONSENT": "YES+"},
        follow_redirects=True,
        timeout=15,
    )
    if r.status_code == 404:
        raise NotFound("YouTube has no such page")
    r.raise_for_status()
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", r.text, re.S)
    if not m:
        raise NotFound("YouTube didn't show the page")
    return json.loads(m[1])


def _text(t: Any) -> str:
    if not isinstance(t, dict):
        return ""
    return (
        t.get("content")
        or t.get("simpleText")
        or "".join(r.get("text", "") for r in t.get("runs", []))
    )


def count(text: str) -> int:
    """ "3,094,986 views", "113M views", "1.2K" -> a number."""
    m = re.search(r"([\d.,]+)\s*([KMB]?)", text or "", re.I)
    if not m:
        return 0
    mult = {"K": 1e3, "M": 1e6, "B": 1e9}.get(m[2].upper(), 1)
    digits = m[1].replace(",", "")
    try:
        return int(float(digits) * mult)
    except ValueError:
        return 0


def days(age: str) -> float:
    """ "3w ago", "7 years ago" -> days, at least one."""
    m = re.search(
        r"(\d+)\s*(second|minute|hour|day|week|month|year|mo|[smhdwy])", age or "", re.I
    )
    if not m:
        return 3650.0
    unit = m[2].lower()
    per = {
        "d": 1,
        "day": 1,
        "w": 7,
        "week": 7,
        "mo": 30,
        "month": 30,
        "y": 365,
        "year": 365,
    }
    return max(1.0, int(m[1]) * per.get(unit, 0.05))


def _video(
    ident: str,
    title: str,
    views: str,
    age: str,
    channel: str,
    length: str,
    short: bool = False,
) -> dict[str, Any]:
    return {
        "id": ident,
        "title": title.strip()[:200],
        "views": count(views),
        "views_text": re.sub(r"\s*views?$", "", views or "").strip(),
        "age": age or "",
        "channel": channel,
        "length": length or "",
        "short": short,
        "url": f"{_BASE}/shorts/{ident}" if short else f"{_BASE}/watch?v={ident}",
        "thumb": f"https://i.ytimg.com/vi/{ident}/mqdefault.jpg",
    }


def _found(data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for v in _walk(data, "videoRenderer"):
        if v.get("videoId") and v.get("viewCountText"):
            out.append(
                _video(
                    v["videoId"],
                    _text(v.get("title")),
                    _text(v.get("viewCountText")),
                    _text(v.get("publishedTimeText")),
                    _text(v.get("ownerText")),
                    _text(v.get("lengthText")),
                )
            )
    return out


_LITTLE = set(
    "the a an of in on for and to is my best top new video videos how what why ka ki ke par me mein".split()
)


def trending(topic: str, n: int = 10, when: str = "month") -> list[dict[str, Any]]:
    """The videos on a topic that are taking off now: the most views a day since they came
    out, among those YouTube finds relevant. Sorted by views alone, a song or a game with
    the word in its title wins."""
    from concurrent.futures import ThreadPoolExecutor

    topic = topic.strip()[:120]
    relevant, viewed = _WHEN.get(when, _WHEN["month"])
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(
            lambda sp: _found(_page("/results", search_query=topic, sp=sp)),
            (relevant, viewed),
        )
    words = {
        w for w in re.findall(r"\w+", topic.lower()) if w not in _LITTLE and len(w) > 2
    }
    good = {v["id"]: v for v in first}
    for v in second:  # popular ones only if they really name the topic
        title = v["title"].lower()
        if (
            words
            and sum(w in title for w in words) >= max(1, len(words) - 1)
            and v["age"]
        ):
            good.setdefault(v["id"], v)
    ranked = sorted(
        good.values(), key=lambda v: v["views"] / days(v["age"]), reverse=True
    )
    if len(ranked) < n and when != "any":
        wider = {"today": "week", "week": "month", "month": "year", "year": "any"}[when]
        seen = {v["id"] for v in ranked}
        ranked += [v for v in trending(topic, n, wider) if v["id"] not in seen]
    if not ranked:
        raise NotFound(f"I found no videos about {topic}")
    return ranked[:n]


def find_channel(who: str) -> dict[str, str]:
    """A channel from its link, its @name, or the name as said."""
    who = who.strip()
    m = re.search(r"youtube\.com/((?:@|c/|channel/|user/)[^/?#\s]+)", who)
    path = f"/{m[1]}" if m else f"/{who}" if re.fullmatch(r"@[\w.-]{3,30}", who) else ""
    if not path:
        data = _page("/results", search_query=who[:100], sp="EgIQAg==")
        hits = [c for c in _walk(data, "channelRenderer") if c.get("channelId")]
        if not hits:
            raise NotFound(f"I couldn't find a channel called {who}")
        want = re.sub(r"\W+", "", who.lower())
        hit = next(
            (
                c
                for c in hits
                if re.sub(r"\W+", "", _text(c.get("title")).lower()) == want
            ),
            hits[0],
        )
        return {"name": _text(hit.get("title")), "path": f"/channel/{hit['channelId']}"}
    data = _page(f"{path}/videos")
    meta = next(_walk(data, "channelMetadataRenderer"), {})
    return {"name": meta.get("title", who), "path": path}


def _tab(path: str, tab: str) -> list[dict[str, Any]]:
    """One tab of a channel, sorted by YouTube's own "Popular" button."""
    data = _page(f"{path}/{tab}")
    if not any(
        t.get("selected") and tab in json.dumps(t.get("endpoint", {}))
        for t in _walk(data, "tabRenderer")
    ):
        return []  # a channel without that tab shows its front page instead
    chip = next(
        (c for c in _walk(data, "chipViewModel") if c.get("text") == "Popular"), None
    )
    token = next((c.get("token") for c in _walk(chip, "continuationCommand")), None)
    if token:
        r = httpx.post(
            f"{_BASE}/youtubei/v1/browse",
            json={
                "context": {
                    "client": {
                        "clientName": "WEB",
                        "clientVersion": "2.20261222.00.00",
                        "hl": "en",
                    }
                },
                "continuation": token,
            },
            headers=_HEADERS,
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
    out = []
    for v in _walk(data, "lockupViewModel"):
        parts = [
            _text(p.get("text"))
            for row in _walk(v.get("metadata"), "metadataParts")
            for p in row
        ]
        views = next((p for p in parts if "view" in p), "")
        age = next((p for p in parts if "ago" in p), "")
        length = next(
            (
                b.get("text", "")
                for b in _walk(v.get("contentImage"), "thumbnailBadgeViewModel")
                if ":" in b.get("text", "")
            ),
            "",
        )
        if v.get("contentId") and views:
            title = _text(next(_walk(v.get("metadata"), "title"), {}))
            out.append(_video(v["contentId"], title, views, age, "", length))
    for v in _walk(data, "shortsLockupViewModel"):
        ident = next((e.get("videoId") for e in _walk(v, "reelWatchEndpoint")), None)
        over = v.get("overlayMetadata", {})
        if ident:
            out.append(
                _video(
                    ident,
                    _text(over.get("primaryText")),
                    _text(over.get("secondaryText")),
                    "",
                    "",
                    "Short",
                    True,
                )
            )
    return out


def popular(who: str, n: int = 10) -> tuple[str, list[dict[str, Any]]]:
    """(channel name, its most viewed videos and Shorts)."""
    from concurrent.futures import ThreadPoolExecutor

    ch = find_channel(who)

    def one(tab: str) -> list[dict[str, Any]]:
        try:
            return _tab(ch["path"], tab)
        except (NotFound, httpx.HTTPError):
            return []

    with ThreadPoolExecutor(2) as pool:
        found = {v["id"]: v for tab in pool.map(one, ("videos", "shorts")) for v in tab}
    ranked = sorted(found.values(), key=lambda v: v["views"], reverse=True)[:n]
    if not ranked:
        raise NotFound(f"I found the channel {ch['name']}, but no videos on it")
    for v in ranked:
        v["channel"] = ch["name"]
    return ch["name"], ranked


def about(ident: str) -> dict[str, str]:
    """A video's own title and description."""
    r = httpx.get(
        f"{_BASE}/watch",
        params={"v": ident},
        headers=_HEADERS,
        cookies={"CONSENT": "YES+"},
        timeout=15,
    )
    out = {}
    for key, name in (("title", "title"), ("shortDescription", "description")):
        m = re.search(rf'"{key}":"((?:[^"\\]|\\.)*)"', r.text)
        out[name] = json.loads(f'"{m[1]}"') if m else ""
    return out
