"""What this user asks for every day, done at once, without waiting for the AI.

Her own log showed 45 of 49 requests going to the AI, most of them one of these:
- a greeting, "can you hear me", the time asked in a whole sentence, "what can you do"
- "remember, my name is ..." and "what is my name"
- windows: minimize, maximize, close, show the desktop, a new tab
- "top 10 trending videos on X", a channel's most popular, "write a script on X"
- a WhatsApp message to someone, or to the chat that is open

A sentence is taken only when it is plainly one of these. Anything else returns None
and goes to the AI as before.
"""

from __future__ import annotations

import ctypes
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from trinity import hindi
from trinity.server import steps

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "window_state",
            "description": "Minimize, maximize or restore a window (the one in front if no app is named), "
            "or show the desktop.",
            "parameters": {
                "type": "object",
                "properties": {
                    "how": {
                        "type": "string",
                        "enum": ["minimize", "maximize", "restore", "show_desktop"],
                    },
                    "app": {"type": "string"},
                },
                "required": ["how"],
            },
        },
    }
]
NAMES = {t["function"]["name"] for t in TOOLS}

_FILL = set(
    """ok okay hey arey are achha acha suno toh to so ab abhi zara jara please now trinity tum tu aap mujhe mujhko
    hamein ek baat batao bataao bata do tell me can you could will would ki that yaar bhai sir just then and aur phir
    pehle pahle se सो is waqt right sabse ye yeh i want to know""".split()
)
_LEAD = re.compile(
    r"^(?:(?:ok|okay|hey|arey|are|achha|acha|suno|toh|to|so|ab|abhi|zara|jara|please|now|trinity|tum|tu|aap|mujhe|"
    r"then|and|aur|phir|pehle|just|yaar|bhai|ek kaam karo|can you|could you|will you|would you|i want you to|"
    r"go and|सो)\s+)+"
)
_TAIL = re.compile(
    r"(?:\s+(?:please|na|yaar|bhai|sir|abhi|now|zara|toh|trinity|for me|mere liye|ok|okay))+$"
)
_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "fifteen": 15, "twenty": 20, "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5,
        "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10}  # fmt: skip
_NTH = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
        "ninth": 9, "tenth": 10, "pehle": 1, "pehla": 1, "pehli": 1, "dusre": 2, "doosre": 2, "dusra": 2,
        "teesre": 3, "tisre": 3, "chauthe": 4, "paanchve": 5, "aathve": 8, "aathvi": 8, "aathven": 8}  # fmt: skip


class _Said:
    """A sentence in simple Latin spelling that still knows the words it came from."""

    def __init__(self, said: str) -> None:
        self.t = steps._Text(said)
        self.latin = self.t.latin.replace(",", " ")  # same length: places still fit
        start = len(self.latin) - len(self.latin.lstrip())
        if m := _LEAD.match(self.latin, start):
            start = m.end()
        end = len(self.latin.rstrip())
        if m := _TAIL.search(self.latin, start, end):
            end = m.start()
        self.start, self.core = (
            start,
            re.sub(r"\s+", " ", self.latin[start:end]).strip(),
        )
        self.words = self.latin.split()
        self.question = said.rstrip().endswith(("?", "？"))

    def own(self, m: re.Match[str], group: str, of: str = "") -> str:
        """A group's text in the user's own words (of= the string the match ran on)."""
        base = self.latin.find(of) if of else 0
        return self.t.said(base + m.start(group), base + m.end(group)).strip(" ,.।?!")


def _only(pattern: str, latin: str) -> bool:
    """The sentence is this and filler, nothing else."""
    m = re.search(rf"(?<!\S)(?:{pattern})(?!\S)", latin)
    return bool(m) and all(
        w in _FILL for w in (latin[: m.start()] + " " + latin[m.end() :]).split()
    )


# -- talk --------------------------------------------------------------------------------

_HEAR = (
    r"(?:can|could|do) you (?:hear|listen)(?: to)? me(?: now| clearly| properly)?|are you (?:there|listening|awake|"
    r"online|ready)|(?:kya )?(?:tum |aap )?(?:mujhe |meri (?:baat|awaaz) )?sun (?:rahi|rahe|sakti|sakte|pa rahi|pa rahe) ho"
)
_HOW = (
    r"how are you(?: doing| today)?|how(?:'s| s| is) it going|kya haal(?: chaal)?(?: hai| hain)?|(?:tum |aap )?"
    r"(?:kaise|kaisi) (?:ho|hain)|sab (?:theek|thik|badhiya)(?: hai)?"
)
_HELLO = r"hello|namaste|namaskar|good (?:morning|afternoon|evening)"
_CAN = (
    r"what (?:all )?(?:can|could) you do(?: for me)?|what are you capable of|what are your (?:skills|abilities|"
    r"features|capabilities)|(?:tum |aap )?(?:mere liye )?kya(?: kya)? (?:cheezein |kaam )?(?:kar (?:sakti|sakte|sakta) ho|"
    r"karne mein capable ho)"
)
_TIME = (
    r"(?:abhi )?(?:time|samay|waqt) kya (?:ho raha(?: hai)?|hua(?: hai)?|hai)|kitne baj(?:e| rahe)(?: hai| hain)?|"
    r"what(?:'s| s| is) the time|what time is it|time (?:batao|bata do)"
)
_DATE = (
    r"aaj (?:ki |ka )?(?:date|tareekh|tarikh|din) (?:kya|kaun sa|kaun si) hai|aaj kya (?:date|tareekh|din) hai|"
    r"what(?:'s| s| is) (?:the |today's )?date(?: today)?|what day is it(?: today)?"
)


def _talk(s: _Said, hi: bool) -> str | None:
    now = datetime.now()
    if _only(_TIME, s.latin):
        return hindi._time(None) if hi else f"It's {now:%I:%M %p}.".replace(" 0", " ")
    if _only(_DATE, s.latin):
        return hindi._date(None) if hi else f"Today is {now:%A, %d %B %Y}."
    if _only(_HEAR, s.latin):
        return "जी, मैं आपको सुन रही हूँ।" if hi else "Yes, I can hear you."
    if _only(_HOW, s.latin):
        return (
            "मैं बढ़िया हूँ। बताइए, क्या करना है?"
            if hi
            else "I'm doing well. What shall I do?"
        )
    if _only(_HELLO, s.latin):
        return "नमस्ते। बताइए, क्या करना है?" if hi else "Hello. What shall I do?"
    if len(s.words) <= 26 and re.search(rf"(?<!\S)(?:{_CAN})$", s.core):
        if hi:
            return (
                "मैं आपके पीसी पर ऐप खोल सकती हूँ, सर्च और क्लिक कर सकती हूँ, जो आप बोलें वह टाइप कर सकती हूँ, "
                "आपकी हाँ के बाद WhatsApp मैसेज भेज सकती हूँ, फ़ाइलें ढूँढ और संभाल सकती हूँ, YouTube के ट्रेंडिंग वीडियो "
                "निकाल सकती हूँ, स्क्रिप्ट और रिसर्च रिपोर्ट लिख सकती हूँ, और बातें याद रख सकती हूँ। बस बताइए क्या करना है।"
            )
        return (
            "I can open apps on this PC, search and click in them, type what you say, send WhatsApp messages after "
            "your yes, find and move files, find trending YouTube videos, write scripts and research reports, and "
            "remember what you tell me. Just say what to do."
        )
    return None


# -- memory ------------------------------------------------------------------------------

_KEEP = (
    r"(?:yaad rakh(?:o|na|iye)?(?: lo| lena| lijiye)?|remember(?: that| this)?|note (?:that|down|this)|"
    r"keep in mind(?: that)?|don'?t forget(?: that)?)"
)
_NAME = re.compile(
    r"(?:mera|my|(?:the )?user(?:'s| s)?) (?:naam|name)(?: hai| is)? (?P<n>\S+(?: \S+)?)(?: hai)?$"
)
_PRE_OK = set(
    "ok okay so सो ab abhi se toh to please and aur trinity now zara jara hey arey achha acha tum aap".split()
)
_MY_NAME = r"mera naam kya hai|what(?:'s| s| is) my name|do you (?:know|remember) my name|mera naam (?:batao|pata hai|yaad hai)"
_ALL = (
    r"what do you (?:remember|know)(?: about me)?|what have i (?:told|asked) you to remember|"
    r"(?:tumhe|tumhein|tumko|aapko) (?:mere baare mein )?kya(?: kya)? yaad hai"
)


def _name_in(fact: str) -> str:
    said = _Said(fact)
    m = _NAME.search(said.latin.rstrip())
    return said.own(m, "n") if m else ""


def _memory(
    s: _Said, hi: bool, tool: Callable[[str, dict[str, Any]], str]
) -> str | None:
    m = re.search(
        rf"^(?P<pre>(?:\S+\s+){{0,5}}?){_KEEP}(?:\s+(?:ki|that))?\s+(?P<fact>\S.*)$",
        s.latin.strip(),
    )
    if not m:
        m = re.search(
            rf"^(?P<pre>)(?P<fact>\S.*?)\s+(?:ye |yeh |isko |ise )?{_KEEP}\s*$",
            s.latin.strip(),
        )
    if m and all(w in _PRE_OK for w in m["pre"].split()) and not s.question:
        fact = s.own(m, "fact", s.latin.strip())
        if not fact or re.match(
            r"(?:to|ki mujhe)\b", m["fact"]
        ):  # "remember to call": a reminder
            return None
        out = tool("remember", {"fact": fact})
        if not out.startswith("Remembered"):
            return out
        name = _name_in(fact)
        if hi:
            return f"ठीक है{' ' + name if name else ''}, याद रख लिया।"
        return f"Okay{' ' + name if name else ''}, I'll remember that."
    if len(s.words) > 14:
        return None
    from trinity.server import assistant_tools

    if re.search(rf"(?<!\S)(?:{_MY_NAME})(?!\S)", s.latin):
        name = next(
            (n for f in assistant_tools.memory_facts() if (n := _name_in(f))), ""
        )
        if name:
            return f"आपका नाम {name} है।" if hi else f"Your name is {name}."
        if hi:
            return "मुझे अभी आपका नाम नहीं पता। याद रखने को कहिए, मैं रख लूँगी।"
        return "I don't know your name yet. Ask me to remember it, and I will."
    if _only(_ALL, s.latin):
        facts = assistant_tools.memory_facts(5)
        if not facts:
            return (
                "अभी मैंने कुछ याद नहीं रखा है।"
                if hi
                else "I haven't been asked to remember anything yet."
            )
        return (
            ("मुझे यह याद है: " if hi else "I remember: ")
            + "; ".join(facts)
            + ("।" if hi else ".")
        )
    return None


# -- windows -----------------------------------------------------------------------------

_THIS = r"(?:this|it|this window|the window|is window ko|isko|ise|ye|yeh|ye window|current window|window)"
_DO = r"(?: karo| kar do| kardo| kar)?"
_SHRINK = r"(?:minimi[sz]e|chhota|hide)"
_GROW = r"(?:maximi[sz]e|bada|full ?screen)"


def _app(name: str) -> str:
    """A program on this PC by that name (not a website), else ""."""
    from trinity.server import pc_control

    key = re.sub(
        r"^(the|my)\s+|\s+(browser|app|application|program|window)$",
        "",
        name.lower().strip(),
    )
    return (
        key
        if key in steps._BROWSER
        or key in pc_control._ALIASES
        or key in pc_control._start_menu_shortcuts()
        else ""
    )


# Apps people name that are not ordinary programs (Store apps): with no window, they are closed.
_WELL_KNOWN = {
    "whatsapp": "WhatsApp", "telegram": "Telegram", "spotify": "Spotify", "discord": "Discord", "claude": "Claude",
    "instagram": "Instagram", "netflix": "Netflix", "photos": "Photos", "calculator": "Calculator",
}  # fmt: skip


def _open_now(name: str) -> str:
    """An app that has a window right now, whatever kind it is (WhatsApp is a Store app)."""
    key = re.sub(
        r"^(the|my)\s+|\s+(app|application|program|window)$", "", name.lower().strip()
    )
    if not re.fullmatch(r"[a-z][a-z0-9 .+-]{1,24}", key) or key in (
        "this",
        "it",
        "that",
        "everything",
        "all",
    ):
        return ""
    try:
        from trinity.server import desktop_control as d

        return key if d._find_hwnd(key, d._APPS.get(key, key)) else ""
    except Exception:  # noqa: BLE001 - no desktop here: the AI may still know
        return ""


def _windows(
    s: _Said, hi: bool, tool: Callable[[str, dict[str, Any]], str]
) -> str | None:
    c = s.core

    def state(how: str, app: str = "") -> str:
        out = tool("window_state", {"how": how, "app": app})
        if out.startswith("I can't"):
            return out
        done = {"minimize": ("छोटा कर दिया।", "Minimized."), "maximize": ("बड़ा कर दिया।", "Maximized."),
                "show_desktop": ("डेस्कटॉप दिखा दिया।", "Here's the desktop.")}[how]  # fmt: skip
        return done[0] if hi else done[1]

    if re.fullmatch(
        rf"show(?: me)?(?: the| my)? desktop|go to(?: the)? desktop|desktop dikhao|{_SHRINK} (?:everything|all(?: the)?"
        rf"(?: windows)?)|sab(?: kuch| windows)? {_SHRINK}{_DO}",
        c,
    ):
        return state("show_desktop")
    for how, word in (("minimize", _SHRINK), ("maximize", _GROW)):
        if re.fullmatch(rf"{word}{_DO}(?: {_THIS})?|{_THIS}(?: ko)? {word}{_DO}", c):
            return state(how)
        if (
            m := re.fullmatch(rf"{word} (?P<a>.+)|(?P<b>.+?)(?: ko)? {word}{_DO}", c)
        ) and (app := _app(m["a"] or m["b"]) or _open_now(m["a"] or m["b"])):
            return state(how, app)
        if m and (
            name := _WELL_KNOWN.get((m["a"] or m["b"]).strip())
        ):  # closed: say so at once
            return f"{name} अभी खुला नहीं है।" if hi else f"{name} is not open."
    if re.fullmatch(
        r"(?:open )?(?:a )?(?:new|naya|nayi) tab(?: kholo| khol do| open karo)?", c
    ):
        out = tool("desktop_keys", {"keys": "ctrl+t", "app": ""})
        return (
            ("नया टैब खोल दिया।" if hi else "Opened a new tab.")
            if out.startswith("Pressed")
            else out
        )
    if re.fullmatch(
        r"close (?:this |the |that )?tab|(?:ye |yeh |is )?tab(?: ko)? (?:band|close)"
        + _DO,
        c,
    ):
        return tool("desktop_keys", {"keys": "ctrl+w", "app": ""})
    if re.fullmatch(rf"close {_THIS}|{_THIS}(?: ko)? (?:band|close){_DO}", c):
        return tool("desktop_keys", {"keys": "alt+f4", "app": ""})
    m = re.fullmatch(
        r"(?:close|quit|exit) (?P<a>.+)|(?P<b>.+?)(?: ko)? (?:band|close|quit)" + _DO, c
    )
    if m and (app := _app(m["a"] or m["b"])):
        return tool("close_app", {"name": app})
    return None


def run(name: str, args: dict[str, Any], said: str) -> str:
    """window_state: the window in front, or the named app's."""
    from trinity.server import desktop_control as d

    how, app = (
        str(args.get("how", "")).lower(),
        str(args.get("app", "") or "").lower().strip(),
    )
    if how == "show_desktop":
        d.press("win+d")
        return "Showing the desktop."
    code = {"minimize": 6, "maximize": 3, "restore": 9}.get(how)
    if code is None:
        return "I can minimize, maximize or restore a window, or show the desktop."
    if app in ("", "this", "it", "active", "current"):
        hwnd = d._front()
    else:
        if app in ("edge", "microsoft edge"):
            app = d._edge_or_stand_in()
        hwnd = d._find_hwnd(app, d._APPS.get(app, app))
    if not hwnd:
        return f"I can't see a window for {app or 'that'}. Is it open?"
    title = ctypes.create_unicode_buffer(120)
    ctypes.windll.user32.GetWindowTextW(hwnd, title, 120)
    ctypes.windll.user32.ShowWindow(hwnd, code)
    return f"{how.capitalize()}d {title.value[:60]}."


# -- research ----------------------------------------------------------------------------

_KIND = r"(?:most viewed|most popular|most watched|trending|popular|viral|latest|best)"
_N = r"(?:\d{1,2}|" + "|".join(_NUM) + ")"
_ABOUT = r"(?:on|about|for|of|related to|regarding|par|pe|ke upar|ke baare mein|se related|ke related)"
_CUT = re.compile(
    r"\s+(?:that|which|so that|and i|and give|and tell|and write|jo|jis|jin|taki|on youtube|from youtube|in youtube|"
    r"youtube par|youtube pe|ki list|list)\b.*$"
)
_VERBS = r"(?:search karo|dhundho|nikalo|nikal ke do|nikal do|batao|bata do|dikhao|do|chahiye|find karo|de do|lao)"
_ASK = (
    r"(?:(?:find|get|give me|show me|search(?: for)?|list|tell me|look for|fetch|open youtube and search(?: for)?|"
    r"go and find)\s+)?(?:the\s+|me\s+)?"
)


def _count(text: str | None, default: int = 10) -> int:
    if not text:
        return default
    return min(max(int(text) if text.isdigit() else _NUM.get(text, default), 1), 30)


def _topic(s: _Said, m: re.Match[str], group: str = "topic") -> str:
    cut = _CUT.sub("", m[group])
    topic = s.t.said(
        s.latin.find(s.core) + m.start(group),
        s.latin.find(s.core) + m.start(group) + len(cut),
    )
    topic = re.sub(r"^(?:the|this|a)\s+", "", topic.strip(" ,.।?!"), flags=re.I)
    return topic if 0 < len(topic.split()) <= 8 else ""


def _script_of(c: str) -> int | None:
    """Which video's script: "the 8th video's script", "script of number 3"."""
    nth = "|".join(_NTH)
    m = re.search(
        rf"(?:(?P<a>\d{{1,2}})(?:st|nd|rd|th)?|(?P<b>{nth}))(?: number| no| wale| wali| wala| nambar)?(?: video)?"
        rf"(?:'s| s| ki| ka| ke)? script|script (?:of|for)(?: the)?(?: video)?(?: number| no)? ?"
        rf"(?:(?P<c>\d{{1,2}})(?:st|nd|rd|th)?|(?P<d>{nth}))",
        c,
    )
    if not m:
        return None
    return int(m["a"] or m["c"]) if (m["a"] or m["c"]) else _NTH[m["b"] or m["d"]]


def _research(s: _Said, tool: Callable[[str, dict[str, Any]], str]) -> str | None:
    c = s.core
    if not re.search(r"\b(videos?|script|topics?)\b", c):
        return None
    if "channel" in c:  # a channel's most popular, and maybe one's script
        m = re.fullmatch(
            rf"{_ASK}(?:top\s+)?(?P<n>{_N})?\s*(?:{_KIND}\s+)?(?P<n2>{_N})?\s*videos? (?:of|from|on|by)"
            rf"(?: the)?(?: channel)? (?P<topic>.+?)(?: channel)?(?P<more> and .*| aur .*)?",
            c,
        ) or re.fullmatch(
            rf"(?P<topic>.+?) channel (?:ke|ki|ka|se) (?:top\s+)?(?P<n>{_N})?\s*(?:{_KIND}\s+)?(?P<n2>{_N})?\s*videos?"
            rf"(?P<more>.*)",
            c,
        )
        if not m or not re.search(rf"\btop\b|{_KIND}|{_N} videos", c):
            return None
        channel = _topic(s, m)
        nth = _script_of(c) if "script" in c else None
        if not channel or ("script" in c and nth is None):
            return None
        return tool(
            "background_research",
            {
                "kind": "channel_videos",
                "channel": channel,
                "count": _count(m["n"] or m["n2"]),
                "script_of": nth,
            },
        )
    if "script" in c:  # a script from nothing but a topic
        m = re.fullmatch(
            r"(?:write|make|create|generate|give)(?: me)?(?: a| an| the)?(?: (?P<len>\d+ ?(?:second|sec|minute|min)s?))?"
            r"(?: youtube| video| short| shorts| reel)* script (?:on|about|for|of) (?P<topic>.+?)"
            r"(?: in (?P<lang>hindi|english|hinglish))?",
            c,
        ) or re.fullmatch(
            r"(?P<topic>.+?) (?:par|pe|ke upar|ke baare mein)(?: ek)?(?: (?P<len>\d+ ?(?:second|sec|minute|min)s?)(?: ki)?)?"
            r"(?: youtube| video| short)* script (?:likho|likh do|banao|bana do|chahiye)(?P<lang>)",
            c,
        )
        topic = _topic(s, m) if m else ""
        if not topic:
            return None
        return tool(
            "background_research",
            {
                "kind": "script",
                "topic": topic,
                "language": m["lang"] or "",
                "length": m["len"] or "",
            },
        )
    m = re.fullmatch(  # "top 10 trending videos on X"
        rf"{_ASK}(?P<top>top\s+)?(?P<n>{_N})?\s*(?P<kind>{_KIND})?\s*(?P<n2>{_N})?\s*(?:video\s+)?"
        rf"(?:videos?|(?P<kind2>trending) topics?|topics?) {_ABOUT} (?P<topic>.+)",
        c,
    ) or re.fullmatch(  # "X par 5 trending videos dhundho"
        rf"(?P<topic>.+?) {_ABOUT} (?P<top>top\s+)?(?P<n>{_N})?\s*(?P<kind>{_KIND})?\s*(?P<n2>{_N})?\s*videos?"
        rf"(?P<kind2>)(?: ki list)?(?: {_VERBS})?",
        c,
    )
    if not m or not (m["top"] or m["n"] or m["n2"] or m["kind"] or m["kind2"]):
        return None
    topic = _topic(s, m)
    if not topic or re.fullmatch(
        r"(?:this|that|it|is|us|ye|here|yahan)(?: topic| particular topic)?",
        topic,
        re.I,
    ):
        return None
    when = (
        "any"
        if m["kind"] in ("most viewed", "most popular", "most watched", "best")
        else ""
    )
    return tool(
        "background_research",
        {
            "kind": "topic_videos",
            "topic": topic,
            "count": _count(m["n"] or m["n2"]),
            "when": when,
        },
    )


# -- the creator desk --------------------------------------------------------------------

_MY = r"(?:my|our|mere|mera|meri|apne|apna|hamare|hamara)"
_IG = r"(?:instagram|insta)"
_IGP = rf"{_IG}(?: page| pages| account| profile| handle| id)?"
_STATS = (
    rf"\b{_MY} (?:youtube |yt )?(?:channels?(?: ke| ka| ki| s)? )?(?:stats|statistics|analytics|numbers|aankde)\b|"
    rf"\b(?:the )?(?:youtube|channels?) (?:ke |ka |ki )?(?:stats|statistics|analytics)\b|"
    rf"\bhow (?:is|are) {_MY} (?:youtube )?channels? doing\b|\b{_MY} channels? kais[ae] chal rah[aei] (?:hai|hain)\b"
    # "stats" as the ear often writes it, taken only when that is the whole request
    r"|^(?:(?:check|show|tell me|give me|what are)\s+)?(?:the |my )?(?:youtube|channels?) starts$"
    # Instagram pages, and the plain count questions
    rf"|\b{_MY} {_IGP}(?: ke| ka| ki| s)? (?:stats|statistics|analytics|numbers|aankde|followers)\b"
    rf"|\b{_IG} (?:ke |ka |ki )?(?:stats|statistics|analytics)\b|\bhow (?:is|are) {_MY} {_IGP} doing\b"
    rf"|^(?:check|dekho|show(?: me)?) {_MY} {_IGP}$|^{_MY} {_IGP} (?:check karo|dekho|dikhao|kaisa chal raha hai)$"
    rf"|\bhow many (?:{_IG} |youtube )?(?:followers|subscribers) (?:do|have) (?:i|we)\b"
    rf"|\b{_MY} (?:(?:{_IGP}|youtube|channel) (?:par |pe |ke |ka |ki )?)?(?:kitne (?:followers|subscribers)|"
    rf"(?:followers|subscribers) kitne)\b"
    rf"|\b(?:{_IG}|youtube) (?:par |pe )(?:{_MY} )?kitne (?:followers|subscribers)\b"
    rf"|\b{_MY} (?:{_IG} |youtube )?(?:followers?|subscribers?) count\b"
)
_WEEK = (
    r"\bhow many (?:videos?|shorts|reels?|posts?)\b.*\b(?:upload(?:ed)?|post(?:ed)?|publish(?:ed)?|made)\b.*\b(?:this week|is hafte)\b|"
    r"\b(?:this week|is hafte)\b.*\b(?:how many|kitne|kitni)\b.*\b(?:upload(?:ed)?|post(?:ed)?)\b|"
    r"\b(?:is hafte|this week)\b.*\b(?:kitne|kitni) (?:videos?|shorts|reels?|posts?)\b.*\b(?:upload|post|daale|dale)\b|"
    r"\b(?:kitne|kitni) (?:videos?|shorts|reels?|posts?)\b.*\b(?:upload|post)\b.*\b(?:is hafte|this week)\b|"
    r"\b(?:this week s|weekly|is hafte ke) uploads?\b|\b(?:this week s|weekly|is hafte k[ei]) (?:posts?|reels?)\b"
)
_REPORT = (
    rf"\b(?:send|give|show|make|prepare|get|bhejo|do|dikhao|banao)\b.*\b(?:creator|channels?|weekly|youtube|instagram|growth) "
    rf"(?:ki |ka |progress )?report\b|\b(?:creator|channels?|weekly|youtube|instagram|growth) (?:ki |ka |progress )?report\b.*"
    rf"\b(?:send|give|show|make|prepare|bhejo|do|de do|dikhao|banao|bana do|chahiye)\b|"
    rf"(?:^|\s)(?:make|prepare|give|write)(?: me)? (?:a |the |{_MY} )?(?:content |channel |weekly |growth |youtube )?plan"
    rf"(?: for (?:this week|the week|{_MY} channels?|youtube|{_MY} content|{_MY} videos))?$|"
    rf"\b(?:content |channel |weekly |growth |{_MY} )plan (?:banao|bana do|do|de do|chahiye)\b|"
    r"\bwhere (?:are we|am i) lagging\b|\bhum kahan (?:peeche|piche) hain\b"
)
_GOALS = (
    rf"\bhow (?:close|far|near) (?:am i|are we) (?:to|from) (?:{_MY}|the) goals?\b|\b(?:{_MY} |the )?goals? (?:kitn[aie] )"
    rf"(?:door|dur|paas|pura|poora|bacha)\b|\b(?:{_MY} )?goals? (?:progress|status)\b|\bhow (?:are|is) {_MY} goals? (?:going|doing)\b"
)
_LIST = (
    rf"which (?:channels|pages) (?:are you|do you) track(?:ing)?|"
    rf"(?:what are |show |list )?{_MY} (?:channels|pages|{_IG} pages)(?: kaun se hain| batao| dikhao)?"
)


def _named(core: str) -> str:
    """One of the user's own channels, if the sentence names it."""
    from trinity.server import creator

    flat = re.sub(r"[\W_]+", "", core.lower())
    return next(
        (
            c["name"]
            for c in creator.channels()
            if len(c["name"]) > 2 and creator._squash(c["name"]) in flat
        ),
        "",
    )


_BRIEF = r"(?:(?:morning|daily|creator|channels?|subah ka|subah ki|roz ka|roz ki) )?brief(?:ing)?"
_BRIEF_NOW = (
    rf"(?:(?:give|tell|read)(?: me)? |what is |what s |show(?: me)? )?(?:{_MY} |the |today s |todays |aaj ka |aaj ki )?"
    rf"{_BRIEF}(?: for today| do| de do| sunao| suna do| batao| bata do| dijiye)?|brief me|"
    rf"what s new (?:on|with) {_MY} (?:channels?|pages?)|{_MY} (?:channels?|pages?) (?:par|pe|mein) kya naya hai"
)
_ON = r"(?:on|start|chalu|shuru|enable)"
_OFF = r"(?:off|stop|band|disable)"
# the ear's "7:30" and "7.45 p.m." arrive here as "7 30" and "7 45 p m"
_AT_TIME = r"(?P<t>\d{1,2}(?:[:. ]\d\d)?(?: ?(?:am|pm|a m|p m))?)(?: baje)?"


def _brief(c: str) -> dict[str, Any] | None:
    """The daily brief: say it now, switch it, or move its time. None for anything else."""
    if re.fullmatch(_BRIEF_NOW, c):
        return {"do": "brief"}
    for on, word in ((True, _ON), (False, _OFF)):
        for what, key in (
            (_BRIEF, "on"),
            (r"milestone alerts?", "alerts"),
            (r"(?:sunday|weekly) report", "sunday"),
        ):
            if re.fullmatch(
                rf"(?:turn |switch )?{word} (?:the |{_MY} )?{what}|(?:turn |switch )(?:the |{_MY} )?{what} {word}|"
                rf"(?:the |{_MY} )?{what}(?: ko)? {word}(?: karo| kar do| kijiye)?",
                c,
            ):
                return {"do": "brief_set", key: on}
    for what, key in ((_BRIEF, "at"), (r"(?:sunday|weekly) report", "sunday_at")):
        m = re.fullmatch(
            rf"(?:(?:give|send)(?: me)? |set |change |move )?(?:{_MY} |the )?{what}(?: time)?(?: to| at| ko)?(?: subah| shaam)? {_AT_TIME}"
            rf"(?: par| pe| ko)?(?: do| dena| dijiye| karo| kar do)?",
            c,
        )
        if m:
            at = re.sub(r"^(\d{1,2})[. ](\d\d)", r"\1:\2", m["t"])
            return {
                "do": "brief_set",
                key: at.replace("a m", "am").replace("p m", "pm"),
            }
    return None


def _where(c: str) -> str:
    """ "instagram" or "youtube" when the sentence is about only one of them."""
    gram = bool(re.search(rf"\b(?:{_IG}|followers?|reels?)\b", c))
    tube = bool(re.search(r"\b(?:youtube|yt|subscribers?|shorts)\b", c))
    return "instagram" if gram and not tube else "youtube" if tube and not gram else ""


def _creator(s: _Said, tool: Callable[[str, dict[str, Any]], str]) -> str | None:
    c = s.core
    if len(s.words) > 22:
        return None
    if (ask := _brief(c)) is not None:
        return tool("creator_desk", ask)
    for pattern in (  # "add my Instagram page X", "mera Instagram page jodo X", "add X on Instagram"
        rf"(?:add|track)(?: {_MY})? {_IGP}(?: called| named)?(?: (?P<ch>.+))?",
        rf"{_MY} {_IGP} (?:add karo|jodo|jod do|track karo)(?: (?P<ch>.+))?",
        rf"(?P<ch>.+?)(?: naam ka| ko)? {_MY} {_IGP}(?: hai)?(?: isko| ise| usko)? (?:add karo|jodo|jod do|track karo)",
        rf"(?:add|track) (?P<ch>.+?) (?:on|in) {_IG}",
    ):
        if (m := re.fullmatch(pattern, c)) and len((m["ch"] or "").split()) <= 5:
            name = s.own(m, "ch", s.core) if m["ch"] else ""
            return tool(
                "creator_desk", {"do": "add", "kind": "instagram", "channel": name}
            )
    for pattern in (  # "add my channel X", "X mera channel hai", "mera channel jodo X"
        rf"(?:add|track|follow)(?: {_MY})?(?: youtube)? channel(?: called| named)? (?P<ch>.+)",
        rf"{_MY}(?: youtube)? channel (?:add karo|jodo|jod do|track karo) (?P<ch>.+)",
        rf"(?P<ch>.+?)(?: naam ka| ko)? {_MY}(?: youtube)? channel(?: hai)?(?: isko| ise| usko)? (?:add karo|jodo|jod do|track karo)",
        r"(?P<ch>.+?) channel(?: ko)? (?:add karo|jodo|jod do|track karo)",
    ):
        if (m := re.fullmatch(pattern, c)) and 0 < len(m["ch"].split()) <= 6:
            return tool(
                "creator_desk",
                {"do": "add", "kind": "youtube", "channel": s.own(m, "ch", s.core)},
            )
    for do, pattern in (
        ("week", _WEEK),
        ("goals", _GOALS),
        ("report", _REPORT),
        ("stats", _STATS),
    ):
        if re.search(pattern, c):
            return tool(
                "creator_desk",
                {
                    "do": do,
                    "channel": ""
                    if do == "report"
                    else " ".join(x for x in (_where(c), _named(c)) if x),
                },
            )
    if re.fullmatch(_LIST, c):
        return tool("creator_desk", {"do": "list", "channel": _where(c)})
    return None


_FILM = r"(?:video|animation|animated video|short|shorts|reel)"
_MAKE = r"(?:make|create|generate|produce|start|build)"
_WISH = r"(?:(?:i want to|i wanna|i need to|i d like to|i would like to|let s|we need to|go and|go to claude and)\s+)?"
_WITH = r"(?:using|with|through|via|by using)"
_BANAO = r"(?:banao|bana do|banani hai|banana hai|generate karo|create karo|bana ke do|banwao)"


_CLAUDE_NOW = (
    r"(?:is|has) claude (?:done|finished|ready|still working|working|busy)(?: yet| now)?|what is claude doing(?: now)?|"
    r"(?:is|check if) (?:my|the) video(?: is)? (?:ready|done|finished)(?: yet| in claude)?|check (?:on )?claude|"
    r"claude ka kaam (?:ho gaya|hua|khatam hua|pura hua)(?: kya)?|claude kya kar raha hai|"
    r"(?:mera |meri )?video (?:ban gaya|ban gayi|ready hai|ho gaya)(?: kya)?"
)


def _claude(s: _Said, tool: Callable[[str, dict[str, Any]], str]) -> str | None:
    """ "Make a video on X with the Y skill": the job goes to Claude."""
    c = s.core
    if re.fullmatch(_CLAUDE_NOW, c):
        return tool("claude_status", {})
    if not re.search(rf"\b{_FILM}\b", c) or len(s.words) > 34:
        return None
    m = (
        re.fullmatch(  # use the Y skill to make a video on X
            rf"{_WISH}use(?: the| my)? (?P<skill>.+?)(?: skill| style)? (?:to|and) {_MAKE}(?: me)?(?: a| an| the)?(?: new)? "
            rf"{_FILM} (?:on|about|for|of) (?P<topic>.+)",
            c,
        )
        or re.fullmatch(  # make a video on X [using the Y skill]
            rf"{_WISH}{_MAKE}(?: me)?(?: a| an| one| the)?(?: new)? {_FILM}(?: for me)? (?:on|about|for|of)(?: the topic(?: of)?)? "
            rf"(?P<topic>.+?)(?: (?:in claude )?{_WITH}(?: the| my)? (?P<skill>.+?)(?: skill| style)?)?(?: in claude)?",
            c,
        )
        or re.fullmatch(  # Y skill se X par video banao
            rf"(?P<skill>.+?)(?: skill| style)? (?:se|ka use karke) (?P<topic>.+?) (?:par|pe|ke upar|ke baare mein)(?: ek)? {_FILM} {_BANAO}",
            c,
        )
        or re.fullmatch(  # X par [Y skill se] video banao [Y skill se]
            rf"(?P<topic>.+?) (?:par|pe|ke upar|ke baare mein)(?: ek)?(?: (?P<skill>.+?)(?: skill| style)? (?:se|ka use karke))?"
            rf"(?: ek)? {_FILM} {_BANAO}(?: (?P<skill2>.+?)(?: skill| style)? (?:se|ka use karke))?",
            c,
        )
    )
    if not m:
        return None
    topic = s.own(m, "topic", s.core)
    groups = m.groupdict()
    skill = next(
        (s.own(m, g, s.core) for g in ("skill", "skill2") if groups.get(g)), ""
    )
    if not topic or len(topic.split()) > 14 or len(skill.split()) > 4:
        return None
    if re.fullmatch(
        r"(?:this|that|it|is|us|ye|yeh)(?: topic| particular topic)?", topic, re.I
    ):
        return None  # "on this topic": which one is in the talk before, the AI knows
    return tool("claude_video", {"topic": topic, "skill": skill})


# -- WhatsApp ----------------------------------------------------------------------------

_HIM = r"(?:him|her|them|this one|this person|this chat|this contact|usko|use|isko|ise|inko|unko)"
_MSG = r"(?:message|msg)"
_SEND = (
    r"(?:karo|kar do|kardo|bhejo|bhej do|likho|likh do|karna hai|bhejna hai|likhna hai)"
)
_NOT_WHO = re.compile(
    r"\b(and|then|aur|phir|open|search|kholo|video|youtube|channel|email|mail|sms|telegram)\b"
)


def _whatsapp(s: _Said, tool: Callable[[str, dict[str, Any]], str]) -> str | None:
    c = s.core
    if not re.search(rf"\b(?:{_MSG}|whatsapp)\b", c):
        return None
    m = re.fullmatch(
        rf"(?:write|send|type|likho|likh do|bhejo|bhej do)(?: a| the| ek)?(?: whatsapp)? {_MSG}(?: to)? {_HIM}"
        rf"(?: (?:saying|that|ki) (?P<text>.+))?",
        c,
    ) or re.fullmatch(
        rf"{_HIM}(?: whatsapp (?:par|pe))? {_MSG} {_SEND}(?: (?:ki )?(?P<text>.+))?", c
    )
    if m:
        return tool(
            "whatsapp_message",
            {"here": True, "message": s.own(m, "text", s.core) if m["text"] else ""},
        )
    m = (
        re.fullmatch(
            rf"(?:send|write|drop|type)(?: a| the)?(?: whatsapp)? (?:{_MSG}|text) to (?P<who>.+?)(?: on whatsapp)?"
            rf"(?: (?:saying|that) (?P<text>.+))?",
            c,
        )
        or re.fullmatch(
            rf"(?:whatsapp|{_MSG}) (?P<who>(?:my |mere |meri )?\S+(?: \S+)?)(?: on whatsapp)?(?: (?:saying|that) (?P<text>.+))?",
            c,
        )
        or re.fullmatch(
            rf"(?:whatsapp (?:par|pe) )?(?P<who>.+?) ko(?: whatsapp (?:par|pe))?(?: ek)? (?:{_MSG}|whatsapp) {_SEND}"
            rf"(?: (?:ki )?(?P<text>.+))?",
            c,
        )
    )
    if not m or _NOT_WHO.search(m["who"]) or len(m["who"].split()) > 4:
        return None
    who = re.sub(
        r"^(?:my|mere|meri|mera|apne|apni)\s+", "", s.own(m, "who", s.core), flags=re.I
    )
    if not who or re.fullmatch(_HIM, m["who"]):
        return None
    hindi_name = who if re.search(r"[\u0900-\u097f]", who) else ""
    return tool(
        "whatsapp_message",
        {
            "contact": _KIN.get(who, who),
            "contact_hindi": hindi_name,
            "message": s.own(m, "text", s.core) if m["text"] else "",
        },
    )


# English words for family, as Hindi speech-to-text writes them: the name they are saved under.
_KIN = {
    "ब्रदर": "Brother",
    "सिस्टर": "Sister",
    "मॉम": "Mom",
    "डैड": "Dad",
    "फ्रेंड": "Friend",
    "मम्मी": "Mummy",
}


_IDEA = r"(?:video |content |reel |short |shorts )?idea"
_IDEA_KEEP = r"(?:save|add|note(?: down)?|write(?: down)?|store|keep|remember|record)"
_IDEA_DET = rf"(?: this| an?| one| new| another| {_MY})*"
_KARO = r"(?:karo|kar lo|kar do|kar lena|kar dena|lo|le lo|do|de do|kijiye|kar lijiye|lijiye)"
_A_FILM = r"(?:idea|video|reel|short)"
_WALA = r"(?: wala| wali| wale| ka| ki)?"
_DONE_EN = r"(?:done|made|finished|complete|completed|uploaded|posted)"
_DONE_HI = (
    r"(?:ho gaya|ho gayi|ban gaya|ban gayi|done hai|done ho gaya|complete ho gaya|pura ho gaya|upload ho gaya|"
    r"upload ho gayi|upload kar diya|upload kar di|bana liya|bana li|bana diya|post kar diya|post kar di|done kar do|"
    r"done karo)"
)
_SET_HI = r"(?:plan|schedule|rakho|rakh do|rakh dena|set|shift|daal do|daalo)(?: ?(?:karo|kar do|kar dena))?"
_NOT_A_VIDEO = re.compile(
    r"(?:call|calls|meeting|chat|conference|interview|appointment)\b"
)


def _chan_words() -> str:
    """The user's own channel names as one pattern (one that fits nothing when there is none)."""
    from trinity.server import creator

    names = {
        " ".join(steps._Text(c["name"]).latin.lower().split())
        for c in creator.channels()
    }
    names = [re.escape(n) for n in sorted(names, key=len, reverse=True) if len(n) > 2]
    return "|".join(names) if names else r"(?!x)x"


def _ideas(
    s: _Said, tool: Callable[[str, dict[str, Any]], str], desktop: bool
) -> str | None:
    """The idea bank and the content calendar: keep an idea, plan it on a day, see the week."""
    c = s.core
    if len(s.words) > 36 or not re.search(
        r"\b(?:ideas?|videos?|reels?|shorts?|content|calendar|schedule|plan|unplan|reschedule|move|shift|put|slot|"
        r"banana|banani|banau|banaun|make|making|create|upload|uploading|uploaded|post|posting|posted|shoot|shooting|"
        r"finished|completed|next|agl[ai]|mark|tick|check|it|isko|ise|usko)\b",
        c,
    ):
        return None
    from trinity.server import ideas

    day, ch = ideas.DAY_WORDS, _chan_words()
    week = rf"(?P<w>this week|next week|is hafte|agle hafte|{day})"

    def own(m: re.Match[str], group: str) -> str:
        return s.own(m, group, s.core) if m.groupdict().get(group) else ""

    def call(**args: Any) -> str:
        return tool("idea_desk", {k: v for k, v in args.items() if v})

    def view(m: re.Match[str]) -> str:
        w = m.groupdict().get("w") or "this week"
        if w in ("this week", "is hafte"):
            return call(do="week", week="this")
        if w in ("next week", "agle hafte"):
            return call(do="week", week="next")
        return call(do="day", day=w)

    if desktop:  # "make today's video": the planned one goes to Claude
        for pattern in (
            rf"{_WISH}{_MAKE}(?: me)? (?:today s|todays|aaj ka|{_MY} next|the next|{_MY} planned|the planned|"
            rf"today s planned) (?:video|idea|one)(?: in claude)?(?: {_WITH}(?: the| my)? (?P<skill>.+?)(?: skill| style)?)?"
            rf"(?: in claude)?",
            rf"(?:(?P<skill>.+?)(?: skill| style)? se )?(?:aaj ka|aaj wala|aaj ki|aaj wali|agla|agli|plan wala|planned) "
            rf"(?:video|idea) (?:{_BANAO}|shuru karo|start karo|shuru kar do)",
        ):
            if (m := re.fullmatch(pattern, c)) and len((m["skill"] or "").split()) <= 4:
                return call(do="make", skill=own(m, "skill"))
    for pattern in (  # the bank
        rf"(?:what are|what re|show(?: me)?|list|tell me|read(?: out)?|open)(?: all)? (?:{_MY} |the )(?:saved |video |content )*"
        rf"(?:ideas|idea bank|idea list)",
        rf"{_MY} (?:saved |video |content )*(?:ideas?|idea bank)(?: batao| dikhao| sunao| kya hai| kaun se hai| kya kya hai)",
        rf"{_MY} (?:saved |video |content )*(?:ideas|idea bank)",
        r"(?:the )?idea bank(?: dikhao| kholo| batao| mein kya hai)?",
        rf"how many (?:video |content )?ideas (?:do i have|have i (?:got|saved)|are (?:there|saved|waiting|left))"
        rf"(?: in (?:{_MY} |the )?(?:idea )?bank)?",
        r"(?:mere paas )?kitne (?:video )?ideas? (?:hai|bache hai|baaki hai|pade hai|save hai)",
        r"(?:mere paas )?(?:kaun se|kya kya) (?:video )?ideas? (?:hai|bache hai|baaki hai)",
    ):
        if re.fullmatch(pattern, c):
            return call(do="list")
    for pattern in (  # the calendar: a week or a day
        rf"(?:what(?: is| s)|show(?: me)?|tell me|read(?: out)?|open)(?: on)? (?:{_MY} |the )?(?:content|video|upload|posting) "
        rf"(?:calendar|schedule|plan)(?: (?:for |of |on )?{week})?",
        rf"what(?: is| s) (?:{_MY} |the )?plan (?:for |of )?(?P<w>this week|next week)",
        rf"what (?:video|videos|content) (?:is|are|have i|do i have) (?:planned|scheduled)(?: (?:for |on )?{week})?",
        rf"what (?:am i|are we|do i have to|should i|will i) (?:making|make|uploading|upload|posting|post|shooting|shoot)"
        rf"(?: (?:on|for))? {week}",
        rf"which (?:video|idea) (?:is|s) (?:planned )?(?:for|on) {week}",
        rf"{week}(?: ko| ke liye| mein)? (?:kya|kaun sa video|kaunsa video|kaun si video) (?:banana|banani|upload karna|"
        rf"post karna|dalna|daalna) hai",
        rf"{week} ka (?:content |video )(?:plan|calendar|schedule)(?: kya hai| batao| dikhao| sunao)?",
        r"(?P<w>is hafte|agle hafte) ka plan(?: kya hai| batao| dikhao| sunao)",
        rf"(?:{_MY} )?(?:content|video) (?:calendar|schedule)(?: dikhao| batao| kya hai| sunao)?",
    ):
        if m := re.fullmatch(pattern, c):
            return view(m)
    for pattern in (  # what comes next
        r"what should i (?:make|create|shoot|post|upload|work on) (?:next|now)",
        rf"what(?: is| s) (?:next|up next) (?:on|in) (?:{_MY} |the )?(?:content |video )?(?:calendar|plan|idea bank|ideas)",
        rf"(?:what(?: is| s) )?(?:{_MY} |the )?next (?:video|idea)(?: idea)?(?: to make)?",
        rf"(?:{_MY} )?agl[ai] (?:video|idea) (?:kya|kaun sa|kaunsa|kaun si) hai",
        r"(?:ab )?(?:kya|kaun sa video|kaunsa video) (?:banau|banaun|banana hai|banaye|banayein)",
    ):
        if re.fullmatch(pattern, c):
            return call(do="next")
    if not s.question:  # a new idea
        for pattern in (
            rf"{_IDEA_KEEP}{_IDEA_DET} {_IDEA}(?: (?:for|in) (?P<ch>{ch}))?(?: (?:that|is|about|on|of|ki|hai ki|called|titled))?"
            rf"(?: (?P<text>.+))?",
            rf"(?:(?:i have|i ve got|i got|here is|here s|got) )?(?:a |an |one |another |new |a new )?(?:video|content|reel|"
            rf"short|shorts) idea(?: (?:for|in) (?P<ch>{ch}))?(?: (?:that|is|about|on|of|called))? (?P<text>.+)",
            r"(?:i have|i ve got|i got) (?:a |an |one |another |a new )?(?:video|content|reel|short|shorts) idea",
            rf"(?:ek |naya |new |ek naya |{_MY} )?(?:video )?idea(?: (?P<ch>{ch}) ke liye)? (?:save|add|note|likh|store|rakh)"
            rf"(?: ?{_KARO})?(?: (?P<text>.+))?",
            rf"(?P<text>.+?)(?: ka| wala| ye| yeh| par| pe)? (?:video )?idea (?:save|add|note|likh|store|rakh)(?: ?{_KARO})?",
            r"(?:mere paas )?(?:ek |naya |ek naya )?video (?:ka )?idea hai(?: ki)?(?: (?P<text>.+))?",
        ):
            if not (m := re.fullmatch(pattern, c)):
                continue
            text, on = own(m, "text"), ""
            if len(text.split()) > 30:
                return None
            if text and (d := re.fullmatch(rf"(?P<t>.+) for (?P<d>{day})", m["text"])):
                text, on = (
                    s.own(d, "t", m["text"]),
                    d["d"],
                )  # "... for Friday": planned at once
            return call(do="add", text=text, channel=own(m, "ch"), day=on)
    waiting = None

    def known(text: str, only: str = "") -> bool:
        """These words mean an idea that is in the bank (only="planned": one that has a day)."""
        nonlocal waiting
        if waiting is None:
            waiting = [r for r in ideas.everything() if not r["done"]]
        return bool(ideas.find(text, [r for r in waiting if not only or r["day"]]))

    for pattern in (  # off the calendar
        rf"(?:take|remove|pull)(?: the| my| {_MY})? (?P<text>.+?)(?: {_A_FILM})? (?:off|from|out of) (?:the |{_MY} )?"
        rf"(?:content |video )?(?:calendar|schedule|plan)",
        rf"unplan(?: the| my)? (?P<text>.+?)(?: {_A_FILM})?",
        rf"(?P<text>.+?){_WALA}(?: {_A_FILM})?(?: ko)? (?:calendar|schedule|plan) se (?:hatao|hata do|nikal do|nikalo)",
    ):
        if (m := re.fullmatch(pattern, c)) and known(own(m, "text"), "planned"):
            return call(do="unplan", text=own(m, "text"))
    for pattern in (  # out of the bank
        rf"(?:delete|remove|drop|discard|cancel|scrap)(?: the| my| {_MY})? (?P<text>.+?) idea(?: from (?:{_MY} |the )?"
        rf"(?:idea bank|ideas|bank|list))?",
        rf"(?:delete|remove|drop|discard|scrap)(?: the| my| {_MY})? idea(?: of| about| on| called)? (?P<text>.+?)"
        rf"(?: from (?:{_MY} |the )?(?:idea bank|ideas|bank|list))?",
        rf"(?P<text>.+?){_WALA} idea(?: ko)? (?:hatao|hata do|delete karo|delete kar do|nikal do|nikalo|remove karo|"
        rf"remove kar do|mita do)",
    ):
        if m := re.fullmatch(pattern, c):
            return call(do="remove", text=own(m, "text"))
    for pattern in (  # made
        rf"(?:mark|tick|check)(?: off)?(?: the| my| {_MY})? (?P<text>.+?)(?: {_A_FILM})?(?: as| off as| off)? {_DONE_EN}",
        rf"(?:the |my |{_MY} )?(?P<text>.+?) {_A_FILM} is {_DONE_EN}",
        rf"i(?: have| ve)?(?: just)? (?:made|finished|uploaded|posted|completed) (?:the |my )?(?P<text>.+?) {_A_FILM}",
        rf"(?P<text>.+?){_WALA} {_A_FILM} {_DONE_HI}",
    ):
        if (m := re.fullmatch(pattern, c)) and known(own(m, "text")):
            return call(do="done", text=own(m, "text"))
    for pattern in (  # onto a day
        rf"(?:plan|schedule|put|slot|move|shift|reschedule)(?: the| my| a| an| {_MY})?(?: new)?(?: (?P<kw1>{_A_FILM}))?"
        rf"(?: (?:on|about|of|called))? (?P<text>.+?)(?: (?P<kw2>{_A_FILM}))?(?: (?:for|in) (?P<ch>{ch}))? (?:for|on|to) "
        rf"(?P<day>{day})",
        rf"(?P<day>{day})(?: ko| ke liye| par| pe)? (?P<text>.+?){_WALA}(?: (?P<kw1>{_A_FILM}))?(?: ko)? {_SET_HI}",
        rf"(?P<text>.+?){_WALA}(?: (?P<kw1>{_A_FILM}))?(?: ko)? (?P<day>{day})(?: ko| ke liye| par| pe)? {_SET_HI}",
        rf"(?P<day>(?!aaj\b|today\b){day})(?: ko)? (?P<text>.+?)(?: wala| wali| ka| ki| par| pe)? (?P<kw1>video|reel|short) "
        rf"(?:banana|banani|banayenge|banaunga|banaungi|upload karna|upload karni|post karna|post karni|dalna|daalna) hai",
    ):
        if not (m := re.fullmatch(pattern, c)):
            continue
        text, groups = own(m, "text"), m.groupdict()
        if _NOT_A_VIDEO.match(m["text"]) or len(text.split()) > 20:
            return None
        if groups.get("kw1") or groups.get("kw2") or known(text):
            return call(do="plan", text=text, day=m["day"], channel=own(m, "ch"))
    if (
        m := re.fullmatch(
            rf"(?:plan|schedule)(?: the| my| {_MY})? (?P<text>.+?) {_A_FILM}", c
        )
    ) and known(own(m, "text")):
        return call(do="plan", text=own(m, "text"))  # she asks for the day
    return None


def handle(
    said: str,
    hi: bool,
    tool: Callable[[str, dict[str, Any]], str],
    desktop: bool = True,
) -> str | None:
    """What to say when this was one of them (and it is done), else None."""
    if not said.strip() or len(said.split()) > 40:
        return None
    s = _Said(said)
    if not s.core:
        return None
    if (out := _ideas(s, tool, desktop)) is not None:
        return out
    if (out := _memory(s, hi, tool)) is not None:
        return out
    if (out := _talk(s, hi)) is not None:
        return out
    if (out := _creator(s, tool)) is not None:
        return out
    if desktop and (out := _claude(s, tool)) is not None:
        return out
    if (out := _research(s, tool)) is not None:
        return out
    if desktop:
        if (out := _whatsapp(s, tool)) is not None:
            return out
        return _windows(s, hi, tool)
    return None
