"""Exact typing: what the user says is typed as it was heard, with no AI in between.

Two ways to use it:
- One line: "type karo main kal aaunga" / "type I will come tomorrow" types just that.
- Typing mode: "typing mode on" / "टाइपिंग मोड चालू करो". Every sentence after it is typed
  where the cursor is, until "typing band karo" / "stop typing". It ends by itself after
  5 quiet minutes, so stray talk can't type into a window much later.

In typing mode a few sentences are commands instead of text: "new line" / "नई लाइन",
"new paragraph" / "नया पैराग्राफ", and "delete that" / "ye hatao" (Ctrl+Z).

Typing goes through the brain's own _run_tool, so its rules still hold: never into a
password field, never into Trinity's own window, and it is in the action log.
"""

from __future__ import annotations

import re
import time
from typing import Any

from trinity import hindi

IDLE_S = 300
STATE: dict[str, Any] = {"on": False, "at": 0.0, "last": 0}

_ON = re.compile(
    r"((start|open|turn on|switch on) )?(typing|dictation|type)( mode)?"
    r"( (on|start|chalu|shuru)( karo| kar do| do)?)?"
    r"|(start|begin) (typing|dictation)"
    r"|(jo (main |mai )?bolu (wo|vo|vahi|wahi) type karo)"
    r"|likhna shuru( karo| kar do)?"
)
_BARE = {"type", "typing", "dictation"}  # one word alone is too easy to hear by mistake
_OFF = re.compile(
    r"(stop|end|exit|close|turn off|switch off) (the )?(typing|dictation|type)( mode)?"
    r"|(typing|dictation|type)( mode)? (off|stop|band|roko|bas)( karo| kar do| do)?"
    r"|likhna band( karo| kar do| do)?|stop|bas|ruko|bas karo|bas ho gaya"
)
_NEWLINE = re.compile(r"(new|next|nai|agla) lines?( par jao)?")
_PARAGRAPH = re.compile(r"(new|next|naya|nai|agla) (paragraph|para)")
_UNDO = re.compile(
    r"(delete|undo|remove|scratch|erase) (that|this|it|last)( line| sentence)?"
    r"|(ye |wo |last wala )?(hatao|hata do|mitao|mita do|delete karo|delete kar do|undo karo)"
)

# One line: the lead-in is dropped and the rest is typed exactly.
_SAY = r"[\s,:;.\-–—।]*"
_ONCE = re.compile(
    r"^\W*(?:(?:please|zara|ज़रा|जरा)\s+)?(?:"
    r"(?:ye|yeh|yah|ये|यह)\s+(?:type|टाइप|टाईप|ताइप|ताईप)\s+(?:karo|kar do|करो|कर दो|करें)"
    r"|(?:type|टाइप|टाईप|ताइप|ताईप)\s+(?:karo|kar do|kariye|करो|कर दो|करें|करिए)(?:\s+(?:ki|कि))?"
    r"|(?:likho|likh do|लिखो|लिख दो)(?:\s+(?:ki|कि))?"
    r"|type\s+(?:exactly|this|out)|write\s+exactly"
    r"|type(?!\s+(?:of|[12]\s+diabetes)\b)"
    r")(?!\w)" + _SAY + r"(?P<text>\S.*)$",
    re.I | re.S,
)
# "type hello in Notepad" / "Notepad mein type karo hello": a task with a place in it,
# so the AI (or Pilot) does it. Quoted text is always exact.
_PLACE = re.compile(
    r"\b(in|into|on|inside)\s+(the\s+|my\s+)?[\w .]{2,30}$|\b(and|then)\s+(press|send|click|hit|post|save|search)\b",
    re.I,
)
_QUOTES = "\"'“”‘’"


def set_on(on: bool) -> str:
    STATE.update(on=on, at=time.time(), last=0)
    if on:
        return (
            "टाइपिंग मोड चालू है। जहाँ लिखना है वहाँ क्लिक करके बोलिए। "
            "बंद करने के लिए बोलिए, टाइपिंग बंद करो।"
        )
    return "टाइपिंग मोड बंद कर दिया।"


def active() -> bool:
    if STATE["on"] and time.time() - STATE["at"] > IDLE_S:
        set_on(False)
    return STATE["on"]


def _strip_wake(said: str) -> str:
    """Text for matching commands only; what is typed is never changed by this."""
    return hindi.latin(re.sub(rf"^\W*{hindi.WAKE}{hindi.WAKE_END}", "", said, flags=re.I))


def _type(conv: str, text: str, said: str, run_tool) -> str:  # noqa: ANN001
    """Types it; "" when it went in, else the reason to say out loud."""
    result = run_tool(conv, "desktop_type", {"text": text, "here": True}, said)
    if result.startswith("Prepared but NOT done"):  # a terminal: it asks first
        from trinity.server import trinity_brain

        return trinity_brain._announce(trinity_brain._DRAFTS[conv])
    return "" if result.startswith("Typed") else result


def once(said: str) -> str | None:
    """The exact text of a one-line "type karo ..." request, or None."""
    m = _ONCE.match(said)
    if not m:
        return None
    text = m["text"].strip()
    if len(text) >= 2 and text[0] in _QUOTES and text[-1] in _QUOTES:
        return text[1:-1]
    if _PLACE.search(text):
        return None
    return text


def handle(conv: str, said: str, run_tool, paused: bool = False) -> str | None:  # noqa: ANN001
    """The reply when this sentence was for typing, else None. "" = typed, say nothing.

    *paused*: Pilot is driving, so a one-line "type ..." belongs to its task."""
    plain = _strip_wake(said)
    if active():
        STATE["at"] = time.time()
        if _OFF.fullmatch(plain):
            return set_on(False)
        if _UNDO.fullmatch(plain):
            if not STATE["last"]:
                return "हटाने के लिए कुछ नहीं है।"
            STATE["last"] = 0
            # Ctrl+Z, not Backspaces: if it takes back too much, Ctrl+Y restores it.
            result = run_tool(conv, "desktop_keys", {"keys": "ctrl+z", "app": ""}, said)
            return "" if result.startswith("Pressed") else result
        if _NEWLINE.fullmatch(plain) or _PARAGRAPH.fullmatch(plain):
            STATE["last"] = 0
            return _type(
                conv, "\n\n" if _PARAGRAPH.fullmatch(plain) else "\n", said, run_tool
            )
        text = said.strip()
        if not text:
            return ""
        failed = _type(conv, text + " ", said, run_tool)
        STATE["last"] = 0 if failed else len(text) + 1
        return failed
    if _ON.fullmatch(plain) and plain not in _BARE:
        return set_on(True)
    if _OFF.fullmatch(plain) and re.search(r"typing|dictation|type|likhna", plain):
        return "टाइपिंग मोड पहले से बंद है।"
    if paused:
        return None
    text = once(said)
    if text is None:
        return None
    return _type(conv, text, said, run_tool) or "लिख दिया।"

