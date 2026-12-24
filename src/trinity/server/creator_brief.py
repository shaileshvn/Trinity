"""Her creator brief: the daily brief, milestone alerts and the Sunday report.

All of it comes from what the creator desk already reads and from her own daily notes.
Each thing is said once: the brief once a day, a milestone once ever, the report once a
Sunday. A number she could not read is never guessed: she says she could not read it.
"""

from __future__ import annotations

import logging
import re
import statistics
import threading
import time
from datetime import date, datetime
from typing import Any

from trinity.server import creator

logger = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {"on": True, "at": "09:00", "alerts": True, "sunday": True, "sunday_at": "18:00",
                            "hindi": False}  # fmt: skip


# -- what the user chose -----------------------------------------------------------------


def settings() -> dict[str, Any]:
    with creator._LOCK:
        saved = creator._load()["brief"]
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def clock(text: Any) -> str | None:
    """ "8", "8 am", "8:30pm", "20:15", "8 baje" -> "08:00". None when it isn't a time."""
    m = re.fullmatch(
        r"\s*(\d{1,2})(?:[:.](\d\d))?\s*(am|pm|a\.m\.|p\.m\.)?\s*(?:baje|बजे|o clock|o'clock)?\s*",
        str(text or "").lower(),
    )
    if not m:
        return None
    hour, minute, half = int(m[1]), int(m[2] or 0), (m[3] or "").replace(".", "")
    if half == "pm" and hour < 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    return f"{hour:02d}:{minute:02d}" if hour <= 23 and minute <= 59 else None


def change(**new: Any) -> dict[str, Any]:
    """Set what is given (on, at, alerts, sunday, sunday_at, hindi). ValueError for a
    time that isn't one."""
    clean: dict[str, Any] = {}
    for key in ("on", "alerts", "sunday", "hindi"):
        if new.get(key) is not None:
            clean[key] = bool(new[key])
    for key in ("at", "sunday_at"):
        if new.get(key) not in (None, ""):
            at = clock(new[key])
            if at is None:
                raise ValueError("What time? Say it like 8 am, or 20:30.")
            clean[key] = at
    with creator._LOCK:
        data = creator._load()
        if {**data["brief"], **clean} != data["brief"]:
            data["brief"] = {**data["brief"], **clean}
            creator._store(data)
    return settings()


def _remember(**new: Any) -> None:
    with creator._LOCK:
        data = creator._load()
        data["said"] = {**data["said"], **new}
        creator._store(data)


def status() -> dict[str, Any]:
    """The settings and the last brief, for the dashboard."""
    with creator._LOCK:
        said = creator._load()["said"]
    return {
        **settings(),
        "last_text": said.get("brief_text", ""),
        "last_at": said.get("brief_at", 0),
        "told": list(said.get("alerts") or [])[::-1],  # the alerts, newest first
    }


def _hindi() -> bool:
    """The language to speak unasked: the one of the last request, else the one last used here."""
    from trinity.server import now

    return bool(now._NOW["hindi"]) if now._NOW["at"] else bool(settings()["hindi"])


def _twelve(at: str) -> str:
    hour, minute = int(at[:2]), at[3:]
    return f"{hour % 12 or 12}{'' if minute == '00' else ':' + minute} {'AM' if hour < 12 else 'PM'}"


def say_settings(cfg: dict[str, Any], hi: bool, asked: set[str]) -> str:
    """What is set now, for the things the request touched."""
    out = []
    if asked & {"on", "at"} or not asked:
        if not cfg["on"]:
            out.append("रोज़ का ब्रीफ़ बंद है।" if hi else "The daily brief is off.")
        elif hi:
            out.append(f"रोज़ का ब्रीफ़ चालू है, {_twelve(cfg['at'])} पर।")
        else:
            out.append(f"The daily brief is on, at {_twelve(cfg['at'])}.")
    if "alerts" in asked:
        on = cfg["alerts"]
        out.append(
            ("माइलस्टोन अलर्ट चालू हैं।" if on else "माइलस्टोन अलर्ट बंद हैं।")
            if hi
            else f"Milestone alerts are {'on' if on else 'off'}."
        )
    if asked & {"sunday", "sunday_at"}:
        if not cfg["sunday"]:
            out.append("रविवार की रिपोर्ट बंद है।" if hi else "The Sunday report is off.")
        elif hi:
            out.append(f"रविवार की रिपोर्ट चालू है, {_twelve(cfg['sunday_at'])} पर।")
        else:
            out.append(f"The Sunday report is on, at {_twelve(cfg['sunday_at'])}.")
    return " ".join(out)


# -- the brief ---------------------------------------------------------------------------


def _since(ident: str, key: str, value: int, today: date) -> tuple[int, int] | None:
    """(growth, days) against her last note of an earlier day, at most two weeks back."""
    earlier = [
        r for r in creator._days(ident) if r["day"] < today.isoformat() and r.get(key)
    ]
    if not earlier:
        return None
    days = (today - date.fromisoformat(earlier[-1]["day"])).days
    return (int(value) - int(earlier[-1][key]), days) if 1 <= days <= 14 else None


def _when(days: int, hi: bool) -> str:
    if days == 1:
        return "कल से" if hi else "since yesterday"
    return f"पिछले {days} दिन में" if hi else f"in the last {days} days"


def _row_line(r: dict[str, Any], hi: bool, today: date) -> str:
    name = creator.label(r, hi)
    if r["error"] and not r["subscribers"]:
        return f"{name} अभी नहीं पढ़ पाई।" if hi else f"I couldn't read {name} just now."
    gram = r["kind"] == "instagram"
    subs = creator.short(r["subscribers"], hi)
    who = (
        ("फॉलोअर" if gram else "सब्सक्राइबर")
        if hi
        else ("followers" if gram else "subscribers")
    )
    grew = _since(r["id"], "subscribers", r["subscribers"], today)
    seen = None if gram else _since(r["id"], "views", r["views"], today)
    if not (grew or seen):  # no earlier note yet: the number alone
        return f"{name}: {subs} {who}।" if hi else f"{name}: {subs} {who}."
    parts = []
    if grew and grew[0]:
        n = creator.short(abs(grew[0]), hi)
        parts.append(
            (f"{n} बढ़े" if grew[0] > 0 else f"{n} घटे")
            if hi
            else (f"up {n}" if grew[0] > 0 else f"down {n}")
        )
    if seen and seen[0] > 0:
        n = creator.short(seen[0], hi)
        parts.append(f"{n} नए व्यूज़" if hi else f"{n} new views")
    when = _when((grew or seen)[1], hi)  # type: ignore[index]
    if not parts:
        return (
            f"{name}: {subs} {who}, {when} कोई बदलाव नहीं।"
            if hi
            else f"{name}: {subs} {who}, no change {when}."
        )
    if hi:
        return f"{name}: {subs} {who}, {when} {' और '.join(parts)}।"
    return f"{name}: {subs} {who}, {' and '.join(parts)} {when}."


def _week_line(rows: list[dict[str, Any]], hi: bool) -> str:
    ok = [r for r in rows if not (r["error"] and not r["uploads"])]
    if not ok:
        return ""
    tube = sum(r["week"] for r in ok if r["kind"] != "instagram")
    gram = sum(r["week"] for r in ok if r["kind"] == "instagram")
    if not tube and not gram:
        return (
            "इस हफ़्ते अभी तक कुछ नहीं गया है।"
            if hi
            else "Nothing has gone up yet this week."
        )
    parts = []
    if tube:
        parts.append(
            f"YouTube पर {tube} अपलोड"
            if hi
            else f"{tube} upload{'s' if tube != 1 else ''} on YouTube"
        )
    if gram:
        parts.append(
            f"Instagram पर {gram} पोस्ट"
            if hi
            else f"{gram} post{'s' if gram != 1 else ''} on Instagram"
        )
    if hi:
        return "इस हफ़्ते अब तक: " + " और ".join(parts) + "।"
    return "This week so far: " + " and ".join(parts) + "."


def _goal_lines(goals: list[dict[str, Any]], hi: bool) -> list[str]:
    """Only what needs doing: a weekly goal not yet met, a goal that is behind."""
    out, fine = [], False
    for g in goals:
        name, gram = creator.label(g, hi), g.get("kind") == "instagram"
        if g["reached"] or g["on_track"]:
            fine = True
        elif g["metric"] == "videos_week":
            what = (
                ("पोस्ट" if gram else "अपलोड")
                if hi
                else ("posts" if gram else "uploads")
            )
            out.append(
                f"{name}: इस हफ़्ते के {g['target']} {what} के लिए {g['left']} और चाहिए।"
                if hi
                else f"{name} needs {g['left']} more to make this week's {g['target']} {what}."
            )
        elif g["on_track"] is False:
            en, hindi = (creator._METRIC_IG if gram else creator._METRIC)[g["metric"]]
            need, target = creator._a_day(g["need"], hi), creator.short(g["target"], hi)
            if g["pace"] > 0:
                got = creator._a_day(g["pace"], hi)
                tail = (
                    f"रोज़ {need} चाहिए, अभी {got} आ रहे हैं।"
                    if hi
                    else f"it needs {need} a day and gains {got}."
                )
            else:
                tail = (
                    f"रोज़ {need} चाहिए, अभी बढ़त नहीं है।"
                    if hi
                    else f"it needs {need} a day and isn't growing now."
                )
            out.append(
                f"{name} {target} {hindi} के लक्ष्य से पीछे है: {tail}"
                if hi
                else f"{name} is behind its goal of {target} {en}: {tail}"
            )
    if not out and fine:
        out.append("आपके लक्ष्य सही रास्ते पर हैं।" if hi else "Your goals are on track.")
    return out[:2]


def _greeting(hour: int, hi: bool) -> str:
    if hi:
        return ("सुप्रभात।" if hour < 12 else "नमस्ते।") + " आज का ब्रीफ़:"
    return (
        "Good morning."
        if hour < 12
        else "Good afternoon."
        if hour < 17
        else "Good evening."
    ) + " Here's your brief."


def brief(
    hi: bool, greet: bool = False, now: datetime | None = None, fresh: bool = False
) -> str:
    """The brief in a few sentences. "" when there is nothing to tell (no channel tracked
    and nothing planned today), and, for the one she gives unasked (*greet*), when not one
    of the channels could be read."""
    from trinity.server import ideas

    now = now or datetime.now()
    view = creator.overview(fresh=fresh)
    rows = view["channels"]
    plan = ideas.brief_line(
        hi, now.date()
    )  # today's planned video, and what is still open
    if rows and greet and all(r["error"] and not r["subscribers"] for r in rows):
        return ""
    if not rows and not plan:
        return ""
    out = [_greeting(now.hour, hi)] if greet else []
    out += [_row_line(r, hi, now.date()) for r in rows[:3]]
    if (more := len(rows) - 3) > 0:
        if hi:
            out.append(f"बाकी {more} डैशबोर्ड पर {'है' if more == 1 else 'हैं'}।")
        else:
            out.append(
                "One more is on the dashboard."
                if more == 1
                else f"The other {more} are on the dashboard."
            )
    if week := _week_line(rows, hi):
        out.append(week)
    if plan:
        out.append(plan)
    out += _goal_lines(view["goals"], hi)
    text = " ".join(out)
    _remember(brief_text=text, brief_at=time.time())
    return text


# -- milestones --------------------------------------------------------------------------


def _ladder(n: float, steps: tuple[float, ...], floor: int) -> int:
    """The highest milestone at or below n: with steps (1, 2.5, 5) that is 100, 250, 500,
    1K, 2.5K, 5K, 10K and so on. 0 below the first."""
    best, power = 0, 2
    while 10**power <= n:
        for step in steps:
            mark = int(step * 10**power)
            if floor <= mark <= n:
                best = mark
        power += 1
    return best


def notice(view: dict[str, Any]) -> list[dict[str, Any]]:
    """What passed a milestone since she last looked, each one only once. The first time
    she sees a number it only sets the starting line, so nothing old is announced."""
    alerts: list[dict[str, Any]] = []
    with creator._LOCK:
        data = creator._load()
        marks, before = data["marks"], dict(data["marks"])

        def step(key: str, top: Any, alert: dict[str, Any], worth: bool = True) -> None:
            if key in marks and top > marks[key] and worth:
                alerts.append(alert)
            if key not in marks or top > marks[key]:
                marks[key] = top

        for r in view["channels"]:
            if r["error"] and not r["subscribers"]:
                continue
            if r["subscribers"]:
                top = _ladder(r["subscribers"], (1, 2.5, 5), 100)
                step(
                    f"{r['id']}:subscribers",
                    top,
                    {"what": "subscribers", "row": r, "n": top},
                )
            if r["views"]:
                top = _ladder(r["views"], (1, 5), 1000)
                step(f"{r['id']}:views", top, {"what": "views", "row": r, "n": top})
            ups = r["uploads"]
            if not ups:
                continue
            # a video counts when it does better than this channel's usual one
            usual = statistics.median(v["views"] for v in ups)
            for v in ups:
                top = _ladder(v["views"], (1,), 1000)
                step(f"v:{r['id']}:{v['id']}", top, {"what": "video", "row": r, "n": top, "title": v["title"]},
                     top > usual)  # fmt: skip
            live = {f"v:{r['id']}:{v['id']}" for v in ups}
            for key in [
                k for k in marks if k.startswith(f"v:{r['id']}:") and k not in live
            ]:
                del marks[key]  # it left the list of her newest uploads
        week = date.fromtimestamp(view["week_start"]).isoformat()
        unread = {r["id"] for r in view["channels"] if r["error"]}
        for g in view["goals"]:
            if (
                g["channel"] in unread
            ):  # a number she could not read proves nothing either way
                continue
            if g["metric"] == "videos_week":
                key = f"week:{g['id']}"
                if key not in marks:
                    marks[key] = week if g["reached"] else ""
                elif g["reached"] and marks[key] != week:
                    marks[key] = week
                    alerts.append({"what": "week", "goal": g})
            else:
                key = f"goal:{g['id']}"
                if key not in marks:
                    marks[key] = int(g["reached"])
                elif g["reached"] and not marks[key]:
                    marks[key] = 1
                    alerts.append({"what": "goal", "goal": g})
        ids = {c["id"] for c in data["channels"]}
        goals = {g["id"] for g in data["goals"]}
        for key in list(marks):  # a channel or goal that is gone takes its marks along
            head, _, rest = key.partition(":")
            if (head in ("goal", "week") and rest not in goals) or (
                head == "v" and not any(rest.startswith(f"{i}:") for i in ids)
            ) or (head not in ("goal", "week", "v") and not any(key.startswith(f"{i}:") for i in ids)):  # fmt: skip
                del marks[key]
        if marks != before:
            creator._store(data)
    order = {"goal": 0, "subscribers": 1, "views": 2, "week": 3, "video": 4}
    return sorted(alerts, key=lambda a: order[a["what"]])


def alert_text(a: dict[str, Any], hi: bool) -> str:
    if a["what"] in ("goal", "week"):
        g = a["goal"]
        name, gram = creator.label(g, hi), g.get("kind") == "instagram"
        if a["what"] == "week":
            what = (
                ("पोस्ट" if gram else "अपलोड")
                if hi
                else ("posts" if gram else "uploads")
            )
            if hi:
                return f"इस हफ़्ते का लक्ष्य पूरा: {name} पर {g['now']} {what}।"
            return f"This week's goal is met: {g['now']} {what} on {name}."
        en, hindi = (creator._METRIC_IG if gram else creator._METRIC)[g["metric"]]
        now = creator.short(g["now"], hi)
        return (
            f"लक्ष्य पूरा: {name} के {now} {hindi} हो गए।"
            if hi
            else f"Goal reached: {name} now has {now} {en}."
        )
    r, n = a["row"], creator.short(a["n"], hi)
    name, gram = creator.label(r, hi), r["kind"] == "instagram"
    if a["what"] == "subscribers":
        who = (
            ("फॉलोअर" if gram else "सब्सक्राइबर")
            if hi
            else ("followers" if gram else "subscribers")
        )
        return (
            f"बधाई हो: {name} ने {n} {who} पार कर लिए।"
            if hi
            else f"Milestone: {name} just passed {n} {who}."
        )
    if a["what"] == "views":
        return (
            f"{name} के कुल व्यूज़ {n} पार कर गए।"
            if hi
            else f"{name} passed {n} total views."
        )
    title = " ".join(str(a.get("title") or "").split())[:70]
    what = ("रील" if gram else "वीडियो") if hi else ("reel" if gram else "video")
    said = (
        f"“{title}”"
        if title
        else (f"{name} की एक {what}" if hi else f"a {what} on {name}")
    )
    if hi:
        return (
            f"आपका {what} {said} {n} व्यूज़ पार कर गया।"
            if title
            else f"{said} {n} व्यूज़ पार कर गई।"
        )
    return (
        f"Your {what} {said} passed {n} views."
        if title
        else f"{said[0].upper()}{said[1:]} passed {n} views."
    )


def tell(alerts: list[dict[str, Any]]) -> str:
    """Note the alerts for the dashboard and, if the user wants them, say them (three at
    most in one go). What was said."""
    if not alerts:
        return ""
    from trinity.server import assistant_tools

    hi = _hindi()
    with creator._LOCK:  # she may be asleep or restarted before they are spoken: the dashboard keeps them
        kept = list(creator._load()["said"].get("alerts") or [])
    kept += [{"text": alert_text(a, hi), "at": time.time()} for a in alerts]
    _remember(alerts=kept[-8:])
    if not settings()["alerts"]:
        return ""
    text = " ".join(alert_text(a, hi) for a in alerts[:3])
    if len(alerts) > 3:
        text += (
            f" और {len(alerts) - 3} डैशबोर्ड पर।"
            if hi
            else f" And {len(alerts) - 3} more on the dashboard."
        )
    assistant_tools.push_event("milestone", text)
    return text


# -- the clock ---------------------------------------------------------------------------

_TRIES: dict[str, Any] = {"day": "", "n": 0, "next": 0.0}


def tick(now: datetime | None = None) -> list[str]:
    """One look at the clock: the brief when its time has come and she is awake, the
    weekly report on Sunday. Returns what it did."""
    from trinity import nap
    from trinity.server import assistant_tools, ideas, research

    now = now or datetime.now()
    today, at = now.date().isoformat(), now.strftime("%H:%M")
    did: list[str] = []
    tracked = bool(creator.channels())
    if not tracked and not ideas.brief_line(False, now.date()):
        return did  # no channel and nothing planned: nothing to tell
    cfg = settings()
    with creator._LOCK:
        said = creator._load()["said"]
    if (
        cfg["on"]
        and said.get("brief") != today
        and at >= cfg["at"]
        and not nap.asleep()
    ):
        if _TRIES["day"] != today:
            _TRIES.update(day=today, n=0, next=0.0)
        if (
            _TRIES["n"] < 3 and time.time() >= _TRIES["next"]
        ):  # offline: again in 15 minutes, three times
            _TRIES.update(n=_TRIES["n"] + 1, next=time.time() + 900)
            if text := brief(_hindi(), greet=True, now=now, fresh=True):
                assistant_tools.push_event("brief", text)
                _remember(brief=today)
                did.append("brief")
    if (
        tracked
        and cfg["sunday"]
        and now.weekday() == 6
        and said.get("sunday") != today
        and at >= cfg["sunday_at"]
    ):
        _remember(sunday=today)
        research.start(
            "creator",
            said="साप्ताहिक रिपोर्ट" if _hindi() else "weekly report",
            weekly=True,
        )
        did.append("sunday")
    return did


def keep_time() -> None:
    """While the server runs: look at the clock every half minute, so the brief comes
    soon after she is woken."""

    def loop() -> None:
        time.sleep(90)
        while True:
            try:
                tick()
            except Exception:  # noqa: BLE001 - try again next minute
                logger.info("Creator brief not given", exc_info=True)
            time.sleep(30)

    threading.Thread(target=loop, daemon=True, name="creator-brief").start()
