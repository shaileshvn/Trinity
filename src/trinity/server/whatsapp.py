"""Write a WhatsApp message for the user, and send it only after their yes.

Same interface as the other tool modules (TOOLS, NAMES, run, execute, plus cancel). It
uses WhatsApp Web in the user's own Chrome, where they are signed in, step by step and
without the AI: the AI only says who and what.

What it is careful about, because a message can't be unsaid:
- The person is matched on the chat's own title. Two that fit, or none: it asks, and
  takes the answer itself ("the second one", "this one"), so the question isn't lost.
- No message said: it asks for the words, and never makes them up.
- A chat with something already typed in it is left alone.
- Before the yes it checks the open chat's title and the text in the box, and after the
  yes it checks both again. Anything different: nothing is sent.
- "No" empties the box again.
- When several names fit, that list is said to the user, not handed to the AI.
- Every way it can stop has a sentence that says so, in the language it was asked in.
"""

from __future__ import annotations

import functools
import logging
import re
import threading
import time
import unicodedata
import webbrowser
from collections.abc import Sequence
from typing import Any, NamedTuple

logger = logging.getLogger(__name__)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "whatsapp_message",
            "description": (
                "Write a WhatsApp message to one of the user's contacts or groups. It finds the chat, types "
                "the message and asks the user before sending. Use it for every WhatsApp message, once, and "
                "never click or type in WhatsApp yourself. It asks the user itself for whatever is missing."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "contact": {
                        "type": "string",
                        "description": "The name as saved in their phone, in English letters, e.g. 'Rahul'. "
                        "Every word of the name they said: never shorten or guess. "
                        "'me' for the user's own chat.",
                    },
                    "contact_hindi": {
                        "type": "string",
                        "description": "The same name in Devanagari, if they spoke Hindi",
                    },
                    "here": {
                        "type": "boolean",
                        "description": "True for the chat that is open or just searched in WhatsApp: "
                        "'message him', 'write to this one'. Then no contact is needed.",
                    },
                    "message": {
                        "type": "string",
                        "description": "The message word for word as the user said it, in their language. "
                        "Leave it empty if they didn't say what to write: never make one up.",
                    },
                },
                "required": [],
            },
        },
    }
]
NAMES = {t["function"]["name"] for t in TOOLS}

try:
    from _ctypes import COMError as _COM_ERROR
except ImportError:  # not Windows: nothing here runs, but the module can be read
    _COM_ERROR = OSError

_SITE = "https://web.whatsapp.com/"
_PEOPLE = {"chats", "contacts", "groups", "groups in common"}
_CHANGED = "WhatsApp changed since I asked, so I sent nothing. Ask me again."
_CHANGED_HI = "मेरे पूछने के बाद WhatsApp में कुछ बदल गया, इसलिए मैंने कुछ नहीं भेजा। मुझे फिर से बोलिए।"


# "Message yourself": WhatsApp marks that one chat "(You)" in the list and at its top.
_ME = {
    "me",
    "myself",
    "self",
    "my own chat",
    "my own number",
    "khud",
    "mujhe",
    "मुझे",
    "खुद",
    "ख़ुद",
    "मैं",
}
_YOU = "(You)"


class _Stuck(Exception):
    """Why it can't go on, worded for the user in both languages."""

    def __init__(self, english: str, hindi: str) -> None:
        super().__init__(english)
        self.hindi = hindi

    def said(self, hi: bool) -> str:
        return self.hindi if hi else str(self)


class Chat(NamedTuple):
    """One line of the search results."""

    title: str
    row: Any
    when: str = ""  # its last message: "Yesterday", "12/11/2026"
    section: str = ""


class _Which(Exception):
    """Several chats fit: the user picks one."""

    def __init__(self, name: str, keys: list[tuple[str, str, int]]) -> None:
        super().__init__(name)
        self.name, self.keys = name, keys


class _Nobody(Exception):
    """No chat fits the name."""


# -- text ----------------------------------------------------------------------------


def _plain(name: str) -> str:
    """A name as compared: no emoji, marks or invisible letters, any case."""
    name = unicodedata.normalize("NFKC", name or "")
    kept = "".join(
        c
        for c in name
        if c.isalnum()
        or c.isspace()
        or c in "()&+-'.\u094d"
        or "\u0900" <= c <= "\u097f"
    )
    return " ".join(kept.split()).casefold()


def _same_text(a: str, b: str) -> bool:
    def flat(s: str) -> str:
        s = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", s or "")
        return re.sub(r"\s+", " ", s).strip()

    return flat(a) == flat(b)


_LETTERS = dict(
    zip(
        "क ख ग घ ङ च छ ज झ ञ ट ठ ड ढ ण त थ द ध न प फ ब भ म य र ल व श ष स ह".split(),
        "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h".split(),
        strict=True,
    )
)
_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ए": "e",
    "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ा": "a", "ि": "i", "ी": "i", "ु": "u",
    "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
}  # fmt: skip


def spellings(name: str) -> list[str]:
    """How a name said in Hindi may be saved: "पूजा" -> puja, pooja. [] for other names."""
    if not re.search(r"[\u0900-\u097f]", name):
        return []
    said = name.strip()
    # ज़ -> ज, फ़ -> फ: names are rarely saved with the difference
    name = unicodedata.normalize("NFD", name).replace("\u093c", "")

    def write(long_i: str, long_u: str) -> str:
        words = []
        for word in name.split():
            out = ""
            for i, c in enumerate(word):
                after = word[i + 1] if i + 1 < len(word) else ""
                if c in _LETTERS:
                    out += _LETTERS[c]
                    # the "a" inside a consonant: not at the end, nor before a vowel sign
                    if after and after not in _VOWELS and after != "\u094d":
                        out += "a"
                elif c in "ईी":
                    out += long_i
                elif c in "ऊू":
                    out += long_u
                elif c in "ंँ":
                    out += "n" if after else ""
                else:
                    out += _VOWELS.get(c, "")
            words.append(out)
        return " ".join(words)

    usual = {"मम्मी": ["mummy", "mom"], "माँ": ["maa"], "मां": ["maa"]}.get(said, [])
    found = [*usual, write("i", "u"), write("ee", "oo")]
    return list(dict.fromkeys(f for f in found if f.strip()))


def _sound(word: str) -> str:
    """A word by its consonants, so Pooja and Puja, Vikas and Wikaas are the same."""
    word = re.sub(r"[^a-z]", "", _plain(word))
    for a, b in (
        ("ph", "f"),
        ("w", "v"),
        ("sh", "s"),
        ("z", "j"),
        ("ck", "k"),
        ("q", "k"),
    ):
        word = word.replace(a, b)
    head, rest = word[:1], re.sub(r"[aeiouy]", "", word[1:])
    return re.sub(r"(.)\1+", r"\1", re.sub(r"^[aeiou]", "a", head) + rest)


def choose(wanted: str, titles: list[str]) -> list[str]:
    """The chats that fit a name: the exact one alone if there is one, else every chat
    with those words in its title."""
    want = _plain(wanted)
    if not want:
        return []
    exact = [t for t in titles if _plain(t) == want]
    if exact:
        return exact
    words = want.split()
    fits = [t for t in titles if all(w in _plain(t).split() for w in words)]
    if fits or not want.isascii():
        return fits
    # Another spelling of the same sound. Read back to the user before anything is sent.
    sounds = [_sound(w) for w in words]
    if any(len(s) < 2 for s in sounds):
        return []
    return [
        t for t in titles if all(s in map(_sound, _plain(t).split()) for s in sounds)
    ]


# -- the page --------------------------------------------------------------------------


def _steady(nothing: Any):  # noqa: ANN202
    """While WhatsApp redraws, a piece of the page can vanish as it is being read, which
    Windows reports as an error. Look again; still broken after a while: nothing there."""

    def wrap(look):  # noqa: ANN001, ANN202
        @functools.wraps(look)
        def again(*args: Any) -> Any:
            for _ in range(6):
                try:
                    return look(*args)
                except (OSError, _COM_ERROR):
                    time.sleep(0.25)
            return nothing

        return again

    return wrap


def _walk(c: Any, depth: int = 45):  # noqa: ANN202
    import uiautomation as auto

    return (x for x, _ in auto.WalkControl(c, maxDepth=depth))


@_steady(None)
def _part(win: Any, ident: str) -> Any:
    return next((c for c in _walk(win) if c.AutomationId == ident), None)


def _edit(c: Any) -> Any:
    return next((x for x in _walk(c, 25) if x.ControlTypeName == "EditControl"), None)


def _open() -> Any:
    """The WhatsApp window with its chat list showing, opened if need be."""
    import uiautomation as auto

    from trinity.server import desktop_control as d
    from trinity.server.browser_control import default_browser

    browser = default_browser()
    alias = d._APPS.get(browser, browser)

    def look() -> Any:
        hwnd = d._find_hwnd("whatsapp", alias)
        win = auto.ControlFromHandle(hwnd) if hwnd else None
        if win is None or "whatsapp" not in (win.Name or "").lower():
            return None
        d.focus(hwnd)
        return win

    win = look()
    if win is None:
        webbrowser.open(_SITE)
    end = time.monotonic() + (3 if win else 25)
    while time.monotonic() < end:
        win = look()
        if win is not None and _part(win, "side") is not None:
            return win
        time.sleep(0.5)
    if win is None:
        raise _Stuck(
            "WhatsApp didn't open. Is the internet working?",
            "WhatsApp नहीं खुला। देखिए इंटरनेट चल रहा है या नहीं।",
        )
    raise _Stuck(
        "WhatsApp Web isn't ready. If it shows a code, sign in with your phone, then ask me again.",
        "WhatsApp Web अभी तैयार नहीं है। अगर कोड दिख रहा है तो फ़ोन से साइन इन कीजिए, फिर मुझे बोलिए।",
    )


_STOPS = [0]  # how often the user stopped her: a run begun before the last one ends
_MINE = threading.local()


def halt() -> None:
    _STOPS[0] += 1


def _go_ahead() -> None:
    if getattr(_MINE, "stops", _STOPS[0]) != _STOPS[0]:
        raise _Stuck("Okay, stopped. Nothing was sent.", "ठीक है, रोक दिया। कुछ नहीं भेजा।")


def _fill(win: Any, box: Any, text: str) -> None:
    """Replace what is in a box, once it is certain that box has the keyboard."""
    import uiautomation as auto

    from trinity.server import desktop_control as d

    if text:  # emptying a box is always allowed: that is how a stop tidies up
        _go_ahead()
    box.SetFocus()
    for _ in range(8):
        time.sleep(0.15)
        f = auto.GetFocusedControl()
        if (
            f is not None
            and f.ControlTypeName == "EditControl"
            and f.ProcessId == win.ProcessId
            and _place(f) == _place(box)
        ):
            break
    else:
        raise _Stuck(
            "I couldn't get into WhatsApp's text box, so I typed nothing.",
            "मैं WhatsApp के लिखने वाले बॉक्स में नहीं जा पाई, इसलिए कुछ नहीं लिखा।",
        )
    if d._front() != win.NativeWindowHandle:
        raise _Stuck(
            "Another window came in front, so I typed nothing.",
            "बीच में कोई दूसरी विंडो सामने आ गई, इसलिए मैंने कुछ नहीं लिखा। फिर से बोलिए।",
        )
    d.press("ctrl+a")
    d.press("backspace")
    if text:
        d.type_text(text, newline="shift+enter")
    time.sleep(0.3)


def _place(c: Any) -> tuple[int, int]:
    r = c.BoundingRectangle
    return (r.left, r.top)


def _written(box: Any) -> str:
    try:
        return box.GetTextPattern().DocumentRange.GetText(-1)
    except Exception:  # noqa: BLE001 - no text pattern: its value then
        try:
            return box.GetValuePattern().Value
        except Exception:  # noqa: BLE001
            return box.Name or ""


def _leaves(c: Any) -> str:
    """All the text inside a piece of the page, in order, emoji too."""
    return "".join(
        x.Name or ""
        for x in _walk(c, 8)
        if x.ControlTypeName in ("TextControl", "ImageControl")
        and not x.GetFirstChildControl()
    ).strip()


def _title_and_when(row: Any) -> tuple[str, str]:
    """A result's whole name and the date beside it. WhatsApp colours the searched word,
    which cuts "Brother's gang" into "Brother" and "'s gang": the first piece alone made
    every such chat look like the one asked for."""
    cells = [
        x
        for x in _walk(row, 12)
        if x.ControlTypeName == "DataItemControl" and (x.Name or "").strip()
    ]
    # the row itself, then the cell with the name and date, then a badge ("2 unread")
    cell = cells[1] if len(cells) > 1 else row
    parts = cell.GetChildren()
    title = _leaves(parts[0]) if parts else ""
    if (
        not title
    ):  # laid out some other way: never leave a chat out, it could be a namesake
        texts = (
            x.Name.strip() for x in _walk(row, 12) if x.ControlTypeName == "TextControl"
        )
        return next((t for t in texts if t), (row.Name or "").strip()), ""
    return title, _leaves(parts[-1]) if len(parts) > 1 else ""


@_steady(())
def _results(win: Any) -> Sequence[Chat]:
    """The people and groups found, not the messages that mention them."""
    side = _part(win, "pane-side")
    grid = side and next(
        (c for c in _walk(side, 12) if c.ControlTypeName == "DataGridControl"), None
    )
    if not grid or "search" not in (grid.Name or "").lower():
        return []
    out, section = [], ""
    for row in grid.GetChildren():
        name = (row.Name or "").strip()
        if not any(c.ControlTypeName == "DataItemControl" for c in row.GetChildren()):
            section = name.lower()  # a heading: "Chats", "Contacts", "Messages"
            continue
        if section not in _PEOPLE:
            continue
        title, when = _title_and_when(row)
        if title:
            out.append(Chat(title, row, when, section))
    return out


def _keyed(found: list[Chat]) -> dict[tuple[str, str, int], Any]:
    """Each different chat once: (name, last date, which of those) -> its row. The same
    chat is listed again under "Groups in common"; two in one section are two chats."""
    out: dict[tuple[str, str, int], Any] = {}
    counts: dict[tuple[str, str, str], int] = {}
    for c in found:
        n = counts[c.title, c.when, c.section] = (
            counts.get((c.title, c.when, c.section), 0) + 1
        )
        out.setdefault((c.title, c.when, n), c.row)
    return out


@_steady("")
def _chat_title(win: Any) -> str:
    """The name at the top of the open chat."""
    main = _part(win, "main")
    if main is None:
        return ""
    texts = (c for c in _walk(main, 14) if c.ControlTypeName == "TextControl")
    first = next((c for c in texts if (c.Name or "").strip()), None)
    if first is None:
        return ""
    # A name with emoji in it is several pieces side by side.
    around = first.GetParentControl()
    whole = _leaves(around) if around is not None else ""
    return whole if whole.startswith(first.Name.strip()) else first.Name.strip()


@_steady(None)
def _message_box(win: Any) -> Any:
    """The box at the bottom of the open chat (its search box, if any, is at the top)."""
    main = _part(win, "main")
    if main is None:
        return None
    boxes = [c for c in _walk(main, 25) if c.ControlTypeName == "EditControl"]
    return max(boxes, key=lambda b: b.BoundingRectangle.top, default=None)


def _is_empty(box: Any) -> bool:
    text = _written(box).strip("\u200b\ufeff \r\n")
    return not text or text.lower().startswith(("type a message", "type to"))


# -- the tool --------------------------------------------------------------------------


def _settled(win: Any, name: str) -> dict[tuple[str, str, int], Any]:
    """The chats that fit a name, once the list has stopped filling in: read too early,
    the first of two looked like the only one."""
    fits: dict[tuple[str, str, int], Any] = {}
    before: list[tuple[str, str, int]] | None = None
    for _ in range(7):
        _go_ahead()
        time.sleep(0.4)
        found = _results(win)
        titles = set(choose(name, [c.title for c in found]))
        fits = _keyed([c for c in found if c.title in titles])
        if fits and list(fits) == before:
            break
        before = list(fits)
    return fits


def _find(
    win: Any, names: list[str], key: tuple[str, str, int] | None = None
) -> tuple[str, str, int]:
    """Open the one chat that fits (or the one the user picked) and say which it was."""
    side = _part(win, "side")
    box = side and _edit(side)
    if not box:
        raise _Stuck(
            "I couldn't find WhatsApp's search box.",
            "मुझे WhatsApp का सर्च बॉक्स नहीं मिला।",
        )
    if any(n.casefold() in _ME for n in names):
        return (_find_me(win, box), "", 1)
    for name in names:
        _fill(win, box, name)
        fits = _settled(win, name)
        if key is not None:
            if key not in fits:
                raise _Stuck(
                    "The list in WhatsApp changed meanwhile, so I wrote nothing. Ask me again.",
                    "इस बीच WhatsApp की सूची बदल गई, इसलिए मैंने कुछ नहीं लिखा। फिर से बोलिए।",
                )
        elif len(fits) > 1:
            raise _Which(name, list(fits))
        elif not fits:
            continue
        picked = key or next(iter(fits))
        _click(win, fits[picked])
        for _ in range(12):
            time.sleep(0.25)
            if _plain(_chat_title(win)) == _plain(picked[0]):
                return picked
        raise _Stuck(
            "The chat didn't open, so I wrote nothing.",
            "चैट नहीं खुली, इसलिए मैंने कुछ नहीं लिखा।",
        )
    raise _Nobody


@_steady(False)
def _is_me(win: Any) -> bool:
    """Is the open chat the user's own? Its top says so."""
    main = _part(win, "main")
    if main is None:
        return False
    bottom = main.BoundingRectangle.top + 120
    return any(
        _YOU in (c.Name or "")
        for c in _walk(main, 14)
        if c.BoundingRectangle.top < bottom
    )


def _find_me(win: Any, box: Any) -> str:
    """Open the user's own chat. Any doubt that it is theirs: nothing is written."""
    _fill(win, box, _YOU)
    rows: list[Chat] = []
    for _ in range(8):
        time.sleep(0.4)
        rows = [c for c in _results(win) if _YOU in (c.row.Name or "")]
        if rows:
            break
    if len(rows) != 1:
        raise _Stuck(
            "I couldn't find your own chat in WhatsApp, so I wrote nothing.",
            "मुझे आपकी अपनी चैट नहीं मिली, इसलिए मैंने कुछ नहीं लिखा।",
        )
    _click(win, rows[0].row)
    for _ in range(12):
        time.sleep(0.25)
        if _is_me(win) and _plain(_chat_title(win)).startswith(
            _plain(rows[0].title.replace(_YOU, ""))
        ):
            return _chat_title(win)  # as its top shows it: checked again before sending
    raise _Stuck(
        "Your own chat didn't open, so I wrote nothing.",
        "आपकी अपनी चैट नहीं खुली, इसलिए मैंने कुछ नहीं लिखा।",
    )


def _click(win: Any, row: Any) -> None:
    from trinity.server import desktop_control as d

    r = row.BoundingRectangle
    if d._front() != win.NativeWindowHandle:
        raise _Stuck(
            "Another window came in front, so I stopped.",
            "बीच में कोई दूसरी विंडो सामने आ गई, इसलिए मैं रुक गई। फिर से बोलिए।",
        )
    d.click_at((r.left + r.right) // 2, (r.top + r.bottom) // 2)


# Words of a request to write someone, in both scripts: what is left is the message.
_ASKING = set(
    """
    जा जाओ जाके जाकर जाकरके करके कर करो करना करें करिए कीजिए करदो दो दे देना दीजिए दिया भेज भेजो भेजना भेजें
    भेजिए भेजदो लिख लिखो लिखना लिखें पर पे में को से का के की कि ने मेरे मेरा मेरी मुझे मैसेज मेसेज संदेश एक और
    है हैं हो था तू तुम आप अब अभी फिर फिरसे दोबारा वापस यार अरे ज़रा जरा कृपया प्लीज़ प्लीज ओके ठीक हाँ हां ना न सर
    वहाँ वहां यहाँ यहां वाला वाले वाली नाम चैट खोल खोलो खोलकर खोलके खोलना चाहिए चाहता चाहती हूँ हूं उसे उसको इसे
    इसको इस उस whatsapp ट्रिनिटी
    ja jao jake jaake jakar kar karo karke karna do de dena bhej bhejo bhejna bhejdo likh likho likhna par pe
    pay me mein ko se ka ke ki mere mera meri mujhe ek aur hai hain tu tum aap ab abhi phir fir se dobara yaar
    are arey zara please ok okay haan han sir wahan yahan wala wale naam chat kholo khol use usko isko is us
    trinity go to on in my a an the send write text drop shoot message messages msg massage sms and then can could
    you i want would like again now for him her them open tell
    """.split()
)
_KO = re.compile(r"(\S+\s+){0,2}\S+\s+(को|ko)(?=\s|$)", re.I)


def _words(text: str) -> list[str]:
    from trinity import hindi

    kept = re.sub(r"[^\w\u0900-\u097f']+", " ", text.lower())
    # "व्हाट्सएप" in any of its spellings -> whatsapp; other words stay as they are
    return [
        "whatsapp" if hindi.latin(w, guess=False) == "whatsapp" else w
        for w in kept.split()
    ]


def _their_words(said: str) -> str:
    """The brain adds the Latin spelling after a Hindi sentence for its other tools; the
    sentence alone is wanted here."""
    from trinity import hindi

    if hindi.DEVANAGARI.search(said):
        for m in re.finditer(" ", said):
            if hindi.latin(said[: m.start()]) == said[m.end() :]:
                return said[: m.start()]
    return said


def _said_what(said: str, names: list[str]) -> bool:
    """Did they say what to write? "Message my brother" holds no message, and the AI made
    one up. Any word it can't place counts as the message: then the AI is believed."""
    rest = _KO.sub(" ", said, count=1)
    of_name = {w for n in names for w in _words(n)}
    heard = {_sound(w) for w in of_name if w.isascii()} - {""}
    return any(
        w not in _ASKING
        and w not in of_name
        and not (w.isascii() and _sound(w) in heard)
        for w in _words(rest)
    )


_NTH_HI = ["पहला", "दूसरा", "तीसरा", "चौथा", "पाँचवाँ", "छठा"]
_NTH_EN = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth"]
_DAYS_HI = {
    "today": "आज", "yesterday": "कल", "monday": "सोमवार", "tuesday": "मंगलवार",
    "wednesday": "बुधवार", "thursday": "गुरुवार", "friday": "शुक्रवार",
    "saturday": "शनिवार", "sunday": "रविवार",
}  # fmt: skip


def _day(when: str, hi: bool) -> str:
    if re.match(r"\d{1,2}[:.]\d\d", when):
        when = "today"
    return _DAYS_HI.get(when.lower(), when) if hi else when.lower()


def _list(keys: list[tuple[str, str, int]], hi: bool) -> str:
    out = []
    for i, (title, when, _n) in enumerate(keys):
        nth = (_NTH_HI if hi else _NTH_EN)[i]
        day = _day(when, hi)
        if day:
            day = f", आख़िरी बात {day}" if hi else f", last chat {day}"
        out.append(f"{nth}: {title}{day}")
    return ("। " if hi else ". ").join(out)


def _ask(state: dict[str, Any], need: str, english: str, hindi: str) -> dict[str, Any]:
    return {
        "ask": hindi if state["hi"] else english,
        "state": {**state, "need": need},
    }


def _ask_which(state: dict[str, Any], again: bool = False) -> dict[str, Any]:
    keys = state["options"]
    many_en = (
        "I didn't get which one" if again else f"I found {len(keys)} chats that fit"
    )
    many_hi = "मैं समझ नहीं पाई कि कौन सा" if again else f"इस नाम की {len(keys)} चैट मिलीं"
    return _ask(
        state,
        "who",
        f"{many_en}. {_list(keys, False)}. Which one? Say first or second.",
        f"{many_hi}। {_list(keys, True)}। किसे भेजूँ? पहला या दूसरा बोलिए।",
    )


def run(name: str, args: dict[str, Any], said: str) -> Any:
    from trinity.trinity_voice import is_hindi

    said = _their_words(said)
    names = [str(args.get(k) or "").strip()[:80] for k in ("contact", "contact_hindi")]
    text = str(args.get("message") or "").strip()[:2000]
    if said and not _said_what(said, names):
        text = ""
    return _go_on(
        {
            "names": list(
                dict.fromkeys(x for n in names if n for x in (n, *spellings(n)))
            ),
            "text": text,
            "hi": is_hindi(said),
            "key": None,  # the chat the user picked, once they had to
            "here": bool(args.get("here")) and not any(names),  # the chat that is open
            "open": False,  # they meant the chat that is open
            "tries": 0,
        }
    )


def _go_on(state: dict[str, Any]) -> dict[str, Any]:
    """As far as it can get: a question, the yes to wait for, or why it stopped."""
    import uiautomation as auto

    hi = state["hi"]
    _MINE.stops = _STOPS[0]
    if not state["names"] and not state.get("here"):
        return _ask(state, "name", "Who is the message for?", "मैसेज किसे भेजना है?")
    with auto.UIAutomationInitializerInThread():
        try:
            win = _open()
            if state.get("here"):
                state = _here(win, {**state, "here": False})
                if not state["names"]:
                    return _ask(state, "name", "Who is the message for?", "मैसेज किसे भेजना है?")
            if state["open"] and _plain(_chat_title(win)) == _plain(state["key"][0]):
                key = state["key"]
            else:
                key = _find(win, state["names"], state["key"])
            title = key[0]
            me = any(n.casefold() in _ME for n in state["names"])
            to = ("खुद को" if hi else "yourself") if me else title
            if not state["text"]:
                state = {**state, "key": None if me else key}
                return _ask(
                    state,
                    "text",
                    f"What should I write to {to}?",
                    "खुद को क्या लिखूँ?" if me else f"{title} को क्या लिखूँ?",
                )
            text = state["text"]
            box = _message_box(win)
            if box is None:
                raise _Stuck(
                    f"I can't write in the chat with {title}.",
                    f"{title} की चैट में मैं लिख नहीं सकती।",
                )
            if not _is_empty(box):
                raise _Stuck(
                    f"There is already something typed to {title}. Send or clear it first, then ask me again.",
                    f"{title} की चैट में पहले से कुछ लिखा हुआ है। पहले उसे भेज दीजिए या मिटा दीजिए, फिर मुझे बोलिए।",
                )
            _fill(win, box, text)
            if not _same_text(_written(_message_box(win)), text):
                _clear(win)
                raise _Stuck(
                    "The message didn't go in correctly, so I removed it.",
                    "मैसेज ठीक से नहीं लिखा गया, इसलिए मैंने उसे हटा दिया। कुछ नहीं भेजा।",
                )
        except _Which as which:
            return _ask_which(
                {**state, "names": [which.name], "options": which.keys[: len(_NTH_EN)]}
            )
        except _Nobody:
            shown = state["names"][0]
            return _ask(
                {**state, "names": []},
                "name",
                f"I couldn't find {shown} in your WhatsApp. How is the name saved?",
                f"WhatsApp में {shown} नाम से कोई नहीं मिला। नाम कैसे सेव है?",
            )
        except _Stuck as why:
            return {
                "final": why.said(hi)
            }  # to the user: contact names are not for the AI
        except (OSError, _COM_ERROR):
            logger.warning("WhatsApp changed while it was used", exc_info=True)
            return {
                "final": "WhatsApp बीच में बदल गया, इसलिए मैं रुक गई। कुछ नहीं भेजा। एक बार फिर से बोलिए।"
                if hi
                else "WhatsApp changed while I was in it, so I stopped. Nothing was sent. Ask me once more."
            }
    if state.get("options") and (day := _day(key[1], hi)):  # which of them it was
        title_said = f"{title} ({'आख़िरी बात ' if hi else 'last chat '}{day})"
    else:
        title_said = title
    if hi:
        ask = f"{'खुद को' if me else f'{title_said} को'} WhatsApp: “{text}”। भेजने के लिए हाँ बोलिए, हटाने के लिए नहीं।"
    else:
        ask = f"WhatsApp to {to if me else title_said}: “{text}”. Say yes to send it, or no to remove it."
    return {
        "confirm": ask,
        "action": "send",
        "args": {"title": title, "text": text, "me": me, "hi": hi},
    }


def _here(win: Any, state: dict[str, Any]) -> dict[str, Any]:
    """"Message him": the name just searched for, else the chat that is open. A search is
    the later wish: an older chat may still be open beside it."""
    box = _edit(_part(win, "side"))
    typed = _written(box).strip("\u200b\ufeff \r\n") if box is not None else ""
    if _results(win) and typed and not typed.lower().startswith("search"):
        return {**state, "names": list(dict.fromkeys([typed, *spellings(typed)]))}
    title = _chat_title(win)
    if title:
        return {**state, "names": [title], "key": (title, "", 1), "open": True}
    return state


# -- the user's answer to a question of ours ---------------------------------------------

_NTH = [
    r"पहल[ाीे]|pehl[aei]|pahl[aei]|first|1st",
    r"द[ूु]सर[ाीे]|d[uo]+sr[aei]|second|2nd",
    r"तीसर[ाीे]|t[ei]+sr[aei]|third|3rd",
    r"चौथ[ाीे]|chauth[aei]|fourth|4th",
    r"पा[ँं]चव[ाीे]\S*|pa+nchv\S*|fifth|5th",
    r"छठ[ाीेव]\S*|chh?ath[aei]|sixth|6th",
]
_COUNT = ["1 एक ek one", "2 दो do two", "3 तीन teen three", "4 चार char four", "5 पाँच पांच five", "6 छह छः six"]  # fmt: skip
_LAST = r"आख़िरी|आखिरी|आखरी|aa?kh[ia]+ri|last"
_THIS = r"इस|इसी|ये|यह|यही|जो खुल\S*|is|isi|ye|yeh|yahi|this|open"
_CUE = re.compile(
    r"वाल|मैसेज|मेसेज|भेज|उस|किस|चैट|नंबर|नम्बर|wal[aei]|bhej|send|message|msg|chat|number|which|that",
    re.I,
)
_OTHER = re.compile(  # plainly not a name: a question, or something else to do
    r"(?<!\w)(क्या|कौन|कब|कहाँ|कहां|कितन\S*|क्यों|कैसे|खोल\S*|चला\S*|बजा\S*|बंद|what|when|where|why|how|"
    r"who|open|play|close|kya|kaun|kab|kahan|kitn\w*|kholo?|chala\w*|band)(?!\w)",
    re.I,
)
_LEAD = re.compile(  # "लिखो कि ..." / "please write the message ...": how they begin
    r"^(?:(?:please|प्लीज़|प्लीज|zara|ज़रा)\s+)?(?:(?:उसको|उसे|usko|use|him|her)\s+)?"
    r"(?:(?:मैसेज|मेसेज|message|msg)\s+)?"
    r"(?:(?:लिख|बोल|कह|भेज)(?: ?दो| ?दे| ?देना|ो|ना)?|(?:likh|bol|keh|bhej)(?:o|na)?(?: ?do| ?de)?|"
    r"write|say|type|tell (?:him|her|them)|send)"
    r"(?:\s+(?:the|a|this|ek|एक))?(?:\s+(?:message|msg|मैसेज|मेसेज))?(?:\s+(?:कि|की|ki|that|saying))?[\s,:]+",
    re.I,
)
_DROP = re.compile(  # plainly "leave it", whatever was asked
    r"^\W*(?:cancel|stop|leave|forget|drop)(?: (?:it|this|that|the))?(?: (?:task|message|msg))?\W*$"
    r"|^\W*(?:रहने दो|छोड़ो|छोड़ दो|कैंसिल(?: कर दो| करो)?|मत भेजो|rehne do|chhodo|cancel kar do|mat bhejo)\W*$",
    re.I,
)


def _has(pattern: str, said: str) -> bool:
    return bool(
        re.search(
            rf"(?<![\w\u0900-\u097f])({pattern})(?![\w\u0900-\u097f])", said, re.I
        )
    )


def picked(said: str, keys: list[tuple[str, str, int]]) -> int | None:
    """Which of the chats just read out they mean; None if that isn't clear."""
    nth = [i for i, p in enumerate(_NTH) if _has(p, said)]
    if nth:
        return nth[0] if len(nth) == 1 and nth[0] < len(keys) else None
    words = _words(said)
    sounds = {_sound(x) for w in words for x in (w, *spellings(w))} - {""}

    def one(scores: list[int]) -> int | None:
        top = max(scores)
        return scores.index(top) if top and scores.count(top) == 1 else None

    def named(title: str) -> int:
        return sum(
            w in words or (len(_sound(w)) > 1 and _sound(w) in sounds)
            for w in _plain(title).split()
        )

    if (i := one([named(t) for t, _, _ in keys])) is not None:
        return i
    days = [{_day(when, True), _day(when, False)} - {""} for _, when, _ in keys]
    if (i := one([int(any(d in said.lower() for d in ds)) for ds in days])) is not None:
        return i
    bare = [
        w
        for w in words
        if w not in {"नंबर", "नम्बर", "number", "option", "वाला", "वाले", "को", "पर", "पे"}
    ]
    if len(bare) == 1:  # "do" alone is two; "bhej do" is not
        for i, c in enumerate(_COUNT[: len(keys)]):
            if bare[0] in c.split():
                return i
    return len(keys) - 1 if _has(_LAST, said) else None


def answer(state: dict[str, Any], said: str) -> dict[str, Any] | None:
    """Go on with what they answered; None if they are talking about something else."""
    from trinity import hindi
    from trinity.server import trinity_brain

    said = said.strip()
    words, need, hi = _words(said), state["need"], state["hi"]
    no = trinity_brain._NO.match(hindi.latin(said, guess=False))
    if _DROP.match(said) or (no and len(words) <= (2 if need == "text" else 4)):
        return {"final": "ठीक है, मैसेज नहीं भेजा।" if hi else "Okay, I sent nothing."}
    if need == "text":
        text = _LEAD.sub("", said).strip()
        return _go_on({**state, "text": text[:2000]}) if text else None
    if need == "who":
        keys = state["options"]
        i = picked(said, keys)
        if i is not None:
            return _go_on({**state, "key": keys[i]})
        if _has(_THIS, said) and (key := _open_one(keys)) is not None:
            return _go_on({**state, "key": key, "open": True})
        if not _CUE.search(said) and not _has(_THIS, said):
            return None
        if state["tries"] < 2:
            return _ask_which({**state, "tries": state["tries"] + 1}, again=True)
        return {
            "final": "मैं तय नहीं कर पाई कि किसे भेजना है, इसलिए कुछ नहीं भेजा। पूरा नाम बोलकर फिर से कहिए।"
            if hi
            else "I couldn't tell who you mean, so I sent nothing. Ask again with the full name."
        }
    name = " ".join(w for w in words if w not in _ASKING or w in _ME)
    if _OTHER.search(said) or not 1 <= len(name.split()) <= 4:
        return None
    return _go_on({**state, "names": [name, *spellings(name)]})


def _open_one(keys: list[tuple[str, str, int]]) -> tuple[str, str, int] | None:
    """ "This one": the chat that is open, if it is one of those read out."""
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        try:
            title = _plain(_chat_title(_open()))
        except _Stuck:
            return None
    return next((k for k in keys if title and _plain(k[0]) == title), None)


def _ready(win: Any, args: dict[str, Any]) -> bool:
    box = _message_box(win)
    return (
        box is not None
        and _plain(_chat_title(win)) == _plain(args["title"])
        and _same_text(_written(box), args["text"])
        and (not args.get("me") or _is_me(win))
    )


def _clear(win: Any) -> None:
    box = _message_box(win)
    if box is not None:
        _fill(win, box, "")


def execute(action: str, args: dict[str, Any]) -> str:
    """After the yes: send it, if the chat and the text are still what was read out."""
    import uiautomation as auto

    from trinity.server import desktop_control as d

    if action != "send":
        return f"Unknown WhatsApp action {action}"
    changed = _CHANGED_HI if args.get("hi") else _CHANGED
    with auto.UIAutomationInitializerInThread():
        try:
            win = _open()
            if not _ready(win, args):
                return changed
            box = _message_box(win)
            box.SetFocus()
            time.sleep(0.3)
            f = auto.GetFocusedControl()
            if (
                f is None
                or _place(f) != _place(box)
                or d._front() != win.NativeWindowHandle
            ):
                return changed
            d.press("enter")
            # From here it may be on its way: whatever happens, never say it failed, or
            # the user would send it twice.
            return _sent(win, args)
        except _Stuck as why:
            return why.said(bool(args.get("hi")))


def _sent(win: Any, args: dict[str, Any]) -> str:
    hi = args.get("hi")
    to = ("खुद" if hi else "yourself") if args.get("me") else args["title"]
    for _ in range(10):
        time.sleep(0.3)
        try:
            box = _message_box(win)
            if box is not None and _is_empty(box):
                return f"{to} को भेज दिया।" if hi else f"Sent to {to}."
        except Exception:  # noqa: BLE001 - the page is redrawing: look again
            continue
    if hi:
        return (
            f"मैंने {to} को भेजने वाला बटन दबा दिया, पर दिखा नहीं कि मैसेज गया या नहीं। "
            "दोबारा भेजने से पहले WhatsApp में देख लीजिए।"
        )
    return (
        f"I pressed send to {to}, but couldn't see whether it went. "
        "Please look in WhatsApp before sending it again."
    )


def cancel(action: str, args: dict[str, Any]) -> None:
    """After a no: take the text out of the box again, if it is still only ours."""
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        try:
            win = _open()
            if _ready(win, args):
                _clear(win)
        except _Stuck as why:
            logger.info("WhatsApp draft not cleared: %s", why)
