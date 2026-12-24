"""Do plain commands exactly as said, step by step, without asking the AI.

"Open WhatsApp and search brother", "फिर एंटर दबाओ": opening, searching, clicking, typing,
pressing a key and closing a pop-up need no thinking, and the AI added seconds and its own
ideas. A sentence is taken only when every part of it is one of these; anything else goes
to the AI whole.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote_plus

from trinity import dictation, hindi

logger = logging.getLogger(__name__)

NAMES: set[str] = set()  # not a tool for the AI; the brain hands answers back here

# Hindi words of commands, on top of the ones hindi.latin knows.
_MORE = {
    "सर्च": "search", "सर्चिंग": "search", "ढूंढो": "search karo", "ढूँढो": "search karo",
    "ढूंढ": "search", "ढूँढ": "search", "खोजो": "search karo", "क्लिक": "click", "सेलेक्ट": "select",
    "सिलेक्ट": "select", "एंटर": "enter", "इंटर": "enter", "एस्केप": "escape", "टैब": "tab",
    "दबाओ": "dabao", "दबा": "daba", "दबाना": "dabao", "मारो": "dabao", "प्रेस": "press",
    "कैंसिल": "cancel", "कैंसल": "cancel", "क्लोज": "close", "क्लोज़": "close", "हटाओ": "hatao",
    "हटा": "hata", "पॉपअप": "popup", "पॉप": "pop", "अप": "up", "बटन": "button", "पहले": "pehle",
    "तो": "toh", "फिर": "phir", "बाद": "baad", "उसके": "uske", "इसके": "iske", "अब": "ab",
    "अरे": "arey", "चलो": "chalo", "अच्छा": "achha", "सुनो": "suno", "जल्दी": "jaldi", "जाओ": "jao",
    "जा": "ja", "जाकर": "jakar", "जाके": "jakar", "आ": "aa", "रहा": "raha", "जो": "jo", "ये": "ye",
    "यह": "ye", "इसको": "isko", "इसे": "isko", "उसको": "usko", "खोलकर": "kholkar", "खोलके": "kholkar",
    "खोलना": "kholo", "करना": "karo", "करके": "karke", "भाई": "bhai", "यार": "yaar", "तू": "tu",
    "तुम": "tum", "आप": "aap", "वहाँ": "wahan", "वहां": "wahan", "यहाँ": "yahan", "यहां": "yahan",
    "इस": "is", "उस": "us", "वाला": "wala", "वाले": "wale", "ओके": "ok", "ऐप": "app", "एप": "app",
    "नहीं": "nahi", "नही": "nahi", "रुको": "ruko", "छोड़ो": "chhodo", "छोड़": "chhodo",
    "से": "se", "उसमें": "usmein", "इसमें": "usmein", "में": "mein", "पर": "par", "पे": "pe", "को": "ko",
    "फ्लिपकार्ट": "flipkart", "अमेज़न": "amazon", "अमेजन": "amazon", "विकिपीडिया": "wikipedia", "गिटहब": "github", "मैप्स": "maps",
    "कितनी": "kitni", "मैंने": "maine", "डालीं": "daale", "डाली": "daale", "डाले": "daale", "डाला": "daale", "कीं": "ki", "सुनाओ": "sunao", "सुना": "suna", "रोज़": "roz", "रोज": "roz", "सुबह": "subah", "शाम": "shaam", "संडे": "sunday", "चालू": "chalu", "शुरू": "shuru", "वीकली": "weekly", "डेली": "daily", "मॉर्निंग": "morning", "आइडिया": "idea", "आईडिया": "idea", "आइडियाज": "ideas", "सेव": "save", "कल": "kal", "परसों": "parso", "सोमवार": "somvar", "मंगलवार": "mangalvar", "बुधवार": "budhvar", "गुरुवार": "guruvar", "बृहस्पतिवार": "brihaspativar", "शुक्रवार": "shukravar", "शनिवार": "shanivar", "रविवार": "ravivar", "इतवार": "itvar", "बनाना": "banana", "बनानी": "banani", "अगले": "agle", "कैलेंडर": "calendar", "शेड्यूल": "schedule", "नोट": "note", "बैंक": "bank", "बाकी": "baaki", "पूरा": "pura", "बनाऊं": "banau", "गयी": "gayi", "गई": "gayi", "बन": "ban", "डाल": "daal", "ब्रीफ": "brief", "ब्रीफ़": "brief", "ब्रीफिंग": "briefing", "ब्रीफ़िंग": "briefing", "माइलस्टोन": "milestone", "अलर्ट": "alert", "अलर्ट्स": "alerts", "फॉलोअर्स": "followers", "फॉलोवर्स": "followers", "फ़ॉलोअर्स": "followers", "फॉलोअर": "followers", "फॉलोवर": "followers", "रील्स": "reels", "पोस्ट": "post", "पोस्ट्स": "posts", "इंस्टा": "insta", "स्टैट्स": "stats", "स्टेट्स": "stats", "स्टैटिस्टिक्स": "statistics", "एनालिटिक्स": "analytics", "चेक": "check", "अपलोड": "upload", "अपलोडेड": "uploaded", "सब्सक्राइबर": "subscribers", "सब्सक्राइबर्स": "subscribers", "गोल": "goal", "रिपोर्ट": "report", "प्लान": "plan", "हफ्ते": "hafte", "हफ़्ते": "hafte", "वीक": "week", "मेरा": "mera", "मेरी": "meri", "जोड़ो": "jodo", "ऐड": "add", "एड": "add", "स्किल": "skill", "बनाओ": "banao", "बना": "bana", "जेनरेट": "generate", "क्रिएट": "create", "क्लॉड": "claude", "एनिमेशन": "animation", "शॉर्ट": "short", "रील": "reel", "किए": "kiye", "किये": "kiye", "कितना": "kitna", "दूर": "door", "यूज़": "use", "यूज": "use", "मेक": "make", "ट्रैक": "track", "चैनल्स": "channels", "कर": "kar", "चल": "chal",
    "ओपन": "open", "एंड": "and", "फॉर": "for", "ऑन": "on", "प्ले": "play", "पॉज़": "pause", "पॉज": "pause",
    "वीडियो": "video", "वीडियोज़": "videos", "वीडियोज": "videos", "वीडियोस": "videos", "चैनल": "channel", "टॉप": "top",
    "ट्रेंडिंग": "trending", "मोस्ट": "most", "व्यूड": "viewed", "पॉपुलर": "popular", "लेटेस्ट": "latest", "वायरल": "viral",
    "लिस्ट": "list", "स्क्रिप्ट": "script", "टॉपिक": "topic", "टॉपिक्स": "topics", "फाइव": "5", "टेन": "10", "पाँच": "5",
    "पांच": "5", "दस": "10", "तीन": "3", "बीस": "20", "मैसेज": "message", "मेसेज": "message", "मिनिमाइज़": "minimize",
    "मिनिमाइज": "minimize", "मैक्सिमाइज़": "maximize", "मैक्सिमाइज": "maximize", "विंडो": "window", "स्विच": "switch",
    "पीसी": "pc", "कंप्यूटर": "computer", "काम": "kaam", "नाम": "naam", "ऊपर": "upar", "के": "ke", "की": "ki", "का": "ka",
    "बारे": "baare", "लिखो": "likho", "भेजो": "bhejo", "निकालो": "nikalo", "निकाल": "nikal", "बताओ": "batao",
    "दिखाओ": "dikhao", "बड़ा": "bada", "छोटा": "chhota", "सब": "sab", "डेस्कटॉप": "desktop", "रिलेटेड": "related",
    "सुन": "sun", "रही": "rahi", "रहे": "rahe", "सकती": "sakti", "सकते": "sakte", "सकता": "sakta", "हो": "ho", "कैसे": "kaise",
    "कैसी": "kaisi", "हाल": "haal", "चाल": "chaal", "चीजें": "cheezein", "चीज़ें": "cheezein", "करने": "karne",
    "कैपेबल": "capable", "बंद": "band", "नया": "naya", "नयी": "nayi", "नई": "nayi", "क्या": "kya", "है": "hai", "मुझे": "mujhe",
    "समय": "samay", "टाइम": "time", "बजे": "baje", "कितने": "kitne", "आज": "aaj", "तुम्हें": "tumhe", "तुम्हे": "tumhe",
    "वेबसाइट": "website", "मेरे": "mere", "लिए": "liye", "और": "aur", "एक": "ek", "ज़रा": "zara",
}  # fmt: skip

_OPENS = {  # sites opened by name, on top of hindi._SITES
    "amazon": "amazon.in",
    "flipkart": "flipkart.com",
    "wikipedia": "wikipedia.org",
    "github": "github.com",
    "google maps": "https://www.google.com/maps",
    "maps": "https://www.google.com/maps",
}
_SITES = {  # a site's own search page: nothing to look for or click
    "youtube": "https://www.youtube.com/results?search_query={}",
    "google": "https://www.google.com/search?q={}",
    "amazon": "https://www.amazon.in/s?k={}",
    "flipkart": "https://www.flipkart.com/search?q={}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={}",
    "github": "https://github.com/search?q={}",
    "facebook": "https://www.facebook.com/search/top?q={}",
    "google maps": "https://www.google.com/maps/search/{}",
    "maps": "https://www.google.com/maps/search/{}",
}
_BROWSER = {
    "chrome",
    "google chrome",
    "browser",
    "edge",
    "microsoft edge",
    "firefox",
    "brave",
}

_BEFORE = (
    r"(?:no no|no|nahi|ye nahi|ruko|stop|wait|hold on|leave it|leave that|chhodo|isko chhodo|instead|ok|okay|hey|arey|are|achha|acha|suno|sun|chalo|ab|abhi|pehle|phir|fir|toh|jaldi(?: se)?|zara|"
    r"please|now|first|then|just|also|bhai|yaar|trinity|tum|tu|aap|go and|go ahead and|can you|could you|"
    r"will you|i want you to|you|yahan(?: par| pe)?|idhar|here|wahan(?: par)?|wahan jakar|jakar|usmein|usme|mere liye|ek kaam karo)"
)
_AFTER = (
    r"(?:please|now|first|pehle toh|pehle|toh|na|yaar|bhai|abhi|jaldi(?: se)?|for me|mere liye|sir|trinity|"
    r"ok|okay|there|wahan|wahan par|yahan|mere pc par|mere pc pe|mere computer par|pc par|on my pc|on my computer|on this pc)"
)
_TRIM = re.compile(rf"^(?:{_BEFORE}\s+)+|(?:\s+{_AFTER})+$")
_LEAD_IN = re.compile(rf"{_BEFORE}(?:\s+{_BEFORE})*")
_TAIL = re.compile(rf"{_AFTER}(?:\s+{_AFTER})*")
_DO = r"(?: karo| kar do| kar dena| kar| karke| kare| karein| karna hai| do)?"
_KEYS = {
    "enter": "enter", "return": "enter", "escape": "esc", "esc": "esc", "tab": "tab",
    "space": "space", "space bar": "space", "backspace": "backspace", "up arrow": "up",
    "down arrow": "down", "left arrow": "left", "right arrow": "right", "page down": "pagedown",
    "page up": "pageup", "home": "home", "end": "end",
}  # fmt: skip
_KEY = "|".join(sorted(_KEYS, key=len, reverse=True))
_VAGUE = re.compile(  # "search on this": nothing to search for yet
    r"(?:on |for |about )?(?:this|that|it|these|here|something|isko|usko|ye|yeh|is par|us par|is pe|kuch)?"
)
_JOIN = re.compile(
    r"(\s*(?:[,;।.]+\s*)?\b(?:and then|after that|and|then|aur phir|aur|phir|uske baad|iske baad)\b\s*|\s*[,;।.]+\s*)"
)

_OPEN = re.compile(
    r"(?:open|launch|start|go to|switch to)(?: up)? (?:the |my )?(?P<a>.+?)(?: app| website| site)?"
    r"|(?P<b>.+?)(?: app| website| site)?(?: ko)? (?:kholo|khol do|khol dena|khol|kholkar|open"
    + _DO
    + r"|chalu"
    + _DO
    + r")"
    r"|(?P<c>.+?)(?: par| pe| mein) (?:jao|ja|jakar|chalo)"
)
_SEARCH = [
    re.compile(p)
    for p in (
        r"(?:search|look up|google)(?: on| in| at) (?P<s>[a-z ]+?) for (?P<q>.+)",
        r"(?:search|look up|google)(?: for| about)? (?!par |pe |mein )(?P<q>.+?)(?: on| in| at)(?: the)? (?P<s>[a-z]+(?: maps)?)",
        r"(?:search|look up|google)(?: for| about)? (?!par |pe |mein )(?P<q>.+)",
        r"(?P<s>[a-z]+(?: maps)?)(?: par| pe| mein)(?: jakar)? (?P<q>.+?)(?: ko)? search"
        + _DO,
        r"(?P<q>.+?)(?: ko)? search" + _DO + r" (?P<s>[a-z]+) (?:par|pe|mein)",
        r"(?P<q>.+?)(?: ko| ke liye)? search" + _DO,
        r"search" + _DO + r" (?P<q>.+)",
        r"(?P<q>)search" + _DO,
    )
]
_CHANNEL = [  # the first three look a channel up, the last two open it
    re.compile(p)
    for p in (
        r"(?:search|find|look up)(?: for)?(?: the| a)? channel (?P<q>.+?)(?: on youtube)?",
        r"(?:youtube (?:par|pe|mein) )?(?:ek )?channel search" + _DO + r" (?P<q>.+)",
        r"(?:youtube (?:par|pe|mein) )?(?P<q>.+?)(?: naam ka| ka| ke naam ka)? channel search"
        + _DO,
        r"open (?P<q>.+?)(?:'s)? channel(?: on youtube)?",
        r"(?P<q>.+?)(?: ka| ke naam ka)? channel (?:kholo|khol do|open karo)",
    )
]
_CLICK = re.compile(
    r"(?:click|tap|press)(?: on)?(?: the)? (?P<a>.+?)(?: button| link| option)?"
    r"|(?P<b>.+?)(?: button| wale button)?(?: par| pe| ko) (?:click|select|press|daba|dabao)"
    + _DO
)
_PRESS = re.compile(
    rf"(?:press|hit)(?: the)? (?P<a>{_KEY})(?: key| button)?|(?P<b>{_KEY})(?: ka)?(?: button| key)? (?:dabao|daba|press)"
    + _DO
)
_POPUP = re.compile(
    r"(?:cancel|close|dismiss|remove|get rid of)(?: this| that| the)? (?:pop ?up|dialog|dialogue|message box|notification)"
    r"(?: box| window)?"
    r"|(?:ye |is |jo |us )*(?:pop ?up)(?: (?:jo|aa|raha|hai|isko|usko|ko|wala|ye))* (?:cancel|close|band|hatao|hata)"
    + _DO
)
_CLOSERS = (
    "Cancel",
    "Close",
    "Not now",
    "No thanks",
    "Dismiss",
    "Maybe later",
    "Skip",
    "Got it",
)
_BROWSER_WINDOWS = {"Chrome_WidgetWin_1", "MozillaWindowClass"}

# The app the last command opened: "search brother" a moment later means in there.
_HERE: dict[str, Any] = {"app": "", "at": 0.0}


class Step:
    def __init__(
        self, kind: str, what: str = "", where: str = "", said: str = ""
    ) -> None:
        self.kind, self.what, self.where, self.said = kind, what, where, said

    def __repr__(self) -> str:
        return f"{self.kind}({self.what!r}{f' in {self.where}' if self.where else ''})"


class _Text:
    """A sentence in simple Latin spelling that remembers the words it was made from, so
    what is searched or typed is what was said."""

    def __init__(self, said: str) -> None:
        self.latin, self.words = "", []
        for word in re.findall(
            r"[,;।.](?=\s|$)|[^\s]+?(?=[,;।.!?]+(?:\s|$)|\s|$)", said
        ):
            if re.fullmatch(r"[,;।.!?]+", word):
                if self.latin and word[0] in ",;।.":
                    self.latin += ","
                    a, b, was = self.words[-1]
                    self.words[-1] = (a, b, was + word)
                continue
            bare = word.strip("\"'“”‘’!?")
            plain = _MORE.get(bare) or hindi.latin(bare, guess=False) or bare.lower()
            at = len(self.latin) + (1 if self.latin else 0)
            self.latin += (" " if self.latin else "") + plain
            self.words.append((at, at + len(plain), word.strip('"“”!?')))

    def said(self, start: int, end: int) -> str:
        words = " ".join(w for a, b, w in self.words if a < end and b > start)
        return words.rstrip(",;।. ")


def _known(name: str) -> bool:
    from trinity.server import pc_control

    return bool(
        name in _SITES
        or name in _BROWSER
        or name in hindi._SITES
        or name in pc_control._ALIASES
        or name in pc_control._start_menu_shortcuts()
    )


def _one(t: _Text, start: int, end: int) -> Step | None:
    """The step that t[start:end] is, if it is one."""
    # drop the politeness at both ends, keeping the places of the words
    while m := _TRIM.search(t.latin[start:end].rstrip(" ,")):
        if m.start() == 0 and m.end():
            start += m.end()
        else:
            end = start + m.start()
    text = t.latin[start:end]
    said = t.said(start, end)
    if not text or len(text) > 200:
        return None
    if m := _POPUP.fullmatch(text):
        return Step("popup", said=said)
    if m := _PRESS.fullmatch(text):
        return Step("press", _KEYS[m["a"] or m["b"]], said=said)
    if m := _OPEN.fullmatch(text):
        name = next(x for x in (m["a"], m["b"], m["c"]) if x).strip()
        if _known(name):
            return Step("open", name, said=said)
    if (typed := dictation.once(said)) is not None:
        return Step("type", typed, said=said)
    if "channel" in text:
        for i, pat in enumerate(_CHANNEL):
            if m := pat.fullmatch(text):
                what = t.said(start + m.start("q"), start + m.end("q"))
                if what:
                    return Step(
                        "channel", what, "youtube" if i < 3 else "youtube open", said
                    )
    if "search" in text or text.startswith(("look up", "google ")):
        for pat in _SEARCH:
            if not (m := pat.fullmatch(text)):
                continue
            where = (m.groupdict().get("s") or "").strip()
            if where and not _known(where):
                continue
            what = (
                ""
                if _VAGUE.fullmatch(m["q"])
                else t.said(start + m.start("q"), start + m.end("q"))
            )
            return Step("search", what, where, said)
    if (m := _CLICK.fullmatch(text)) and "search" not in text:
        g = "a" if m["a"] else "b"
        what = t.said(start + m.start(g), start + m.end(g))
        if _JOIN.search(t.latin[start:end]):
            return None
        # "click the first video", "click on it": which one that is takes looking
        if len(what.split()) <= 4 and not re.search(
            r"\b(first|second|third|last|it|this|that|one|video|result|pehl\w+|dusr\w+|wala|wale|is|us|isko|usko)\b|पहल|दूसर|इस|उस|वाल",
            f"{what} {m[g]}",
            re.I,
        ):
            return Step("click", what, said=said)
    return None


_RESEARCH = re.compile(  # wants an answer brought back, not a page opened
    r"\b(top|best|trending|popular|most (viewed|popular|watched)|viral)\b.*\b(videos?|topics?|channels?)\b"
    r"|\b\d+ (videos?|topics?|ideas)\b|\b(script|report|research|dashboard|list)\b"
    r"|स्क्रिप्ट|रिपोर्ट|रिसर्च|ट्रेंडिंग|ट्रेंड|पॉपुलर|वायरल|टॉप|डैशबोर्ड|लिस्ट",
    re.I,
)


def plan(said: str) -> list[Step] | None:
    """The steps of a sentence, when it is nothing but steps."""
    if _RESEARCH.search(said):
        return None
    t = _Text(said)
    if not t.latin.strip(" ,") or len(t.words) > 40:
        return None
    cuts = (
        [(0, 0)] + [m.span() for m in _JOIN.finditer(t.latin)] + [(len(t.latin),) * 2]
    )
    memo: dict[int, list[Step] | None] = {}

    def rest(i: int) -> list[Step] | None:
        if i == len(cuts) - 1:
            return []
        if i not in memo:
            memo[i] = None
            for j in range(
                i + 1, len(cuts)
            ):  # shortest first: "salt and pepper" joins again
                part = t.latin[cuts[i][1] : cuts[j][0]].strip(" ,")
                # nothing between two joins, or only "no, wait," before the command
                if not part or (_LEAD_IN if i == 0 else _TAIL).fullmatch(part):
                    follow = rest(j)
                    if follow is not None:
                        memo[i] = follow
                        break
                    continue
                step = _one(t, cuts[i][1], cuts[j][0])
                if step is not None and (follow := rest(j)) is not None:
                    memo[i] = [step, *follow]
                    break
        return memo[i]

    steps = rest(0)
    if not steps or (len(steps) == 1 and not _alone(steps[0])):
        return None
    out: list[Step] = []
    for (
        s
    ) in steps:  # "open YouTube and search X": its results, not its front page first
        if (
            s.kind == "channel"
            and out
            and out[-1].kind == "open"
            and out[-1].what == "youtube"
        ):
            out.pop()  # "open YouTube and search the channel X": straight to the result
        if s.kind == "search" and not s.where and out and out[-1].kind == "open":
            s.where = out[-1].what
            if s.what and (s.where in _SITES or s.where in _BROWSER):
                out.pop()
        out.append(s)
    return out


def _alone(s: Step) -> bool:
    """One step by itself: is it surely meant for the screen? "Search the weather in
    Delhi" may as well be a question."""
    if s.kind != "search" or s.where:
        return True
    if _HERE["app"] and time.time() - _HERE["at"] < 180 and _in_front(_HERE["app"]):
        s.where = _HERE["app"]
        return True
    for app in ("whatsapp", *_SITES):  # or the page the user has open themself
        if app not in ("google", "maps") and _in_front(app):
            s.where = app
            return True
    return False


def _in_front(app: str) -> bool:
    try:
        import ctypes

        from trinity.server import desktop_control as d

        title = ctypes.create_unicode_buffer(300)
        ctypes.windll.user32.GetWindowTextW(d._front(), title, 300)
        return app in title.value.lower()
    except (ImportError, AttributeError, OSError):  # not on Windows
        return False


def _failed(result: str) -> bool:
    return bool(
        re.match(
            r"I couldn't|I can't|That isn't|That's a|Nothing to|Windows wouldn't|Tool failed|Unknown|Not done|A password",
            result,
        )
    )


def _search_whatsapp(what: str) -> str:
    import uiautomation as auto

    from trinity.server import whatsapp as w

    loan = {
        "ब्रदर": "Brother",
        "सिस्टर": "Sister",
        "मॉम": "Mom",
        "डैड": "Dad",
        "फ्रेंड": "Friend",
    }
    tries = list(dict.fromkeys([loan.get(what, what), what, *w.spellings(what)]))
    with auto.UIAutomationInitializerInThread():
        try:
            win = w._open()
            box = w._edit(w._part(win, "side"))
            if box is None:
                return "I couldn't find WhatsApp's search box."
            for name in tries:
                w._fill(win, box, name)
                for _ in range(4):
                    if w._results(win):
                        return "Searched."
                    time.sleep(0.3)
            if len(tries) > 1:
                w._fill(win, box, tries[0])
            return "Searched."
        except w._Stuck as why:
            return f"I couldn't: {why}"


def _search(s: Step, tool: Callable[[str, dict[str, Any]], str]) -> str:
    where = s.where
    if where.startswith("whatsapp"):
        return _search_whatsapp(s.what)
    if where in _BROWSER or where == "google":
        return tool(
            "open_website", {"url_or_search": f"{s.what} " if "." in s.what else s.what}
        )
    if where in _SITES:
        return tool(
            "open_website", {"url_or_search": _SITES[where].format(quote_plus(s.what))}
        )
    end = time.monotonic() + 8  # an app that has just been opened takes a moment
    while True:
        out = tool("desktop_type", {"app": where, "field": "Search", "text": s.what})
        if (
            not re.match(r"I can't see a window|I couldn't find a field", out)
            or time.monotonic() > end
        ):
            break
        time.sleep(0.5)
    return (
        out if _failed(out) else tool("desktop_keys", {"app": where, "keys": "enter"})
    )


def _close_popup() -> str:
    """Press the pop-up's own Cancel or Close. Never the window's or a tab's: those
    share the name "Close" and sit at the very top."""
    import uiautomation as auto

    from trinity.server import desktop_control as d

    with auto.UIAutomationInitializerInThread():
        win = d._window("")
        if win is None:
            return "I couldn't find a window."
        top = win.BoundingRectangle.top + (
            95 if win.ClassName in _BROWSER_WINDOWS else 45
        )
        names = [n.lower() for n in _CLOSERS]
        found = [
            e
            for e in d._snapshot(win, fresh=True)
            if e.y > top
            and (e.name or "").strip().lower() in names
            and "Button" in e.type
        ]
        if not found:
            return "I couldn't find a pop-up."
        best = min(found, key=lambda e: names.index(e.name.strip().lower()))
        d.focus(win.NativeWindowHandle)
        d.click_at(best.x, best.y)
        return f"Clicked {best.name}."


def do(s: Step, tool: Callable[[str, dict[str, Any]], str]) -> str:
    """Do one step; what came of it, in the tools' own words."""
    if s.kind == "open":
        site = {**_OPENS, **hindi._SITES}.get(s.what) if s.what != "whatsapp" else None
        out = (
            tool("open_website", {"url_or_search": site})
            if site
            else tool("open_app", {"name": s.what})
        )
        if not _failed(out):
            _HERE.update(app=s.what, at=time.time())
        return out
    if s.kind == "search":
        out = _search(s, tool)
        if not _failed(out):
            _HERE.update(app=s.where, at=time.time())
        return out
    if s.kind == "channel":
        url = f"https://www.youtube.com/results?search_query={quote_plus(s.what)}&sp=EgIQAg%253D%253D"
        if s.where.endswith("open"):  # straight to the channel, if YouTube knows it
            try:
                from trinity.server import youtube

                url = "https://www.youtube.com" + youtube.find_channel(s.what)["path"]
            except Exception:  # noqa: BLE001 - the list of channels is as good
                logger.info("Channel %s not found directly", s.what)
        return tool("open_website", {"url_or_search": url})
    if s.kind == "type":
        return tool("desktop_type", {"text": s.what})
    if s.kind == "press":
        return tool("desktop_keys", {"keys": s.what})
    if s.kind == "popup":
        return _close_popup()
    return tool("desktop_click", {"name": s.what})


def told(done: list[Step], hi: bool) -> str:
    """One short sentence for what was done."""
    if len(done) > 1:
        last = done[-1]
        if last.kind == "search":
            return f"“{last.what}” सर्च कर दिया।" if hi else f"Searched for {last.what}."
        return "हो गया।" if hi else "Done."
    s = done[0]
    name = {"whatsapp": "WhatsApp", "youtube": "YouTube"}.get(s.what, s.what.title())
    if s.kind == "open":
        return f"{name} खोल दिया।" if hi else f"Opened {name}."
    if s.kind == "channel":
        if s.where.endswith("open"):
            return f"{s.what} चैनल खोल दिया।" if hi else f"Opened the channel {s.what}."
        return (
            f"“{s.what}” चैनल सर्च कर दिया।"
            if hi
            else f"Searched for the channel {s.what}."
        )
    if s.kind == "search":
        return f"“{s.what}” सर्च कर दिया।" if hi else f"Searched for {s.what}."
    if s.kind == "popup":
        return "बंद कर दिया।" if hi else "Closed it."
    if s.kind == "type":
        return "लिख दिया।" if hi else "Typed it."
    return "हो गया।" if hi else "Done."


def what_to_search(s: Step, hi: bool) -> dict[str, Any]:
    return {
        "ask": "क्या सर्च करूँ?" if hi else "What should I search for?",
        "state": {"where": s.where, "hi": hi},
    }


def answer(state: dict[str, Any], said: str) -> dict[str, Any] | None:
    """What to search for, after "search on this"."""
    from trinity.server import trinity_brain

    text = said.strip(" .।!?")
    if not text or len(text.split()) > 12:
        return None
    if (
        trinity_brain._NO.match(hindi.latin(text, guess=False))
        and len(text.split()) <= 3
    ):
        return {"final": "ठीक है।" if state["hi"] else "Okay."}
    again = plan(text)
    if again and len(again) == 1 and again[0].kind == "search" and again[0].what:
        text = again[0].what
    elif again:
        return None  # another command
    s = Step("search", text, state["where"] or "google")
    out = do(
        s,
        lambda name, args: trinity_brain._run_tool(
            "steps", name, args, f"{said} {s.where}"
        ),
    )
    if _failed(out):
        return {"final": "वहाँ सर्च नहीं हो पाया।" if state["hi"] else out}
    return {"final": told([s], state["hi"])}
