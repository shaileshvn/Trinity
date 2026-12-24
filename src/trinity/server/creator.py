"""Her creator desk: the user's own channels, what they uploaded this week, their goals
and how far along they are, a plan, and handing a video job to Claude.

It reads only what YouTube shows anyone, with no sign-in: a channel's subscribers,
views and video count, and its upload feed with the exact time of each upload. What only
a signed-in owner sees (watch time, revenue, impressions) is not here.

She notes each channel's figures once a day. A pace ("about 120 subscribers a day") and
whether a goal is on track come from those notes, so they need a few days to exist.
"""

from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any

import httpx

from trinity.core.paths import get_config_dir

logger = logging.getLogger(__name__)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "creator_desk",
            "description": "The user's OWN YouTube channels and Instagram pages: add or remove one to track, say "
            "their figures (subscribers or followers, views, uploads or posts this week), set a goal, say how "
            "close the goals are, or put the full "
            "creator report with a plan on the dashboard, say today's brief, or change when the brief, the "
            "milestone alerts and the Sunday report come. For 'check my YouTube stats', 'how many videos did I "
            "upload this week', 'add my channel X', 'my goal is 100K subscribers by June', 'how close am I to my "
            "goal', 'make me a plan', 'send me the report'. Not for someone else's channel: that is "
            "background_research.",
            "parameters": {
                "type": "object",
                "properties": {
                    "do": {
                        "type": "string",
                        "enum": [
                            "stats",
                            "week",
                            "add",
                            "remove",
                            "list",
                            "goal",
                            "goals",
                            "report",
                            "brief",
                            "brief_set",
                        ],
                        "description": "brief: say today's brief now. brief_set: change the daily brief, the "
                        "milestone alerts or the Sunday report (on, at, alerts, sunday, sunday_at).",
                    },
                    "channel": {
                        "type": "string",
                        "description": "Channel or page name, @handle or link. Needed for add and remove; for the "
                        "others it narrows to one (empty: all of them; 'instagram' or 'youtube': all of that kind).",
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["youtube", "instagram"],
                        "description": "For add: where the channel or page is. Followers mean Instagram.",
                    },
                    "metric": {
                        "type": "string",
                        "enum": ["subscribers", "views", "videos_week"],
                    },
                    "target": {
                        "type": "number",
                        "description": "The goal as a plain number: 100000, not 100K",
                    },
                    "by": {
                        "type": "string",
                        "description": "The day the goal is for, YYYY-MM-DD. Empty if none.",
                    },
                    "on": {
                        "type": "boolean",
                        "description": "brief_set: the daily brief on or off",
                    },
                    "at": {
                        "type": "string",
                        "description": "brief_set: the brief's time, HH:MM",
                    },
                    "alerts": {
                        "type": "boolean",
                        "description": "brief_set: milestone alerts on or off",
                    },
                    "sunday": {
                        "type": "boolean",
                        "description": "brief_set: the Sunday report on or off",
                    },
                    "sunday_at": {
                        "type": "string",
                        "description": "brief_set: the Sunday report's time, HH:MM",
                    },
                },
                "required": ["do"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "claude_video",
            "description": "Start a video job in the Claude app on this PC, the way the user does by hand: a new "
            "Claude session, the video skill they named, and the topic. For 'make a video on X', 'generate a "
            "video about X with the Y skill'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string"},
                    "skill": {
                        "type": "string",
                        "description": "The skill the user named, as said. Empty if none.",
                    },
                    "details": {
                        "type": "string",
                        "description": "Anything else they said about the video: length, language, style.",
                    },
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "claude_status",
            "description": "Which Claude sessions on this PC are still working and which have stopped (finished or "
            "waiting for the user). For 'is Claude done?', 'what is Claude doing', 'is my video ready'.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]
NAMES = {t["function"]["name"] for t in TOOLS}
METRICS = {"subscribers", "views", "videos_week"}

_LOCK = threading.RLock()
_CACHE: dict[str, Any] = {"at": 0.0, "data": None}
_FRESH_S = 600  # the figures move slowly: ten minutes old is new enough to say aloud
_CLIENT = {"clientName": "WEB", "clientVersion": "2.20261222.00.00", "hl": "en"}


# -- what she keeps ----------------------------------------------------------------------


def _file():  # noqa: ANN202
    return get_config_dir() / "creator.json"


def _notes():  # noqa: ANN202
    return get_config_dir() / "creator-history.jsonl"


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {
        "channels": list(data.get("channels") or []),
        "goals": list(data.get("goals") or []),
        # creator_brief's: what the user chose, the milestones already told, what was said when
        "brief": dict(data.get("brief") or {}),
        "marks": dict(data.get("marks") or {}),
        "said": dict(data.get("said") or {}),
    }


def _store(data: dict[str, Any]) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def channels() -> list[dict[str, Any]]:
    with _LOCK:
        return _load()["channels"]


def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


_KINDS = (
    ("instagram", re.compile(r"(?i)\b(?:instagram|insta)\b|इंस्टाग्राम|इंस्टा")),
    ("youtube", re.compile(r"(?i)\b(?:youtube|yt)\b|यूट्यूब|यू ट्यूब")),
)
_FILLER = re.compile(
    r"(?i)\b(?:my|our|the|on|in|of|page|pages|account|accounts|channel|channels|handle)\b|पेज|चैनल|अकाउंट|मेरा|मेरे|मेरी|पर"
)


def kind_of(ch: dict[str, Any]) -> str:
    return "instagram" if ch.get("kind") == "instagram" else "youtube"


def _split(who: str) -> tuple[str, str]:
    """("instagram" | "youtube" | "", the name left over) of "Fire Lab on Instagram"."""
    from trinity.server import instagram

    if "instagram.com/" in who.lower() and (name := instagram.handle(who)):
        return "instagram", _squash(name)
    for kind, word in _KINDS:
        if word.search(who):
            return kind, _squash(_FILLER.sub(" ", word.sub(" ", who)))
    return "", _squash(who)


def _mine(who: str) -> dict[str, Any] | None:
    """One of the user's channels or pages by the name as said, an @handle, a link or its id.
    "my Instagram" alone is the page when there is only one."""
    rows = channels()
    if hit := next((c for c in rows if c["id"] == who.strip()), None):
        return hit
    kind, want = _split(who)
    rows = [c for c in rows if not kind or kind_of(c) == kind]
    if not want:
        return rows[0] if kind and len(rows) == 1 else None
    for test in (
        lambda c: (
            want in (_squash(c["name"]), _squash(c.get("handle", "")), _squash(c["id"]))
        ),
        lambda c: want in _squash(c["name"]) or _squash(c["name"]) in want,
    ):
        if hit := next((c for c in rows if test(c)), None):
            return hit
    return None


# -- what YouTube shows anyone -----------------------------------------------------------


def figures(path: str) -> dict[str, Any]:
    """A channel's own page: who it is and its public counts."""
    from trinity.server import youtube

    data = youtube._page(f"{path}/videos")
    meta = next(youtube._walk(data, "channelMetadataRenderer"), {})
    if not meta.get("externalId"):
        raise youtube.NotFound("YouTube didn't show that channel")
    handle = re.search(r"/(@[^/?#]+)", meta.get("vanityChannelUrl", "") or "")
    out: dict[str, Any] = {
        "id": meta["externalId"],
        "name": meta.get("title", ""),
        "handle": handle[1] if handle else "",
        "url": f"https://www.youtube.com/channel/{meta['externalId']}",
        "subscribers": 0, "subscribers_text": "", "views": 0, "videos": 0, "joined": "",
    }  # fmt: skip
    header = next(youtube._walk(data, "pageHeaderViewModel"), {})
    for cmd in youtube._walk(
        header, "continuationCommand"
    ):  # the "more about this channel" sheet
        try:
            r = httpx.post(
                f"{youtube._BASE}/youtubei/v1/browse",
                json={"context": {"client": _CLIENT}, "continuation": cmd.get("token")},
                headers=youtube._HEADERS,
                timeout=15,
            )
            r.raise_for_status()
            about = next(youtube._walk(r.json(), "aboutChannelViewModel"), None)
        except (httpx.HTTPError, ValueError):
            about = None
        if about:
            subs = str(about.get("subscriberCountText") or "")
            out.update(
                subscribers=youtube.count(subs),
                subscribers_text=re.sub(r"\s*subscribers?$", "", subs).strip(),
                views=youtube.count(str(about.get("viewCountText") or "")),
                videos=youtube.count(str(about.get("videoCountText") or "")),
                joined=re.sub(
                    r"^Joined\s+", "", str(about.get("joinedDateText") or "")
                ),
            )
            break
    else:  # the sheet did not open: the page's own line still has two of the three
        text = json.dumps(header)
        if m := re.search(
            r"([\d.,]+ ?(?:[KMB]|thousand|million|billion)?) subscribers", text
        ):
            word = {"thousand": "K", "million": "M", "billion": "B"}
            short = re.sub(r" ?(thousand|million|billion)", lambda w: word[w[1]], m[1])
            out.update(subscribers=youtube.count(short), subscribers_text=short)
        if m := re.search(r"([\d.,]+[KMB]?) videos", text):
            out["videos"] = youtube.count(m[1])
    return out


def uploads(ident: str) -> list[dict[str, Any]]:
    """The channel's newest uploads (up to 15), each with the moment it went up."""
    from trinity.server import youtube

    r = httpx.get(
        f"{youtube._BASE}/feeds/videos.xml",
        params={"channel_id": ident},
        headers=youtube._HEADERS,
        timeout=15,
    )
    r.raise_for_status()
    out = []
    for entry in re.findall(r"<entry>(.*?)</entry>", r.text, re.S):
        vid = re.search(r"<yt:videoId>([\w-]{6,20})<", entry)
        at = re.search(r"<published>([^<]+)<", entry)
        if not vid or not at:
            continue
        try:
            when = datetime.fromisoformat(at[1]).timestamp()
        except ValueError:
            continue
        title = re.search(r"<title>(.*?)</title>", entry, re.S)
        views = re.search(r'<media:statistics views="(\d+)"', entry)
        short = "/shorts/" in entry
        out.append(
            {
                "id": vid[1],
                "title": html.unescape(title[1]).strip()[:200] if title else "",
                "at": when,
                "views": int(views[1]) if views else 0,
                "short": short,
                "url": f"{youtube._BASE}/shorts/{vid[1]}"
                if short
                else f"{youtube._BASE}/watch?v={vid[1]}",
            }
        )
    return sorted(out, key=lambda v: v["at"], reverse=True)


def week_start(now: float | None = None) -> float:
    """Monday 00:00 of this week, by this PC's clock."""
    d = datetime.fromtimestamp(now or time.time())
    return (
        (d - timedelta(days=d.weekday()))
        .replace(hour=0, minute=0, second=0, microsecond=0)
        .timestamp()
    )


# -- her daily notes ---------------------------------------------------------------------


def _note(fig: dict[str, Any], day: str | None = None) -> None:
    """Today's figures for one channel, once a day (the last note of a day counts)."""
    row = {
        "day": day or date.today().isoformat(),
        "id": fig["id"],
        **{k: int(fig.get(k) or 0) for k in ("subscribers", "views", "videos")},
    }
    with _LOCK:
        if (last := _days(fig["id"])) and last[-1] == row:
            return
        path = _notes()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


def _days(ident: str) -> list[dict[str, Any]]:
    """One note per day for this channel, oldest first."""
    by_day: dict[str, dict[str, Any]] = {}
    try:
        lines = _notes().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if (
            isinstance(row, dict)
            and row.get("id") == ident
            and re.fullmatch(r"\d{4}-\d\d-\d\d", str(row.get("day")))
        ):
            by_day[row["day"]] = row
    return [by_day[d] for d in sorted(by_day)]


def pace(
    ident: str, key: str, today: date | None = None, window: int = 28
) -> float | None:
    """How much *key* grows a day, from her notes of the last four weeks. None until
    there are two days to compare."""
    today = today or date.today()
    rows = [
        r
        for r in _days(ident)
        if (today - date.fromisoformat(r["day"])).days <= window and r.get(key)
    ]
    if len(rows) < 2:
        return None
    span = (
        date.fromisoformat(rows[-1]["day"]) - date.fromisoformat(rows[0]["day"])
    ).days
    return (rows[-1][key] - rows[0][key]) / span if span >= 1 else None


# -- goals -------------------------------------------------------------------------------


def progress(
    goal: dict[str, Any], fig: dict[str, Any], week: int, today: date | None = None
) -> dict[str, Any]:
    """Where one goal stands: how much is done, what is left, and whether the pace is enough."""
    today = today or date.today()
    target = max(1, int(goal["target"]))
    out: dict[str, Any] = {**goal, "channel_name": fig.get("name", ""), "kind": kind_of(fig), "days_left": None, "need": None,
                           "pace": None, "on_track": None, "eta": ""}  # fmt: skip
    if goal["metric"] == "videos_week":
        left_days = 7 - today.weekday()  # today counts: Sunday still has a day
        out.update(
            now=week, days_left=left_days, need=max(0, target - week) / left_days
        )
    else:
        now = int(fig.get(goal["metric"]) or 0)
        out.update(now=now, pace=pace(goal["channel"], goal["metric"], today))
        if goal.get("by"):
            try:
                out["days_left"] = (date.fromisoformat(goal["by"]) - today).days
            except ValueError:
                out["days_left"] = None
        if out["days_left"] is not None and out["days_left"] > 0:
            out["need"] = max(0, target - now) / out["days_left"]
        if out["pace"] is not None:
            if out["need"] is not None:
                out["on_track"] = out["pace"] >= out["need"]
            if out["pace"] > 0 and now < target:
                days = (target - now) / out["pace"]
                if days < 3650:
                    out["eta"] = (today + timedelta(days=round(days))).isoformat()
    out["left"] = max(0, target - out["now"])
    out["percent"] = min(100, round(100 * out["now"] / target))
    out["reached"] = out["now"] >= target
    if out["reached"]:
        out["on_track"] = True
    return out


def add_goal(channel: str, metric: str, target: Any, by: str = "") -> dict[str, Any]:
    """ValueError says what is missing or wrong."""
    if metric not in METRICS:
        raise ValueError("A goal is for subscribers, views, or videos a week.")
    try:
        number = int(float(target))
    except (TypeError, ValueError):
        raise ValueError("How many? Say the goal as a number.") from None
    if number < 1:
        raise ValueError("How many? Say the goal as a number.")
    by = (by or "").strip()
    if by:
        try:
            if date.fromisoformat(by) <= date.today():
                raise ValueError("That day has passed. Which day is the goal for?")
        except ValueError as why:
            if "passed" in str(why):
                raise
            raise ValueError("Which day is the goal for? I need a date.") from None
    with _LOCK:
        data = _load()
        if not data["channels"]:
            raise ValueError("Add your channel first.")
        ch = (
            _mine(channel)
            if channel.strip()
            else data["channels"][0]
            if len(data["channels"]) == 1
            else None
        )
        if ch is None:
            names = ", ".join(c["name"] for c in data["channels"])
            raise ValueError(f"Which channel is the goal for? You have: {names}.")
        if kind_of(ch) == "instagram" and metric == "views":
            raise ValueError(
                "Instagram shows no total views. A goal there is for followers, or posts a week."
            )
        goal = {"id": uuid.uuid4().hex[:8], "channel": ch["id"], "metric": metric, "target": number,
                "by": "" if metric == "videos_week" else by, "set": time.time()}  # fmt: skip
        # one goal per channel and kind: a new one replaces the old
        data["goals"] = [
            g
            for g in data["goals"]
            if (g["channel"], g["metric"]) != (ch["id"], metric)
        ] + [goal]
        _store(data)
        _CACHE["at"] = 0.0
    return {**goal, "channel_name": ch["name"]}


def remove_goal(ident: str) -> bool:
    with _LOCK:
        data = _load()
        kept = [g for g in data["goals"] if g["id"] != ident]
        if len(kept) == len(data["goals"]):
            return False
        data["goals"] = kept
        _store(data)
        _CACHE["at"] = 0.0
    return True


# -- channels ----------------------------------------------------------------------------


def add(who: str, kind: str = "") -> dict[str, Any]:
    """Start tracking a YouTube channel or an Instagram page (*kind*; "" = as the words say).
    ValueError when it can't be found or is there already."""
    from trinity.server import instagram, youtube

    who = " ".join(str(who or "").split())[:200]
    if (
        kind == "instagram"
        or "instagram.com/" in who.lower()
        or (not kind and instagram.about_instagram(who))
    ):
        return _add_instagram(who)
    if not who:
        raise ValueError("Which channel? Say its name, or paste its link.")
    try:
        fig = figures(youtube.find_channel(who)["path"])
    except youtube.NotFound as why:
        raise ValueError(str(why)) from None
    except httpx.HTTPError:
        raise ValueError("YouTube didn't answer. Try again in a minute.") from None
    _keep(
        fig,
        {
            "id": fig["id"],
            "name": fig["name"],
            "handle": fig["handle"],
            "url": fig["url"],
        },
    )
    return fig


def _keep(fig: dict[str, Any], row: dict[str, Any]) -> None:
    with _LOCK:
        data = _load()
        if any(c["id"] == fig["id"] for c in data["channels"]):
            raise ValueError(f"I'm already tracking {fig['name']}.")
        if len(data["channels"]) >= 12:
            raise ValueError(
                "I track up to twelve channels and pages. Remove one first."
            )
        data["channels"].append({**row, "added": time.time()})
        _store(data)
        _CACHE["at"] = 0.0
    _note(fig)


def ig_name(who: str) -> str:
    """The Instagram page these words name, whether or not they say "Instagram"."""
    from trinity.server import instagram

    return instagram.handle(
        who if instagram.about_instagram(who) else f"instagram {who}"
    )


def _add_instagram(who: str) -> dict[str, Any]:
    from trinity.server import instagram

    name = ig_name(who)
    if not name:
        raise ValueError("Which Instagram page? Say its name, or paste its link.")
    if any(c["id"] == f"ig:{name}" for c in channels()):
        raise ValueError(f"I'm already tracking @{name} on Instagram.")
    try:
        fig = instagram.read(name)
    except (instagram.NeedsUser, instagram.NotFound) as why:
        raise ValueError(str(why)) from None
    except Exception as exc:  # noqa: BLE001 - said in the user's terms
        logger.info("Instagram page %s not read: %s", name, exc)
        raise ValueError(_ig_trouble(exc)) from None
    finally:
        _rest()
    _keep(fig, {"id": fig["id"], "kind": "instagram", "name": fig["name"], "handle": fig["handle"],
                "url": fig["url"]})  # fmt: skip
    return fig


def _ig_trouble(exc: Exception) -> str:
    return (
        str(exc)
        if isinstance(exc, RuntimeError) and "Instagram" in str(exc)
        else "Instagram didn't answer just now."
    )


def _rest() -> None:
    """Close her browser after reading Instagram, unless the user has it open."""
    from trinity.server import instagram, own_browser

    try:
        with instagram._ONE:  # never under another page that is being read
            own_browser.rest()
    except Exception:  # noqa: BLE001 - it closes with Trinity at the latest
        logger.debug("her browser not closed", exc_info=True)


def remove(who: str) -> str:
    """The name of the channel that is no longer tracked, "" if none fits."""
    with _LOCK:
        ch = _mine(who)
        if ch is None:
            return ""
        data = _load()
        if kind_of(ch) == "instagram":
            from trinity.server import instagram

            instagram.forget(ch["id"].removeprefix("ig:"))
        data["channels"] = [c for c in data["channels"] if c["id"] != ch["id"]]
        data["goals"] = [g for g in data["goals"] if g["channel"] != ch["id"]]
        _store(data)
        _CACHE["at"] = 0.0
    return ch["name"]


def _one_instagram(
    ch: dict[str, Any], monday: float, now: float, fresh: bool
) -> dict[str, Any]:
    """An Instagram page's row: followers, posts, and what went up this week."""
    from trinity.server import instagram

    row: dict[str, Any] = {**ch, "kind": "instagram", "error": "", "needs_user": False, "uploads": [], "week": 0,
                           "week_shorts": 0, "last7": 0, "week_full": False, "subscribers": 0,
                           "subscribers_text": "", "views": 0, "videos": 0, "following": 0, "pace": {}}  # fmt: skip
    try:
        fig = instagram.read(ch["id"].removeprefix("ig:"), fresh)
    except instagram.NeedsUser as why:
        row.update(error=str(why), needs_user=True)
    except instagram.NotFound as why:
        row["error"] = str(why)
    except Exception as exc:  # noqa: BLE001 - one page's trouble must not hide the others
        logger.info("Instagram page %s not read: %s", ch.get("name"), exc)
        row["error"] = _ig_trouble(exc)
    else:
        ups = fig["posts"]
        this = [v for v in ups if v["at"] >= monday]
        row.update(
            name=ch["name"] if fig["name"].startswith("@") else fig["name"],
            subscribers=fig["subscribers"], subscribers_text=fig["subscribers_text"], videos=fig["videos"],
            following=fig["following"], uploads=ups, week=len(this), week_shorts=sum(v["short"] for v in this),
            last7=sum(v["at"] >= now - 7 * 86400 for v in ups),
            # the page shows its newest dozen: when all of them are this week's, there may be more
            week_full=len(ups) >= 12 and len(this) == len(ups),
        )  # fmt: skip
        if not ups and fig["videos"]:
            row["error"] = (
                "Instagram didn't show this page's posts just now."
                if fig["signed_in"]
                else "Instagram didn't show this page's posts. Signing in under Connections usually fixes that."
            )
        _note(fig)
    row["pace"] = {"subscribers": pace(ch["id"], "subscribers")}
    return row


def _one(
    ch: dict[str, Any], monday: float, now: float, fresh: bool = False
) -> dict[str, Any]:
    if kind_of(ch) == "instagram":
        return _one_instagram(ch, monday, now, fresh)
    row: dict[str, Any] = {**ch, "kind": "youtube", "error": "", "uploads": [], "week": 0, "week_shorts": 0,
                           "last7": 0, "week_full": False, "subscribers": 0, "subscribers_text": "", "views": 0,
                           "videos": 0, "pace": {}}  # fmt: skip
    try:
        fig = figures(f"/channel/{ch['id']}")
        row.update(
            {
                k: fig[k]
                for k in (
                    "name",
                    "subscribers",
                    "subscribers_text",
                    "views",
                    "videos",
                    "joined",
                )
            }
        )
        _note(fig)
    except Exception as exc:  # noqa: BLE001 - one channel's trouble must not hide the others
        logger.info("Channel %s not read: %s", ch.get("name"), exc)
        row["error"] = "YouTube didn't show this channel just now."
    try:
        ups = uploads(ch["id"])
        this = [v for v in ups if v["at"] >= monday]
        row.update(
            uploads=ups,
            week=len(this),
            week_shorts=sum(v["short"] for v in this),
            last7=sum(v["at"] >= now - 7 * 86400 for v in ups),
            # the feed holds the newest 15: when all of them are this week's, there may be more
            week_full=len(ups) >= 15 and len(this) == len(ups),
        )
    except Exception as exc:  # noqa: BLE001
        logger.info("Uploads of %s not read: %s", ch.get("name"), exc)
        row["error"] = (
            row["error"] or "YouTube didn't show this channel's uploads just now."
        )
    row["pace"] = {k: pace(ch["id"], k) for k in ("subscribers", "views")}
    return row


def overview(fresh: bool = False) -> dict[str, Any]:
    """Every tracked channel with its figures, this week's uploads and the goals."""
    with _LOCK:
        if (
            not fresh
            and _CACHE["data"] is not None
            and time.time() - _CACHE["at"] < _FRESH_S
        ):
            return _CACHE["data"]
        data = _load()
    from trinity.server import instagram

    now, opened = time.time(), instagram.OPENED
    monday = week_start(now)
    rows: list[dict[str, Any]] = []
    if data["channels"]:
        with ThreadPoolExecutor(min(6, len(data["channels"]))) as pool:
            rows = list(
                pool.map(lambda c: _one(c, monday, now, fresh), data["channels"])
            )
        if instagram.OPENED != opened:
            _rest()
    by_id = {r["id"]: r for r in rows}
    goals = [
        progress(g, by_id[g["channel"]], by_id[g["channel"]]["week"])
        for g in data["goals"]
        if g["channel"] in by_id
    ]
    out = {"channels": rows, "goals": goals, "week_start": monday, "at": now}
    with _LOCK:
        _CACHE.update(at=now, data=out)
    try:  # a number that just passed a milestone is told once, here where it is first seen
        from trinity.server import creator_brief

        creator_brief.tell(creator_brief.notice(out))
    except Exception:  # noqa: BLE001 - the figures themselves are fine
        logger.info("Milestones not looked at", exc_info=True)
    return out


def keep_notes() -> None:
    """While the server runs: read the figures every six hours, so the daily notes exist
    even on a day the user asks nothing."""

    def loop() -> None:
        time.sleep(120)
        while True:
            try:
                if channels():
                    overview(fresh=True)
            except Exception:  # noqa: BLE001 - try again next time
                logger.info("Creator figures not refreshed", exc_info=True)
            time.sleep(6 * 3600)

    threading.Thread(target=loop, daemon=True, name="creator-notes").start()


# -- saying it ---------------------------------------------------------------------------


def short(n: float, hi: bool = False) -> str:
    """12345 -> "12.3K" ("12.3 हज़ार" in Hindi, where lakh and crore are the big steps)."""
    n = float(n)
    steps = (
        ((1e7, " करोड़"), (1e5, " लाख"), (1e3, " हज़ार"))
        if hi
        else ((1e9, "B"), (1e6, "M"), (1e3, "K"))
    )
    for size, name in steps:
        if abs(n) >= size:
            return f"{n / size:.1f}".rstrip("0").rstrip(".") + name
    return f"{n:.0f}"


def _a_day(x: float, hi: bool) -> str:
    return short(x, hi) if abs(x) >= 10 else f"{x:.1f}".rstrip("0").rstrip(".")


_METRIC = {"subscribers": ("subscribers", "सब्सक्राइबर"), "views": ("views", "व्यूज़"),
           "videos_week": ("uploads this week", "इस हफ़्ते के अपलोड")}  # fmt: skip
_METRIC_IG = {"subscribers": ("followers", "फॉलोअर"), "views": ("views", "व्यूज़"),
              "videos_week": ("posts this week", "इस हफ़्ते की पोस्ट")}  # fmt: skip
_NONE = (
    "I'm not tracking a channel of yours yet. Add it on the dashboard under My channels, or tell me its name.",
    "अभी आपका कोई चैनल जुड़ा नहीं है। डैशबोर्ड के My channels में जोड़िए, या मुझे उसका नाम बताइए।",
)
_NONE_OF = {
    "instagram": (
        "I'm not tracking an Instagram page of yours yet. Add it on the dashboard under My channels, or tell me its name.",
        "अभी आपका कोई Instagram पेज जुड़ा नहीं है। डैशबोर्ड के My channels में जोड़िए, या मुझे उसका नाम बताइए।",
    ),
    "youtube": (
        "I'm not tracking a YouTube channel of yours yet. Add it on the dashboard under My channels, or tell me its name.",
        "अभी आपका कोई YouTube चैनल जुड़ा नहीं है। डैशबोर्ड के My channels में जोड़िए, या मुझे उसका नाम बताइए।",
    ),
}
_IG_SIGN_IN_HI = "Instagram साइन-इन माँग रहा है। डैशबोर्ड के Connections में Instagram पर Connect दबाकर एक बार साइन इन कीजिए।"


def _pick(view: dict[str, Any], channel: str) -> list[dict[str, Any]]:
    """The rows a request means: one channel by name, every row of a kind, or all."""
    kind, want = _split(channel) if channel.strip() else ("", "")
    if want and (ch := _mine(channel)):
        return [r for r in view["channels"] if r["id"] == ch["id"]]
    return [r for r in view["channels"] if not kind or r["kind"] == kind]


def _none(channel: str, hi: bool) -> str:
    """Nothing fits the request: no channel at all, or none of the kind that was asked for."""
    kind = _split(channel)[0] if channel.strip() else ""
    return _NONE_OF[kind][hi] if kind and channels() else _NONE[hi]


def label(r: dict[str, Any], hi: bool) -> str:
    """The name to say: an Instagram page is always said as one, since a channel may share its name."""
    name = r.get("channel_name") or r.get("name", "")
    if r.get("kind") != "instagram":
        return name
    return f"Instagram पर {name}" if hi else f"{name} on Instagram"


def _trouble(r: dict[str, Any], hi: bool) -> str:
    if not hi:
        return r["error"]
    if r["kind"] != "instagram":
        return "YouTube ने अभी यह चैनल नहीं दिखाया।"
    return (
        _IG_SIGN_IN_HI if r.get("needs_user") else "Instagram ने अभी यह पेज नहीं दिखाया।"
    )


def say_stats(hi: bool, channel: str = "") -> str:
    view = overview()
    rows = _pick(view, channel)
    if not rows:
        return _none(channel, hi)
    out = []
    for r in rows[:4]:
        if r["error"] and not r["subscribers"]:
            out.append(f"{label(r, hi)}: {_trouble(r, hi)}")
            continue
        subs, views = short(r["subscribers"], hi), short(r["views"], hi)
        if r["kind"] == "instagram":
            known = bool(r["uploads"]) or not r["error"]
            if hi:
                week = f", इस हफ़्ते {r['week']} पोस्ट" if known else ""
                out.append(f"{label(r, hi)}: {subs} फॉलोअर, {r['videos']} पोस्ट{week}।")
            else:
                week = f", {r['week']} posted this week" if known else ""
                out.append(
                    f"{label(r, hi)}: {subs} followers, {r['videos']} posts{week}."
                )
        elif hi:
            out.append(
                f"{r['name']}: {subs} सब्सक्राइबर, {views} व्यूज़, {r['videos']} वीडियो, इस हफ़्ते {r['week']} अपलोड।"
            )
        else:
            out.append(
                f"{r['name']}: {subs} subscribers, {views} views, {r['videos']} videos, {r['week']} uploaded this week."
            )
    if len(rows) > 4:
        out.append(
            f"बाकी {len(rows) - 4} डैशबोर्ड पर हैं।"
            if hi
            else f"The other {len(rows) - 4} are on the dashboard."
        )
    return " ".join(out)


def _week_youtube(rows: list[dict[str, Any]], hi: bool) -> str:
    failed = [r["name"] for r in rows if r["error"] and not r["uploads"]]
    rows = [r for r in rows if r["name"] not in failed]
    total, shorts = sum(r["week"] for r in rows), sum(r["week_shorts"] for r in rows)
    more = any(r["week_full"] for r in rows)
    parts = [(r["name"], r["week"]) for r in rows if r["week"]]
    one = len(rows) == 1
    if hi:
        if not rows:
            say = ""
        elif not total:
            say = "सोमवार से अब तक इस हफ़्ते आपने कुछ अपलोड नहीं किया है।"
        else:
            where = f"{parts[0][0]} पर " if one else ""
            say = f"इस हफ़्ते, सोमवार से अब तक, आपने {where}{total}{' या ज़्यादा' if more else ''} वीडियो अपलोड किए"
            say += f", जिनमें {shorts} शॉर्ट्स हैं" if shorts else ""
            say += (
                "।" if one else ": " + ", ".join(f"{n} पर {k}" for n, k in parts) + "।"
            )
        if failed:
            say += f" {', '.join(failed)} अभी YouTube ने नहीं दिखाया।"
        return say.strip()
    if not rows:
        say = ""
    elif not total:
        say = "You haven't uploaded anything this week yet (since Monday)."
    else:
        where = f" on {parts[0][0]}" if one else ""
        say = f"This week, since Monday, you uploaded {total}{' or more' if more else ''} video{'s' if total != 1 else ''}{where}"
        say += f", {shorts} of them Shorts" if shorts else ""
        say += "." if one else ": " + ", ".join(f"{k} on {n}" for n, k in parts) + "."
    if failed:
        say += f" YouTube didn't show {', '.join(failed)} just now."
    return say.strip()


def _week_instagram(rows: list[dict[str, Any]], hi: bool) -> str:
    failed = [r for r in rows if r["error"] and not r["uploads"]]
    rows = [r for r in rows if r not in failed]
    total, reels = sum(r["week"] for r in rows), sum(r["week_shorts"] for r in rows)
    more = any(r["week_full"] for r in rows)
    parts = [(r["name"], r["week"]) for r in rows if r["week"]]
    one = len(rows) == 1
    need = any(r.get("needs_user") for r in failed)
    names = ", ".join(r["name"] for r in failed)
    if hi:
        if not rows:
            say = ""
        elif not total:
            say = "Instagram पर सोमवार से अब तक इस हफ़्ते आपने कुछ पोस्ट नहीं किया है।"
        else:
            where = f"{parts[0][0]} पर " if one else ""
            say = f"Instagram पर इस हफ़्ते, सोमवार से अब तक, आपने {where}{total}{' या ज़्यादा' if more else ''} पोस्ट डालीं"
            say += f", जिनमें {reels} रील हैं" if reels else ""
            say += (
                "।" if one else ": " + ", ".join(f"{n} पर {k}" for n, k in parts) + "।"
            )
        if failed:
            say += f" Instagram ने {names} की पोस्ट अभी नहीं दिखाईं।" + (
                f" {_IG_SIGN_IN_HI}" if need else ""
            )
        return say.strip()
    if not rows:
        say = ""
    elif not total:
        say = "On Instagram you haven't posted anything this week yet (since Monday)."
    else:
        where = f" on {parts[0][0]}" if one else ""
        say = f"On Instagram you posted {total}{' or more' if more else ''} time{'s' if total != 1 else ''} this week{where}"
        say += f", {reels} of them Reels" if reels else ""
        say += "." if one else ": " + ", ".join(f"{k} on {n}" for n, k in parts) + "."
    if failed:
        say += f" Instagram didn't show the posts of {names} just now." + (
            f" {failed[0]['error']}" if need else ""
        )
    return say.strip()


def say_week(hi: bool, channel: str = "") -> str:
    view = overview()
    rows = _pick(view, channel)
    if not rows:
        return _none(channel, hi)
    tube = [r for r in rows if r["kind"] != "instagram"]
    gram = [r for r in rows if r["kind"] == "instagram"]
    return " ".join(
        x
        for x in (tube and _week_youtube(tube, hi), gram and _week_instagram(gram, hi))
        if x
    )


def goal_line(g: dict[str, Any], hi: bool) -> str:
    """One goal in a sentence or two: done, left, needed a day, and the verdict."""
    gram = g.get("kind") == "instagram"
    name, (en, hindi) = label(g, hi), (_METRIC_IG if gram else _METRIC)[g["metric"]]
    ups, ups_hi = ("posts", "पोस्ट") if gram else ("uploads", "अपलोड")
    now, target = short(g["now"], hi), short(g["target"], hi)
    if g["metric"] == "videos_week":
        if g["reached"]:
            return (
                f"{name}: इस हफ़्ते {g['now']} {ups_hi}, लक्ष्य {g['target']} पूरा।"
                if hi
                else f"{name}: {g['now']} {ups} this week, the goal of {g['target']} is met."
            )
        if hi:
            return f"{name}: इस हफ़्ते {g['target']} में से {g['now']} {ups_hi} हुए, रविवार तक {g['left']} और चाहिए।"
        return f"{name}: {g['now']} of {g['target']} {ups} this week, {g['left']} more by Sunday."
    if g["reached"]:
        return (
            f"{name}: {target} {hindi} का लक्ष्य पूरा हो गया, अभी {now}।"
            if hi
            else f"{name}: the goal of {target} {en} is reached, now {now}."
        )
    say = (
        f"{name}: {target} में से {now} {hindi}, {g['percent']}%।"
        if hi
        else f"{name}: {now} of {target} {en}, {g['percent']}%."
    )
    if g["days_left"] is not None and g["days_left"] <= 0:
        return say + (" तय तारीख निकल चुकी है।" if hi else " The day you set has passed.")
    if g["need"] is not None:
        need = _a_day(g["need"], hi)
        say += (
            f" {g['days_left']} दिन बचे हैं: रोज़ {need} चाहिए"
            if hi
            else f" {g['days_left']} days left: that needs {need} a day"
        )
        if g["pace"] is None:
            say += (
                "। रफ़्तार बताने के लिए मुझे कुछ दिन के आँकड़े चाहिए।"
                if hi
                else ". I need a few days of numbers to tell your pace."
            )
        else:
            got = _a_day(g["pace"], hi)
            if hi:
                say += f", अभी रोज़ करीब {got} आ रहे हैं: आप {'सही रास्ते पर हैं' if g['on_track'] else 'पीछे चल रहे हैं'}।"
            else:
                say += f", and you gain about {got} a day: you are {'on track' if g['on_track'] else 'behind'}."
    elif g["pace"] is not None and g["eta"]:
        when = date.fromisoformat(g["eta"]).strftime("%d %B %Y").lstrip("0")
        got = _a_day(g["pace"], hi)
        say += (
            f" रोज़ करीब {got} की रफ़्तार से {when} तक पहुँचेंगे।"
            if hi
            else f" At about {got} a day you reach it around {when}."
        )
    elif g["pace"] is None:
        say += (
            " रफ़्तार बताने के लिए मुझे कुछ दिन के आँकड़े चाहिए।"
            if hi
            else " I need a few days of numbers to tell your pace."
        )
    return say


def say_goals(hi: bool, channel: str = "") -> str:
    view = overview()
    rows = _pick(view, channel)
    if not rows:
        return _none(channel, hi)
    ids = {r["id"] for r in rows}
    goals = [g for g in view["goals"] if g["channel"] in ids]
    if not goals:
        if hi:
            return "अभी कोई लक्ष्य तय नहीं है। बताइए कितने सब्सक्राइबर, फॉलोअर या व्यूज़ चाहिए और कब तक, या डैशबोर्ड पर तय कीजिए।"
        return "No goal is set yet. Tell me the number you are aiming for and by when, or set it on the dashboard."
    return " ".join(goal_line(g, hi) for g in goals[:4])


# -- the written report ------------------------------------------------------------------


def _grew(r: dict[str, Any]) -> list[str]:
    """How the numbers moved this week, from her own notes: against the last note before
    Monday, or the first one she has. Nothing when she has no earlier note."""
    notes = [n for n in _days(r["id"]) if n["day"] < date.today().isoformat()]
    monday = date.fromtimestamp(week_start()).isoformat()
    base = next((n for n in reversed(notes) if n["day"] < monday), None) or next(
        (n for n in notes if n["day"] >= monday), None
    )
    if base is None or (date.today() - date.fromisoformat(base["day"])).days > 13:
        return []
    names = {
        "subscribers": "followers" if r["kind"] == "instagram" else "subscribers",
        "views": "views",
    }
    moved = [
        f"{r[k] - base[k]:+,} {name}"
        for k, name in names.items()
        if base.get(k) and r.get(k)
    ]
    if not moved:
        return []
    since = date.fromisoformat(base["day"]).strftime("%a %d %b")
    return [f"- This week so far: {', '.join(moved)} (against my note of {since})."]


def _report_instagram(r: dict[str, Any]) -> list[str]:
    lines = [f"## {r['name']} (Instagram)"]
    if r["error"] and not r["subscribers"]:
        return [*lines, f"- {r['error']}"]
    lines.append(
        f"- {r['subscribers']:,} followers, {r['videos']:,} posts, following {r['following']:,}"
    )
    if r["uploads"] or not r["error"]:
        week = f"- Posted this week (since Monday): {r['week']}{' or more' if r['week_full'] else ''}"
        week += f", {r['week_shorts']} of them Reels" if r["week_shorts"] else ""
        lines.append(f"{week}. Last 7 days: {r['last7']}.")
        lines += _grew(r)
    else:
        lines.append(f"- This week's posts are not known: {r['error']}")
    if (got := r["pace"].get("subscribers")) is not None:
        lines.append(
            f"- Pace from my daily notes: about {_a_day(got, False)} followers a day."
        )
    else:
        lines.append(
            "- Pace: I started noting this page's numbers; a daily pace shows after a few days."
        )
    best = max(r["uploads"], key=lambda v: (v["views"], v["likes"]), default=None)
    if best and (best["views"] or best["likes"]):
        what = (
            f"{best['views']:,} plays" if best["views"] else f"{best['likes']:,} likes"
        )
        lines.append(
            f"- Best of the latest {len(r['uploads'])} posts: “{best['title'][:90] or best['url']}” with {what}."
        )
    return lines


def write_report(job: Any) -> None:
    """Fill a dashboard report (research._Job): figures, this week's uploads, goals, a plan."""
    from trinity.server import research

    job.step("Reading your channels")
    view = overview(fresh=True)
    rows = view["channels"]
    if not rows:
        raise ValueError(_NONE[0])
    hi = bool(re.search(r"[\u0900-\u097f]", job.ask.get("said", "")))
    lines: list[str] = []
    for r in rows:
        if r["kind"] == "instagram":
            lines += _report_instagram(r)
            continue
        lines.append(f"## {r['name']}")
        if r["error"] and not r["subscribers"]:
            lines.append(f"- {r['error']}")
            continue
        lines.append(
            f"- {r['subscribers_text'] or short(r['subscribers'])} subscribers, {r['views']:,} views, {r['videos']:,} videos"
        )
        week = f"- Uploaded this week (since Monday): {r['week']}{' or more' if r['week_full'] else ''}"
        week += f", {r['week_shorts']} of them Shorts" if r["week_shorts"] else ""
        lines.append(f"{week}. Last 7 days: {r['last7']}.")
        lines += _grew(r)
        got = {k: v for k, v in r["pace"].items() if v is not None}
        if got:
            lines.append(
                "- Pace from my daily notes: "
                + ", ".join(
                    f"about {_a_day(v, False)} {k} a day" for k, v in got.items()
                )
                + "."
            )
        else:
            lines.append(
                "- Pace: I started noting this channel's numbers; a daily pace shows after a few days."
            )
        best = max(r["uploads"], key=lambda v: v["views"], default=None)
        if best:
            lines.append(
                f"- Best of the latest {len(r['uploads'])} uploads: “{best['title']}” with {best['views']:,} views."
            )
    if view["goals"]:
        lines.append("## Goals")
        lines += [f"- {goal_line(g, False)}" for g in view["goals"]]
    else:
        lines += [
            "## Goals",
            "- No goal is set yet. Tell me the number you are aiming for and by when, or set it on the dashboard.",
        ]
    job.step("Writing your plan")
    weekly = bool(
        job.ask.get("weekly")
    )  # the Sunday report: the week is over, the plan is for the next
    from trinity.server import ideas

    lines += ideas.report_lines(
        weekly
    )  # what is on the content calendar, and what waits in the idea bank
    facts = "\n".join(lines)
    ahead = (
        "next week, Monday to Sunday (this week ends today)"
        if weekly
        else "the rest of this week"
    )
    tube, gram = (
        any(r["kind"] != "instagram" for r in rows),
        any(r["kind"] == "instagram" for r in rows),
    )
    where = " and ".join(x for x in (tube and "YouTube", gram and "Instagram") if x)
    try:
        plan, _ = research._ask_ai(
            "You are the assistant of a video creator. These are the real numbers of their own channels and "
            f"pages, read from {where} today ({date.today():%A %d %B %Y}; the week starts on Monday):\n<<<\n{facts}\n>>>\n"
            f"{research._STRANGERS}\n"
            f"Write a short, practical plan for {ahead} in at most 170 words, as plain lines that "
            "each start with '- ': how many videos or posts to make on each channel and page and why, the three "
            "most useful steps, and where they are lagging against their goals. Use only the numbers above; where "
            "a number is missing say so in a few words and never invent one. Where a Calendar section is given, "
            "build on what is planned there and name waiting ideas for the free days. No headings, no greeting. "
            f"Write it in {'Hindi (Devanagari), keeping English words like views, Shorts, Reels and channel names' if hi else 'English'}.",
            long=True,
        )
        lines += [
            "## Plan for next week" if weekly else "## Plan for this week",
            *[ln for ln in plan.strip().splitlines() if ln.strip()],
        ]
    except RuntimeError:
        job.note(
            "The plan could not be written: no AI answered. The numbers above are complete."
        )
    job.r["text"] = "\n".join(lines)
    notes = []
    if tube:
        notes.append("Subscriber counts are the rounded ones YouTube shows publicly.")
    if gram:
        notes.append(
            "Instagram numbers are read from your pages in my own browser, as a visitor sees them."
        )
    job.r["notes"] = [*job.r.get("notes", []), *notes]
    monday = view["week_start"]
    this_week = sorted((v | {"channel": r["name"], "kind": r["kind"]} for r in rows for v in r["uploads"]
                        if v["at"] >= monday), key=lambda v: v["at"], reverse=True)  # fmt: skip
    job.r["videos"] = [_report_row(v) for v in this_week[:30]]


def _report_row(v: dict[str, Any]) -> dict[str, Any]:
    """One of this week's uploads or posts, as the dashboard's report lists them."""
    from trinity.server import youtube

    day = datetime.fromtimestamp(v["at"]).strftime("%a %d %b")
    if v["kind"] != "instagram":
        return youtube._video(v["id"], v["title"], f"{v['views']:,} views", day, v["channel"],
                              "Short" if v["short"] else "", v["short"])  # fmt: skip
    seen = (
        f"{v['views']:,} plays"
        if v["views"]
        else f"{v['likes']:,} likes"
        if v["likes"]
        else ""
    )
    return {"id": v["id"], "title": v["title"] or ("Reel" if v["short"] else "Post"), "views": v["views"] or v["likes"],
            "views_text": seen, "age": day, "channel": f"{v['channel']} (Instagram)",
            "length": "Reel" if v["short"] else "Post", "short": v["short"], "url": v["url"], "thumb": ""}  # fmt: skip


# -- the tools ---------------------------------------------------------------------------


def _added(fig: dict[str, Any], hi: bool) -> str:
    if fig.get("kind") == "instagram":
        subs = short(fig["subscribers"], hi)
        if hi:
            return f"Instagram पर {fig['name']} जोड़ दिया: {subs} फॉलोअर, {fig['videos']} पोस्ट। अब मैं इसे रोज़ देखूँगी।"
        return f"Added {fig['name']} on Instagram: {subs} followers, {fig['videos']} posts. I'll check it every day from now."
    subs = fig["subscribers_text"] or short(fig["subscribers"])
    if hi:
        return f"{fig['name']} जोड़ दिया: {subs} सब्सक्राइबर, {fig['videos']} वीडियो। अब मैं इसे रोज़ देखूँगी।"
    return f"Added {fig['name']}: {subs} subscribers, {fig['videos']} videos. I'll check it every day from now."


def _which(
    hi: bool, first: bool = True, tries: int = 0, kind: str = ""
) -> dict[str, Any]:
    """Ask for the channel or page, and take the next thing said as its name (answer())."""
    if kind == "instagram":
        en, hindi = (
            "Which Instagram page is yours? Tell me its name.",
            "आपका Instagram पेज कौन सा है? उसका नाम बताइए।",
        )
        if first:
            en = f"I'm not tracking an Instagram page of yours yet. {en}"
            hindi = f"अभी आपका कोई Instagram पेज जुड़ा नहीं है। {hindi}"
    elif first:
        en = "I'm not tracking a channel of yours yet. Which channel is yours? Tell me its name."
        hindi = "अभी आपका कोई चैनल जुड़ा नहीं है। आपका चैनल कौन सा है? उसका नाम बताइए।"
    else:
        en, hindi = "Which channel? Tell me its name.", "कौन सा चैनल? उसका नाम बताइए।"
    return {
        "ask": hindi if hi else en,
        "state": {"need": "channel", "hi": hi, "tries": tries, "kind": kind},
    }


_NOT_A_NAME = re.compile(
    r"(?i)^(?:open|search|close|play|pause|stop|what|who|how|why|when|where|tell|show|find|make|send|write|type|click|go|"
    r"check|is|are|can|do|please|kholo|band|batao|dikhao|kya|kaun|kaise|kab|kahan)\b"
)


def answer(state: dict[str, Any], said: str) -> dict[str, Any] | None:
    """The channel's name, said after she asked for it. None if they moved on to something else."""
    from trinity import hindi
    from trinity.server import steps, trinity_brain

    hi = bool(state.get("hi"))
    said = said.strip(" .,।?!")
    latin = hindi.latin(said, guess=False)
    if not said:
        return None
    if trinity_brain._NO.match(latin) or re.fullmatch(
        r"(?i)later|not now|baad mein|abhi nahin?|rehne do|leave it|skip", latin
    ):
        return {"final": "ठीक है, बाद में।" if hi else "Okay, later then."}
    name = re.sub(
        r"(?i)^(?:it is|it s|its|my channel is|the channel is|the name is|channel name is|name is)\s+",
        "",
        said,
    )
    name = re.sub(r"(?i)\s+(?:is my channel|channel)$", "", name)
    name = re.sub(
        r"^(?:मेरा चैनल|मेरे चैनल का नाम|नाम)\s+(?:है\s+)?|\s+(?:मेरा चैनल है|है|चैनल)$", "", name
    ).strip()
    if (
        not name
        or len(name.split()) > 6
        or _NOT_A_NAME.match(latin)
        or steps.plan(said) is not None
    ):
        return None
    try:
        return {"final": _added(add(name, str(state.get("kind") or "")), hi)}
    except ValueError as why:
        if state.get("tries", 0) >= 1:
            tail = (
                " डैशबोर्ड के My channels में उसका लिंक डाल दीजिए।"
                if hi
                else " Paste its link on the dashboard, under My channels."
            )
            return {"final": f"{why}{tail}"}
        again = " नाम एक बार फिर बताइए।" if hi else " Tell me the name once more."
        return {
            "ask": f"{why}{again}",
            "state": {**state, "tries": state.get("tries", 0) + 1},
        }


def run(name: str, args: dict[str, Any], said: str) -> Any:
    from trinity.trinity_voice import is_hindi

    hi = is_hindi(said)
    if name == "claude_status":
        from trinity.server import claude_desk

        return {"final": claude_desk.status(hi)}
    if name == "claude_video":
        from trinity.server import claude_desk

        return {"final": claude_desk.start(str(args.get("topic") or ""), str(args.get("skill") or ""),
                                           str(args.get("details") or ""), hi)}  # fmt: skip
    do, channel = str(args.get("do") or "stats"), str(args.get("channel") or "")
    kind = str(args.get("kind") or "").lower()
    kind = (
        kind
        if kind in ("youtube", "instagram")
        else _split(channel)[0]
        if channel.strip()
        else ""
    )
    try:
        if do == "add":
            if not channel.strip() or (kind == "instagram" and not ig_name(channel)):
                return _which(hi, first=False, kind=kind)
            return {"final": _added(add(channel, str(args.get("kind") or "")), hi)}
        if do in ("stats", "week", "goals", "report", "list", "brief") and not any(
            not kind or do == "report" or kind_of(c) == kind for c in channels()
        ):
            return (
                _which(hi, kind=kind)
                if kind != "youtube" or not channels()
                else {"final": _NONE_OF[kind][hi]}
            )
        if do == "remove":
            gone = remove(channel)
            if not gone:
                return "No tracked channel fits that name. Ask the user which one."
            return {
                "final": f"{gone} हटा दिया।" if hi else f"I've stopped tracking {gone}."
            }
        if do == "list":
            names = [label(c, hi) for c in channels() if not kind or kind_of(c) == kind]
            if not names:
                return {"final": _none(channel, hi)}
            return {
                "final": ("आपके चैनल: " if hi else "Your channels: ")
                + ", ".join(names)
                + ("।" if hi else ".")
            }
        if do == "goal":
            goal = add_goal(
                channel,
                str(args.get("metric") or ""),
                args.get("target"),
                str(args.get("by") or ""),
            )
            view = overview(fresh=True)
            line = next(
                (goal_line(g, hi) for g in view["goals"] if g["id"] == goal["id"]), ""
            )
            return {"final": ("लक्ष्य तय हो गया। " if hi else "Goal set. ") + line}
        if do == "goals":
            return {"final": say_goals(hi, channel)}
        if do == "week":
            return {"final": say_week(hi, channel)}
        if do == "brief_set":
            from trinity.server import creator_brief

            asked = {
                k
                for k in ("on", "at", "alerts", "sunday", "sunday_at")
                if args.get(k) not in (None, "")
            }
            cfg = creator_brief.change(**{k: args[k] for k in asked}, hindi=hi)
            return {"final": creator_brief.say_settings(cfg, hi, asked)}
        if do == "brief":
            from trinity.server import creator_brief

            creator_brief.change(hindi=hi)
            return {"final": creator_brief.brief(hi) or _NONE[hi]}
        if do == "report":
            if not channels():
                return {"final": _NONE[hi]}
            from trinity.server import research

            research.start("creator", said=said[:500])
            if hi:
                return {
                    "final": "ठीक है, आपके चैनलों की रिपोर्ट और प्लान बना रही हूँ। डैशबोर्ड पर आते ही बता दूँगी।"
                }
            return {
                "final": "On it: your channels' report with a plan. I'll tell you when it is on your dashboard."
            }
        return {"final": say_stats(hi, channel)}
    except ValueError as why:
        return f"Not done: {why}"
