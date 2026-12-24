"""Sleep and wake. Asleep, she does nothing anyone says until "wake up Trinity", or until
she is switched on by hand. Work already going on in the background is finished quietly.

Kept in a small file, so the server, the desktop app and a restart all agree.
"""

from __future__ import annotations

import json
import re
import time

from trinity import hindi
from trinity.core.paths import get_config_dir

_NAME = hindi.WAKE + hindi.WAKE_END
_MORE = r"(?:hey|ok|okay|please|now|again|just|अब|अभी|प्लीज़|प्लीज|हे|अरे|सुनो|ab|abhi|arey?)"
_WAKE = (
    r"(?:wake ?up|woke up|get up|वेक ?अप|जाग(?:ो| जाओ| जा)|उठ(?:ो| जाओ| जा)|"
    r"jaa?go|jaa?g ja+o?|utho|uth ja+o?)"
)
_SLEEP = (
    r"(?:(?:go|get|turn)(?: back)?(?: in)?(?: ?to)?(?: the)? sleep(?: mode)?|sleep mode(?: on)?|sleep(?:ing)?|slip|"
    r"सो जा(?:ओ|इए|ना)?|स्लीप(?: मोड)?(?: (?:में|पर|ऑन))?(?: (?:जाओ|चली जाओ|हो जाओ|करो|कर दो))?|"
    r"so ja+(?:o|iye)?)"
)
_END = r"(?![\w\u0900-\u097f])"
_GAP = r"[\s,.!?।]*"
_TO_WAKE = re.compile(
    rf"^\W*(?:{_MORE}{_END}{_GAP})*(?:{_NAME}{_GAP}(?:{_MORE}{_END}{_GAP})*{_WAKE}{_END}|{_WAKE}{_END}{_GAP}(?:{_MORE}{_END}{_GAP})*{_NAME})"
    rf"(?P<rest>.*)$",
    re.I | re.S,
)
_TO_SLEEP = re.compile(
    rf"^\W*(?:{_MORE}{_END}{_GAP})*(?:{_NAME}{_GAP}(?:{_MORE}{_END}{_GAP})*{_SLEEP}|{_SLEEP}{_END}{_GAP}(?:{_MORE}{_END}{_GAP})*{_NAME})"
    rf"{_END}{_GAP}(?:{_MORE}{_END}{_GAP})*$",
    re.I,
)
# In the middle of a talk her name isn't needed. A bare "sleep" is: it may mean the PC.
_JUST_SLEEP = re.compile(
    rf"^\W*(?:{_MORE}{_END}{_GAP})*(?:go(?: back)? to sleep|sleep mode(?: on)?|सो जाओ|स्लीप मोड|so jao){_END}{_GAP}$",
    re.I,
)
# ...and the same said inside a longer sentence, as speech arrives: "system check. Hey
# Trinity, go to sleep." It ends with it, and nothing names the PC.
_ENDS_ASLEEP = re.compile(
    rf"(?:{_NAME}{_GAP}(?:{_MORE}{_END}{_GAP})*{_SLEEP}|{_SLEEP}{_END}{_GAP}(?:{_MORE}{_END}{_GAP})*{_NAME}"
    rf"|go(?: back)? to sleep|सो जाओ|so jao){_END}{_GAP}(?:{_MORE}{_END}{_GAP})*$",
    re.I,
)
_PC = re.compile(
    r"^(pc|computer|laptop|system|machine|windows|desktop|screen|monitor|पीसी|कंप्यूटर|कम्प्यूटर|लैपटॉप|सिस्टम|स्क्रीन)$",
    re.I,
)
_SLEEP_WORD = re.compile(r"^(sleep\w*|hibernate|स्लीप)$", re.I)


def means_pc(said: str) -> bool:
    """Is it the PC that should sleep? Only when it is named right beside the word:
    "put the PC to sleep". "System check. Trinity, go to sleep" names no PC to sleep."""
    words = re.findall(r"[\w\u0900-\u097f]+", said.lower())
    return any(
        _SLEEP_WORD.match(w) and any(_PC.match(x) for x in words[max(0, i - 4) : i + 4])
        for i, w in enumerate(words)
    )


_LINK = re.compile(r"^[\s,.!?।]*(?:(?:and|then|और|फिर|aur|phir)\b)?[\s,.!?।]*", re.I)


def heard(said: str) -> tuple[str, str]:
    """("wake" | "sleep" | "", what was asked in the same breath: "wake up Trinity and
    open YouTube")."""
    if m := _TO_WAKE.match(said):
        rest = _LINK.sub("", m["rest"]).strip()
        rest = re.sub(rf"^{_MORE}{_END}{_GAP}", "", rest, flags=re.I)
        return "wake", rest if re.search(r"[^\W_]{2}", rest) else ""
    if _TO_SLEEP.match(said) or _JUST_SLEEP.match(said):
        return "sleep", ""
    if _ENDS_ASLEEP.search(said) and not means_pc(said) and len(said.split()) <= 40:
        return "sleep", ""
    return "", ""


def _file():  # noqa: ANN202
    return get_config_dir() / "nap.json"


def state() -> dict[str, float | bool]:
    """{asleep, since (asleep since), woke (last woken), woke_hindi (in Hindi)}."""
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return {
            "asleep": bool(d["asleep"]),
            "since": float(d["since"]),
            "woke": float(d["woke"]),
            "woke_hindi": bool(d.get("woke_hindi")),
        }
    except (OSError, ValueError, KeyError, TypeError):
        return {"asleep": False, "since": 0.0, "woke": 0.0, "woke_hindi": False}


def asleep() -> bool:
    return bool(state()["asleep"])


def set_asleep(on: bool, in_hindi: bool = False) -> None:
    now, old = time.time(), state()
    new = {
        "asleep": on,
        "since": now if on and not old["asleep"] else old["since"],
        "woke": now if not on else old["woke"],
        "woke_hindi": in_hindi if not on else old["woke_hindi"],
    }
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(new), encoding="utf-8")
    tmp.replace(path)
