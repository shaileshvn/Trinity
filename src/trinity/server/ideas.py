"""Her idea bank and content calendar: video ideas kept by voice or on the dashboard,
planned on a day, and ticked off when made.

An idea waits (no day), is planned (has a day) or is done. Nothing here goes online: it
is one small file in the user's own folder.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from datetime import date, timedelta
from typing import Any

from trinity.core.paths import get_config_dir

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "idea_desk",
            "description": "The user's OWN video ideas and content calendar: keep a new idea, list the ideas, plan "
            "one on a day, take it off the calendar, mark it done, remove it, say what is planned for a day or a "
            "week, say what to make next, or start the planned video in Claude. For 'save an idea: why trucks "
            "have chains', 'what are my ideas', 'plan the trucks idea for Friday', 'what is on my calendar this "
            "week', 'what am I making today', 'mark the trucks video as done', 'make today's video'. Not for a "
            "reminder or a meeting: those are the reminder and calendar tools.",
            "parameters": {
                "type": "object",
                "properties": {
                    "do": {
                        "type": "string",
                        "enum": ["add", "list", "plan", "unplan", "done", "remove", "week", "day", "next", "make"],
                    },
                    "text": {
                        "type": "string",
                        "description": "add: the idea in the user's own words. plan, unplan, done, remove: a few "
                        "words of the idea that is meant ('it' for the one just spoken of).",
                    },
                    "day": {
                        "type": "string",
                        "description": "plan, day: the day, YYYY-MM-DD or as said (today, tomorrow, friday, "
                        "next monday, 26 december). add: only if the user named a day for it.",
                    },
                    "week": {"type": "string", "enum": ["this", "next"], "description": "week: which week"},
                    "channel": {"type": "string", "description": "add: one of the user's channels, if they named it"},
                    "skill": {"type": "string", "description": "make: the Claude skill, if the user named one"},
                },
                "required": ["do"],
            },
        },
    },
]  # fmt: skip
NAMES = {t["function"]["name"] for t in TOOLS}

_LOCK = threading.RLock()
_LAST = {"id": ""}  # the idea last spoken of: what "it" means in the next request
_MAX = 500


# -- the store ---------------------------------------------------------------------------


def _file():  # noqa: ANN202
    return get_config_dir() / "ideas.json"


def _load() -> list[dict[str, Any]]:
    try:
        rows = json.loads(_file().read_text(encoding="utf-8")).get("ideas") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [r for r in rows if isinstance(r, dict) and r.get("id") and r.get("text")]


def _store(rows: list[dict[str, Any]]) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({"ideas": rows}, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    tmp.replace(path)


def _iso(day: Any) -> str:
    """A day as YYYY-MM-DD, "" for none. ValueError for anything else."""
    day = str(day or "").strip()
    if not day:
        return ""
    try:
        return date.fromisoformat(day).isoformat()
    except ValueError:
        raise ValueError("Which day? I need a date.") from None


def _channel(who: Any) -> str:
    """The id of one of the user's tracked channels, "" for none. ValueError if it isn't one."""
    who = str(who or "").strip()
    if not who:
        return ""
    from trinity.server import creator

    ch = creator._mine(who)
    if ch is None:
        raise ValueError("That isn't one of your channels.")
    return ch["id"]


def _shown(row: dict[str, Any], names: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ch = names.get(row.get("channel") or "")
    return {
        "id": row["id"],
        "text": row["text"],
        "channel": row.get("channel") or "" if ch else "",
        "channel_name": ch["name"] if ch else "",
        "kind": (ch.get("kind") or "youtube") if ch else "",
        "day": row.get("day") or "",
        "done": bool(row.get("done")),
        "at": row.get("at") or 0,
        "done_at": row.get("done_at") or 0,
    }


def everything() -> list[dict[str, Any]]:
    """Every idea: the planned ones by day, then the waiting ones oldest first, then the done ones."""
    from trinity.server import creator

    names = {c["id"]: c for c in creator.channels()}
    with _LOCK:
        rows = [_shown(r, names) for r in _load()]
    order = {"planned": 0, "waiting": 1, "done": 2}
    return sorted(
        rows,
        key=lambda r: (order[state(r)], r["day"] if state(r) == "planned" else "",
                       -r["done_at"] if r["done"] else r["at"]),
    )  # fmt: skip


def state(row: dict[str, Any]) -> str:
    return "done" if row.get("done") else "planned" if row.get("day") else "waiting"


def _key(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


def _clean(text: Any) -> str:
    text = " ".join(str(text or "").split()).strip(" .,;:।-")
    if not text:
        raise ValueError("What's the idea?")
    return text[:200]


def add(text: Any, channel: Any = "", day: Any = "") -> dict[str, Any]:
    """Keep a new idea. ValueError says what is missing or that it is already there."""
    text, channel, day = _clean(text), _channel(channel), _iso(day)
    with _LOCK:
        rows = _load()
        if any(_key(r["text"]) == _key(text) and not r.get("done") for r in rows):
            raise ValueError("That idea is already in your bank.")
        if len(rows) >= _MAX:
            raise ValueError(f"Your idea bank is full ({_MAX}). Remove some first.")
        row = {"id": uuid.uuid4().hex[:10], "text": text, "channel": channel, "day": day, "done": False,
               "at": time.time(), "done_at": 0}  # fmt: skip
        _store([*rows, row])
    _LAST["id"] = row["id"]
    return row


def change(ident: str, **new: Any) -> dict[str, Any]:
    """Set what is given (text, channel, day, done) on one idea. ValueError if it is gone."""
    with _LOCK:
        rows = _load()
        row = next((r for r in rows if r["id"] == ident), None)
        if row is None:
            raise ValueError("That idea is no longer in your bank.")
        if new.get("text") is not None:
            row["text"] = _clean(new["text"])
        if new.get("channel") is not None:
            row["channel"] = _channel(new["channel"])
        if new.get("day") is not None:
            row["day"] = _iso(new["day"])
        if new.get("done") is not None:
            row["done"] = bool(new["done"])
            row["done_at"] = time.time() if row["done"] else 0
        _store(rows)
    _LAST["id"] = ident
    return row


def remove(ident: str) -> bool:
    with _LOCK:
        rows = _load()
        left = [r for r in rows if r["id"] != ident]
        if len(left) == len(rows):
            return False
        _store(left)
    return True


# -- which idea is meant -----------------------------------------------------------------

_STOP = {"the", "a", "an", "my", "our", "idea", "ideas", "video", "videos", "one", "about", "on", "of", "for", "and",
         "to", "in", "wala", "wali", "wale", "ka", "ki", "ke", "ko", "par", "pe", "mein", "me", "hai", "short",
         "shorts", "reel", "that", "this", "it", "is", "mera", "meri", "mere"}  # fmt: skip
_IT = re.compile(
    r"(?i)^(?:it|this|that|this one|that one|the last one|isko|ise|usko|use|yeh|ye|woh|wo|इसे|उसे)$"
)


def _tokens(text: str) -> list[str]:
    from trinity.server import steps

    latin = steps._Text(text).latin.lower()
    return [w for w in re.findall(r"[a-z0-9\u0900-\u097f]+", latin) if w not in _STOP]


def find(words: str, pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The ideas of *pool* a few spoken words mean: the best fit, or several when they
    fit equally. A word counts on its first four letters, since the ear spells loosely."""
    words = " ".join(str(words or "").split())
    if _IT.match(words):
        return [r for r in pool if r["id"] == _LAST["id"]]
    exact = [r for r in pool if _key(r["text"]) == _key(words)]
    if exact:
        return exact[:1]
    asked = _tokens(words)
    if not asked:
        return []
    best: list[tuple[float, dict[str, Any]]] = []
    for row in pool:
        have = _tokens(row["text"])
        hit = sum(
            any(t == q or (len(q) >= 4 and t.startswith(q[:4])) for t in have)
            for q in asked
        )
        score = hit / len(asked)
        if hit and score >= 0.6:
            best.append((score, row))
    top = max((s for s, _ in best), default=0)
    return [row for s, row in best if s == top]


# -- which day is meant ------------------------------------------------------------------

_WEEKDAYS = {"monday": 0, "mon": 0, "somvar": 0, "somwar": 0, "tuesday": 1, "tue": 1, "tues": 1, "mangalvar": 1,
             "mangalwar": 1, "wednesday": 2, "wed": 2, "budhvar": 2, "budhwar": 2, "thursday": 3, "thu": 3, "thurs": 3,
             "guruvar": 3, "guruwar": 3, "brihaspativar": 3, "veervar": 3, "friday": 4, "fri": 4, "shukravar": 4,
             "shukrawar": 4, "saturday": 5, "sat": 5, "shanivar": 5, "shaniwar": 5, "sunday": 6, "sun": 6,
             "ravivar": 6, "raviwar": 6, "itvar": 6, "itwar": 6}  # fmt: skip
_MONTHS = {m: i + 1 for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                           "september", "october", "november", "december"))}  # fmt: skip
_MONTHS.update({m[:3]: n for m, n in list(_MONTHS.items())}, sept=9, janvari=1, farvari=2, aprail=4, mai=5, joon=6,
               julai=7, agast=8, sitambar=9, aktubar=10, navambar=11, disambar=12)  # fmt: skip
# for the instant phrases (quick.py): the same days, as one pattern
WEEKDAY_WORDS = "|".join(sorted(_WEEKDAYS, key=len, reverse=True))
MONTH_WORDS = "|".join(sorted(_MONTHS, key=len, reverse=True))
DAY_WORDS = (
    rf"(?:today|tomorrow|day after tomorrow|aaj|kal|parso|parson|"
    rf"(?:(?:this|coming|next|is|agle|agli|aane wale) )?(?:{WEEKDAY_WORDS})|"
    rf"(?:the )?\d{{1,2}}(?:st|nd|rd|th)?(?: of)? (?:{MONTH_WORDS})|(?:{MONTH_WORDS}) \d{{1,2}}(?:st|nd|rd|th)?|"
    rf"(?:the )?\d{{1,2}}(?:st|nd|rd|th)|\d{{4}} \d\d \d\d)"
)


def day_of(said: Any, today: date | None = None) -> str:
    """The day a few words name, YYYY-MM-DD. "" when they name none. A weekday is the
    coming one (today counts); "next" puts it in the week after this one."""
    from trinity.server import steps

    today = today or date.today()
    raw = str(said or "").strip()
    if m := re.fullmatch(r"(\d{4})[- ](\d\d)[- ](\d\d)", raw):
        try:
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        except ValueError:
            return ""
    text = re.sub(r"[^a-z0-9 ]+", " ", steps._Text(raw).latin.lower())
    text = " ".join(
        w
        for w in text.split()
        if w not in ("ko", "ke", "liye", "par", "pe", "on", "for", "the", "of")
    )
    if text in ("today", "aaj"):
        return today.isoformat()
    if text in ("tomorrow", "kal", "tmrw"):
        return (today + timedelta(days=1)).isoformat()
    if text in ("day after tomorrow", "parso", "parson"):
        return (today + timedelta(days=2)).isoformat()
    if m := re.fullmatch(
        rf"(?:(this|coming|next|is|agle|agli|aane wale) )?({WEEKDAY_WORDS})", text
    ):
        ahead = (_WEEKDAYS[m[2]] - today.weekday()) % 7
        if m[1] in (
            "next",
            "agle",
            "agli",
        ):  # the one in the week that starts next Monday
            ahead = 7 - today.weekday() + _WEEKDAYS[m[2]]
        return (today + timedelta(days=ahead)).isoformat()
    m = re.fullmatch(
        rf"(\d{{1,2}})(?:st|nd|rd|th)? ?({MONTH_WORDS})?", text
    ) or re.fullmatch(rf"({MONTH_WORDS}) (\d{{1,2}})(?:st|nd|rd|th)?", text)
    if m:
        a, b = m[1], m[2]
        number, month = (int(a), b) if a.isdigit() else (int(b), a)
        try:
            if month:
                day = date(today.year, _MONTHS[month], number)
                return (
                    day if day >= today else day.replace(year=today.year + 1)
                ).isoformat()
            day = today.replace(day=number)
            if day < today:  # "the 3rd", said on the 24th: next month's
                day = (today.replace(day=1) + timedelta(days=32)).replace(day=number)
            return day.isoformat()
        except ValueError:
            return ""
    return ""


# -- saying it ---------------------------------------------------------------------------

_DAYS_HI = ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार")
_MONTHS_HI = ("जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर",
              "दिसंबर")  # fmt: skip


def day_name(day: str, hi: bool, today: date | None = None) -> str:
    """ "today", "tomorrow", "Friday" within a week, else "Friday 2 January"."""
    today, d = today or date.today(), date.fromisoformat(day)
    gap = (d - today).days
    if gap == 0:
        return "आज" if hi else "today"
    if gap == 1:
        return "कल" if hi else "tomorrow"
    if hi:
        name = _DAYS_HI[d.weekday()]
        return name if 1 < gap < 7 else f"{d.day} {_MONTHS_HI[d.month - 1]}, {name}"
    return f"{d:%A}" if 1 < gap < 7 else f"{d:%A} {d.day} {d:%B}"


def quoted(row: dict[str, Any], hi: bool, where: bool = True) -> str:
    """The idea as she says it: its words in quotes, and the channel it is for."""
    text = f"“{row['text']}”"
    if not (where and row.get("channel_name")):
        return text
    name = row["channel_name"] + (
        " on Instagram" if row.get("kind") == "instagram" and not hi else ""
    )
    return f"{name} के लिए {text}" if hi else f"{text} for {name}"


def _and(parts: list[str], hi: bool) -> str:
    if len(parts) < 2:
        return "".join(parts)
    return f"{', '.join(parts[:-1])} {'और' if hi else 'and'} {parts[-1]}"


def _waiting_line(n: int, hi: bool) -> str:
    if not n:
        return ""
    if hi:
        return f"{n} आइडिया बिना दिन के बाकी {'है' if n == 1 else 'हैं'}।"
    return f"{n} idea{'s are' if n != 1 else ' is'} waiting without a day."


def ago_name(day: str, hi: bool, today: date | None = None) -> str:
    """A day that has passed: "yesterday", "Tuesday" within a week, else "22 December"."""
    today, d = today or date.today(), date.fromisoformat(day)
    gap = (today - d).days
    if gap == 1:
        return "कल" if hi else "yesterday"
    if 1 < gap < 7:
        return _DAYS_HI[d.weekday()] if hi else f"{d:%A}"
    return f"{d.day} {_MONTHS_HI[d.month - 1]}" if hi else f"{d.day} {d:%B}"


def _late_line(late: list[dict[str, Any]], hi: bool, today: date) -> str:
    if not late:
        return ""
    if len(late) == 1:
        when = ago_name(late[0]["day"], hi, today)
        if hi:
            return f"{when} का {quoted(late[0], hi, False)} अभी बाकी है।"
        return f"{quoted(late[0], hi, False)} from {when} is still open."
    return (
        f"पहले के {len(late)} प्लान किए वीडियो अभी बाकी हैं।"
        if hi
        else f"{len(late)} planned videos from earlier are still open."
    )


def _late(rows: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    return [r for r in rows if state(r) == "planned" and r["day"] < today.isoformat()]


def say_list(hi: bool) -> str:
    rows = [r for r in everything() if not r["done"]]
    waiting, planned = [r for r in rows if not r["day"]], [r for r in rows if r["day"]]
    if not rows:
        return (
            "आपके आइडिया बैंक में अभी कुछ नहीं है। कोई आइडिया बताइए, मैं रख लूँगी।"
            if hi
            else "Your idea bank is empty. Tell me an idea and I'll keep it."
        )
    out = []
    if waiting:
        names = [quoted(r, hi, False) for r in waiting[:4]]
        more = len(waiting) - len(names)
        if hi:
            tail = f", और {more} और" if more else ""
            out.append(
                f"{len(waiting)} आइडिया बाकी {'है' if len(waiting) == 1 else 'हैं'}: {', '.join(names)}{tail}।"
            )
        else:
            tail = f", and {more} more" if more else ""
            head = (
                "1 idea is waiting"
                if len(waiting) == 1
                else f"{len(waiting)} ideas are waiting"
            )
            out.append(f"{head}: {', '.join(names)}{tail}.")
    else:
        out.append(
            "बिना दिन का कोई आइडिया बाकी नहीं है।"
            if hi
            else "No idea is waiting without a day."
        )
    if planned:
        names = [f"{_on(r['day'], hi)} {quoted(r, hi, False)}" if hi else f"{quoted(r, hi, False)} {_on(r['day'], hi)}"
                 for r in planned[:3]]  # fmt: skip
        more = len(planned) - len(names)
        if hi:
            out.append(f"{len(planned)} प्लान में {'है' if len(planned) == 1 else 'हैं'}: {', '.join(names)}"
                       f"{f', और {more} और' if more else ''}।")  # fmt: skip
        else:
            head = (
                "1 is planned" if len(planned) == 1 else f"{len(planned)} are planned"
            )
            out.append(
                f"{head}: {', '.join(names)}{f', and {more} more' if more else ''}."
            )
    return " ".join(out)


def _on(day: str, hi: bool, today: date | None = None) -> str:
    """ "today", "tomorrow", "on Friday" ("आज", "कल", "शुक्रवार को"): a day inside a sentence. A day that
    has passed is named as one."""
    if day < (today or date.today()).isoformat():
        name = ago_name(day, hi, today)
        return (
            name
            if name in ("कल", "yesterday")
            else f"{name} को"
            if hi
            else f"on {name}"
        )
    name = day_name(day, hi, today)
    if name in ("today", "tomorrow", "आज", "कल"):
        return name
    return f"{name} को" if hi else f"on {name}"


def week_start(today: date | None = None, which: str = "this") -> date:
    today = today or date.today()
    return (
        today
        - timedelta(days=today.weekday())
        + timedelta(days=7 if which == "next" else 0)
    )


def say_week(hi: bool, which: str = "this", today: date | None = None) -> str:
    today = today or date.today()
    start = week_start(today, which)
    days = [(start + timedelta(days=n)).isoformat() for n in range(7)]
    rows = everything()
    planned = [r for r in rows if r["day"] in days]
    head = (
        ("अगले हफ़्ते" if which == "next" else "इस हफ़्ते")
        if hi
        else ("Next week" if which == "next" else "This week")
    )
    out = []
    if not planned:
        out.append(
            f"{head} कुछ प्लान नहीं है।" if hi else f"Nothing is planned {head.lower()}."
        )
    else:
        parts = []
        for day in days:
            todays = [r for r in planned if r["day"] == day]
            if not todays:
                continue
            d = date.fromisoformat(day)
            name = _DAYS_HI[d.weekday()] if hi else f"{d:%A}"
            said = [
                quoted(r, hi) + ((" (हो गया)" if hi else ", done") if r["done"] else "")
                for r in todays
            ]
            parts.append(f"{name}, {_and(said, hi)}")
        out.append(
            f"{head}: {'। '.join(parts)}।" if hi else f"{head}: {'. '.join(parts)}."
        )
    if which != "next" and (
        late := _late_line(
            [r for r in _late(rows, today) if r["day"] not in days], hi, today
        )
    ):
        out.append(late)
    if wait := _waiting_line(sum(state(r) == "waiting" for r in rows), hi):
        out.append(wait)
    return " ".join(out)


def say_day(hi: bool, day: str, today: date | None = None) -> str:
    today = today or date.today()
    rows = everything()
    todays = [r for r in rows if r["day"] == day]
    name = day_name(day, hi, today)
    if todays:
        said = [
            quoted(r, hi) + ((" (हो गया)" if hi else ", done") if r["done"] else "")
            for r in todays
        ]
        return f"{name[0].upper()}{name[1:]}: {_and(said, hi)}{'।' if hi else '.'}"
    out = [f"{name} के लिए कुछ प्लान नहीं है।" if hi else f"Nothing is planned for {name}."]
    ahead = [r for r in rows if state(r) == "planned" and r["day"] > day]
    if ahead:
        nxt = ahead[0]
        out.append(
            f"अगला है {_on(nxt['day'], hi, today)} {quoted(nxt, hi)}।"
            if hi
            else f"Next is {quoted(nxt, hi)} {_on(nxt['day'], hi, today)}."
        )
    elif wait := _waiting_line(sum(state(r) == "waiting" for r in rows), hi):
        out.append(wait)
    return " ".join(out)


def upcoming() -> dict[str, Any] | None:
    """The next thing to make: the oldest planned one that is not done (late ones first)."""
    planned = [r for r in everything() if state(r) == "planned"]
    return planned[0] if planned else None


def say_next(hi: bool, today: date | None = None) -> str:
    today = today or date.today()
    if nxt := upcoming():
        _LAST["id"] = nxt["id"]
        if nxt["day"] < today.isoformat():
            return (
                f"सबसे पहले {quoted(nxt, hi)}: यह {ago_name(nxt['day'], hi, today)} के लिए था और अभी बाकी है।"
                if hi
                else f"First {quoted(nxt, hi)}: it was planned for {ago_name(nxt['day'], hi, today)} and is still open."
            )
        return (
            f"अगला है {quoted(nxt, hi)}, {day_name(nxt['day'], hi, today)} के लिए।"
            if hi
            else f"Next up is {quoted(nxt, hi)}, planned for {day_name(nxt['day'], hi, today)}."
        )
    waiting = [r for r in everything() if state(r) == "waiting"]
    if not waiting:
        return say_list(hi)
    _LAST["id"] = waiting[0]["id"]
    return (
        f"कुछ प्लान नहीं है। सबसे पुराना बाकी आइडिया है {quoted(waiting[0], hi)}।"
        if hi
        else f"Nothing is planned. Your oldest waiting idea is {quoted(waiting[0], hi)}."
    )


def brief_line(hi: bool, today: date | None = None) -> str:
    """For the daily brief: what is planned for today, and what was planned earlier and is still open."""
    today = today or date.today()
    rows = everything()
    todays = [
        r for r in rows if state(r) == "planned" and r["day"] == today.isoformat()
    ]
    out = []
    if todays:
        said = [quoted(r, hi) for r in todays[:2]]
        more = len(todays) - len(said)
        if hi:
            out.append(
                f"आज का प्लान: {_and(said, hi)}{f' और {more} और' if more else ''}।"
            )
        else:
            out.append(
                f"Planned for today: {_and(said, hi)}{f' and {more} more' if more else ''}."
            )
    if late := _late_line(_late(rows, today), hi, today):
        out.append(late)
    return " ".join(out)


def report_lines(weekly: bool = False, today: date | None = None) -> list[str]:
    """For the creator report: this week's calendar (and next week's on a Sunday), and what waits."""
    today = today or date.today()
    rows = everything()
    if not rows:
        return []
    first = week_start(today)
    last = first + timedelta(days=13 if weekly else 6)
    lines = ["## Calendar"]
    inside = [
        r
        for r in rows
        if r["day"] and first.isoformat() <= r["day"] <= last.isoformat()
    ]
    for r in sorted(inside, key=lambda r: r["day"]):
        d = date.fromisoformat(r["day"])
        where = f" ({r['channel_name']})" if r["channel_name"] else ""
        lines.append(
            f"- {d:%a} {d.day} {d:%b}: “{r['text']}”{where}{', done' if r['done'] else ''}"
        )
    if len(lines) == 1:
        lines.append(
            f"- Nothing is planned {'this week or next' if weekly else 'this week'}."
        )
    if late := _late(rows, today):
        names = ", ".join("“" + r["text"] + "”" for r in late[:5])
        lines.append(f"- Planned earlier and still open: {names}")
    waiting = [r for r in rows if state(r) == "waiting"]
    if waiting:
        some = ", ".join(f"“{r['text']}”" for r in waiting[:6])
        lines.append(f"- Ideas waiting without a day: {len(waiting)}, such as {some}")
    return lines


# -- by voice ----------------------------------------------------------------------------

_NO_IDEA = ("I don't have an idea like that.", "ऐसा कोई आइडिया मेरे पास नहीं है।")
_WHICH_DAY = ("Which day?", "किस दिन?")
_WHAT_IDEA = ("What's the idea?", "आइडिया क्या है?")


def _which(rows: list[dict[str, Any]], hi: bool) -> str:
    names = [quoted(r, hi, False) for r in rows[:3]]
    return (
        f"कौन सा: {', या '.join(names)}?"
        if hi
        else f"Which one: {', or '.join(names)}?"
    )


def _saved(row: dict[str, Any], hi: bool) -> str:
    shown = _shown(row, _names())
    out = f"सेव कर लिया: {quoted(shown, hi)}।" if hi else f"Saved: {quoted(shown, hi)}."
    if row.get("day"):
        out += (
            f" {day_name(row['day'], hi)} के लिए रखा है।"
            if hi
            else f" It's planned for {day_name(row['day'], hi)}."
        )
    return out


def _names() -> dict[str, dict[str, Any]]:
    from trinity.server import creator

    return {c["id"]: c for c in creator.channels()}


def _apply(do: str, row: dict[str, Any], day: str, hi: bool) -> str:
    """Do one thing to one idea and say it."""
    name = quoted(row, hi, False)
    if do == "plan":
        moved = bool(row.get("day")) and row["day"] != day
        change(row["id"], day=day, done=False)
        when = day_name(day, hi)
        if hi:
            return (
                f"{name} अब {when} के लिए रख दिया।"
                if moved
                else f"{name} {when} के लिए रख दिया।"
            )
        return f"{name} moved to {when}." if moved else f"{name} is planned for {when}."
    if do == "unplan":
        change(row["id"], day="")
        return (
            f"{name} कैलेंडर से हटाकर आइडिया में रख दिया।"
            if hi
            else f"{name} is off the calendar and back in your ideas."
        )
    if do == "done":
        change(row["id"], done=True)
        return f"{name} पूरा हुआ, निशान लगा दिया।" if hi else f"Marked {name} as done."
    remove(row["id"])
    return f"{name} आइडिया हटा दिया।" if hi else f"Removed {name} from your ideas."


def _pool(do: str) -> list[dict[str, Any]]:
    rows = everything()
    if do == "unplan":
        return [r for r in rows if state(r) == "planned"]
    return rows if do == "remove" else [r for r in rows if not r["done"]]


def answer(state_: dict[str, Any], said: str) -> dict[str, Any] | None:
    """What the user said after she asked for the idea, the day, or which one. None if
    they moved on to something else."""
    from trinity import hindi
    from trinity.server import trinity_brain

    hi, need = bool(state_.get("hi")), state_.get("need")
    said = said.strip(" .,।?!")
    latin = hindi.latin(said, guess=False)
    if not said:
        return None
    if trinity_brain._NO.match(latin) or re.fullmatch(
        r"(?i)later|not now|baad mein|abhi nahin?|rehne do|leave it|skip|nothing|kuch nahin?|cancel",
        latin,
    ):
        return {"final": "ठीक है, छोड़ दिया।" if hi else "Okay, I'll leave it."}
    if need == "text":
        if len(said.split()) > 30:
            return None
        return run("idea_desk", {**state_["args"], "text": said}, said, hi)
    if need == "day":
        day = day_of(said)
        if not day:
            return None
        return run("idea_desk", {**state_["args"], "day": day}, said, hi)
    ids = list(state_.get("ids") or [])
    rows = sorted(
        (r for r in everything() if r["id"] in ids), key=lambda r: ids.index(r["id"])
    )
    order = {"first": 0, "1": 0, "one": 0, "pehla": 0, "pehle wala": 0, "पहला": 0, "second": 1, "2": 1, "two": 1,
             "doosra": 1, "dusra": 1, "दूसरा": 1, "third": 2, "3": 2, "three": 2, "teesra": 2, "तीसरा": 2}  # fmt: skip
    spot = order.get(re.sub(r"(?i)^the | one$| wala$| वाला$", "", latin).strip())
    picked = [rows[spot]] if spot is not None and spot < len(rows) else find(said, rows)
    if len(picked) != 1:
        return None
    return {"final": _apply(state_["do"], picked[0], state_.get("day", ""), hi)}


def run(name: str, args: dict[str, Any], said: str, hi: bool | None = None) -> Any:
    from trinity.trinity_voice import is_hindi

    hi = is_hindi(said) if hi is None else hi
    do = str(args.get("do") or "list")
    text, day_said = (
        str(args.get("text") or "").strip(),
        str(args.get("day") or "").strip(),
    )
    try:
        if do == "list":
            return {"final": say_list(hi)}
        if do == "week":
            return {
                "final": say_week(hi, "next" if args.get("week") == "next" else "this")
            }
        if do == "next":
            return {"final": say_next(hi)}
        if do == "day":
            return {"final": say_day(hi, day_of(day_said) or date.today().isoformat())}
        if do == "make":
            return {"final": _make(text, str(args.get("skill") or ""), hi)}
        day = day_of(day_said) if day_said else ""
        if day_said and not day:
            return {
                "ask": _WHICH_DAY[hi],
                "state": {"need": "day", "hi": hi, "args": {**args, "day": ""}},
            }
        if do == "add":
            if not text:
                return {
                    "ask": _WHAT_IDEA[hi],
                    "state": {"need": "text", "hi": hi, "args": {**args, "do": "add"}},
                }
            return {"final": _saved(add(text, args.get("channel") or "", day), hi)}
        if do not in ("plan", "unplan", "done", "remove"):
            return "Not done: idea_desk does add, list, plan, unplan, done, remove, week, day, next or make."
        if not text:
            return {"ask": ("Which idea?", "कौन सा आइडिया?")[hi],
                    "state": {"need": "text", "hi": hi, "args": {**args, "do": do}}}  # fmt: skip
        found = find(text, _pool(do))
        if do == "plan" and not day:
            if not found:
                return {"final": _NO_IDEA[hi]}
            return {
                "ask": _WHICH_DAY[hi],
                "state": {"need": "day", "hi": hi, "args": {**args, "do": "plan"}},
            }
        if not found:
            if do == "plan" and not _IT.match(
                text
            ):  # planned straight away: a new idea with its day
                row = add(text, args.get("channel") or "", day)
                shown = quoted(_shown(row, _names()), hi)
                when = day_name(day, hi)
                return {"final": f"नया आइडिया {shown}, {when} के लिए रख दिया।" if hi
                        else f"New idea {shown}, planned for {when}."}  # fmt: skip
            return {"final": _NO_IDEA[hi]}
        if len(found) > 1:
            return {"ask": _which(found, hi),
                    "state": {"do": do, "day": day, "hi": hi, "ids": [r["id"] for r in found[:3]]}}  # fmt: skip
        return {"final": _apply(do, found[0], day, hi)}
    except ValueError as why:
        known = {
            "That idea is already in your bank.": "यह आइडिया पहले से आपके बैंक में है।",
            "That isn't one of your channels.": "यह आपके जुड़े चैनलों में नहीं है।",
            "What's the idea?": _WHAT_IDEA[1],
        }
        return {"final": known.get(str(why), str(why)) if hi else str(why)}


def _make(text: str, skill: str, hi: bool) -> str:
    """Start the planned video in Claude: the one named, else today's, else the next one."""
    from trinity.server import claude_desk

    today = date.today().isoformat()
    open_ = [r for r in everything() if not r["done"]]
    if text and not _IT.match(text):
        found = find(text, open_)
    elif _IT.match(text or ""):
        found = [r for r in open_ if r["id"] == _LAST["id"]]
    else:
        found = [r for r in open_ if r["day"] == today][:1] or (
            [n] if (n := upcoming()) else []
        )
    if len(found) != 1:
        if not text and not found:
            return ("कुछ प्लान नहीं है। पहले कोई आइडिया किसी दिन के लिए रखिए।" if hi
                    else "Nothing is planned. Put an idea on a day first.")  # fmt: skip
        return _which(found, hi) if found else _NO_IDEA[hi]
    _LAST["id"] = found[0]["id"]
    return claude_desk.start(found[0]["text"], skill, "", hi)
