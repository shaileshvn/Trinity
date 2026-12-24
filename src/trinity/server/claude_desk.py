"""Handing a video job to the Claude app on this PC, the way the user does it by hand:
bring Claude to the front, open a new session, name the skill, give the topic, send.

Nothing here answers Claude's own questions or presses its Allow buttons: once the job
is started it is between the user and Claude.
"""

from __future__ import annotations

import ctypes
import difflib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

NEW_SESSION = "ctrl+n"  # Claude Desktop's own shortcut on Windows


def skills() -> dict[str, str]:
    """Each skill installed for Claude on this PC: name -> what it says it is for."""
    out: dict[str, str] = {}
    for path in sorted((Path.home() / ".claude" / "skills").glob("*/SKILL.md")):
        try:
            head = path.read_text(encoding="utf-8", errors="replace")[:3000]
        except OSError:
            continue
        name = re.search(r"^name:\s*(.+)$", head, re.M)
        about = re.search(r"^description:\s*(.+)$", head, re.M)
        out[(name[1].strip().strip("\"'") if name else path.parent.name)] = (
            about[1].strip() if about else ""
        )[:300]
    return out


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def pick(named: str, have: dict[str, str] | None = None) -> str:
    """The installed skill the user meant: "arya explores", "toon 2d", "आर्या एक्सप्लोर्स".
    "" when none is close enough to be sure."""
    have = skills() if have is None else have
    said = [named]
    if re.search(r"[\u0900-\u097f]", named):
        try:
            from trinity.server import whatsapp

            said += whatsapp.spellings(named)
        except Exception:  # noqa: BLE001 - the name as said is still tried
            logger.debug("no spellings", exc_info=True)
    best, score = "", 0.0
    for text in said:
        words = re.sub(
            r"\b(the|skill|style|type|wala|wali|waala|video|videos)\b",
            " ",
            text.lower(),
        ).split()
        grams = {
            _squash(" ".join(words[i:j]))
            for i in range(len(words))
            for j in range(i + 1, min(i + 3, len(words)) + 1)
        }
        for gram in grams - {""}:
            for name in have:
                r = difflib.SequenceMatcher(None, gram, _squash(name)).ratio()
                if r > 0.6 and _bones(gram) == _bones(name):
                    r = max(
                        r, 0.9
                    )  # the same sounds, spelt another way: "raydan", "tune 2d"
                if r > score:
                    best, score = name, r
    return best if score >= 0.8 else ""


def _bones(text: str) -> str:
    """A name by its consonant sounds: how it survives being said and written back."""
    t = (
        _squash(text)
        .replace("x", "ks")
        .replace("ck", "k")
        .replace("c", "k")
        .replace("ph", "f")
        .replace("z", "s")
    )
    t = re.sub(r"[aeiouyhw]", "", t)
    return re.sub(r"(.)\1+", r"\1", t)


def prompt(topic: str, skill: str, details: str = "") -> str:
    """What gets typed into Claude: one line, since Enter sends it."""
    ask = f"Use the {skill} skill. " if skill else ""
    ask += f"Make a video on: {topic.strip().rstrip('.')}."
    if details.strip():
        ask += f" {details.strip()}"
    return " ".join(ask.split())[:900]


# -- the Claude window -------------------------------------------------------------------


def _exe_of(hwnd: int) -> str:
    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = ctypes.windll.kernel32.OpenProcess(
        0x1000, False, pid.value
    )  # QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(520), ctypes.c_ulong(520)
        ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(
            h, 0, buf, ctypes.byref(size)
        )
        return buf.value if ok else ""
    finally:
        ctypes.windll.kernel32.CloseHandle(h)


def _is_claude(hwnd: int) -> bool:
    """Claude's own app window: not a browser tab that happens to be called Claude."""
    u = ctypes.windll.user32
    cls = ctypes.create_unicode_buffer(80)
    u.GetClassNameW(hwnd, cls, 80)
    if (
        not cls.value.startswith("Chrome_WidgetWin")
        or not u.IsWindowVisible(hwnd)
        or not u.GetWindowTextLengthW(hwnd)
    ):
        return False
    return Path(_exe_of(hwnd)).name.lower() == "claude.exe"


def window() -> int:
    found: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(hwnd: int, _l: int) -> bool:
        if _is_claude(hwnd):
            found.append(hwnd)
        return True

    ctypes.windll.user32.EnumWindows(each, 0)
    return found[0] if found else 0


def _open() -> int:
    """Start Claude through its own link and wait for its window."""
    try:
        os.startfile("claude://")  # noqa: S606 - the app's registered link, nothing from the user in it
    except OSError:
        return 0
    for _ in range(40):
        time.sleep(0.5)
        if hwnd := window():
            time.sleep(2.5)  # its page needs a moment after the window shows
            return hwnd
    return 0


def sessions() -> list[dict[str, Any]] | None:
    """Claude's own list of sessions on this PC (None if its command isn't installed)."""
    exe = shutil.which("claude")
    if not exe:
        return None
    try:
        out = subprocess.run(  # noqa: S603 - a fixed command, nothing from the user in it
            [exe, "agents", "--json", "--all"], capture_output=True, text=True, timeout=12, encoding="utf-8",
            errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdin=subprocess.DEVNULL,
        )  # fmt: skip
        rows = json.loads(out.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else None


def _began(before: set[str], wait: float = 9.0) -> dict[str, Any] | bool | None:
    """The new Claude Code session, False if none appeared, None when there is no way to tell."""
    if sessions() is None:
        return None
    end = time.time() + wait
    while time.time() < end:
        for row in sessions() or []:
            if (
                str(row.get("sessionId")) not in before
                and row.get("kind") == "interactive"
            ):
                return row
        time.sleep(1.0)
    return False


def _in_prompt() -> bool | None:
    """Is the cursor in Claude's message box? None when Windows can't say."""
    try:
        import uiautomation as auto

        with auto.UIAutomationInitializerInThread():
            return auto.GetFocusedControl().ControlTypeName == "EditControl"
    except Exception:  # noqa: BLE001 - not knowing is not a no
        logger.debug("focus not read", exc_info=True)
        return None


def _to_prompt(hwnd: int) -> bool:
    """Put the cursor in Claude's message box (it was in a side pane, or on a button)."""
    try:
        import uiautomation as auto

        with auto.UIAutomationInitializerInThread():
            box = auto.ControlFromHandle(hwnd).EditControl(
                Name="Prompt", searchDepth=40
            )
            if not box.Exists(2, 0.3):
                return False
            box.SetFocus()
            time.sleep(0.3)
            return auto.GetFocusedControl().ControlTypeName == "EditControl"
    except Exception:  # noqa: BLE001 - then nothing is typed
        logger.debug("message box not reached", exc_info=True)
        return False


def _watch_loop(
    ident: str, say: str, polls: int, tell: Any, pause: float = 20.0
) -> int:
    """Tell the user each time Claude stops on this job: it is done, or it is asking.
    Returns how often it told. A stop counts once it has lasted two looks."""
    was_busy, still, told = True, 0, 0
    for _ in range(polls):
        time.sleep(pause)
        rows = sessions()
        if rows is None:
            continue
        row = next((r for r in rows if str(r.get("sessionId")) == ident), None)
        if row is None:
            break  # the session was closed
        if row.get("status") == "busy":
            was_busy, still = True, 0
            continue
        still += 1
        if was_busy and still >= 2:
            was_busy = False
            told += 1
            tell(say)
    return told


def _watch(ident: str, topic: str, hi: bool) -> None:
    from trinity.server import assistant_tools

    say = (
        f"{topic} वाले वीडियो पर Claude रुक गया है: या तो काम पूरा है, या वह आपके जवाब का इंतज़ार कर रहा है।"
        if hi
        else f"Claude has stopped on your video about {topic}: it is done, or it is waiting for your answer."
    )
    threading.Thread(
        target=_watch_loop,
        args=(
            ident,
            say,
            12 * 180,
            lambda text: assistant_tools.push_event("claude", text),
        ),
        daemon=True,
        name="claude-watch",
    ).start()


def status(hi: bool = False) -> str:
    """Which Claude sessions are working and which have stopped."""
    rows = sessions()
    if rows is None:
        return (
            "इस पीसी पर मैं Claude के सेशन नहीं देख पा रही।"
            if hi
            else "I can't see Claude's sessions on this PC."
        )
    live = [
        r
        for r in rows
        if r.get("kind") in ("interactive", "background") and r.get("name")
    ]
    if not live:
        return (
            "अभी Claude का कोई सेशन खुला नहीं है।"
            if hi
            else "No Claude session is open right now."
        )
    busy = [str(r["name"])[:50] for r in live if r.get("status") == "busy"]
    idle = [str(r["name"])[:50] for r in live if r.get("status") != "busy"]
    out = []
    if busy:
        out.append(
            f"Claude अभी काम कर रहा है: {', '.join(busy[:4])}।"
            if hi
            else f"Claude is working on: {', '.join(busy[:4])}."
        )
    if idle:
        out.append(
            f"रुके हुए, पूरे या आपके जवाब के इंतज़ार में: {', '.join(idle[:4])}।"
            if hi
            else f"Stopped, finished or waiting for you: {', '.join(idle[:4])}."
        )
    return " ".join(out)


def start(topic: str, skill: str = "", details: str = "", hi: bool = False) -> str:
    """Open a new Claude session and send the job. Says plainly what happened."""
    topic = " ".join(topic.split())
    if not topic:
        return (
            "वीडियो किस टॉपिक पर बनाना है?" if hi else "What should the video be about?"
        )
    if sys.platform != "win32":
        return "I can start Claude jobs only on Windows."
    from trinity.server import desktop_control as d

    have = skills()
    chosen = pick(skill, have) if skill.strip() else ""
    unknown = bool(skill.strip()) and not chosen
    if not chosen and "master" in have:
        chosen = "master"  # the user's own skill that picks the right video skill
    text = prompt(topic, chosen, details)
    before = {str(r.get("sessionId")) for r in (sessions() or [])}
    hwnd = window() or _open()
    if not hwnd:
        return (
            "Claude ऐप नहीं खुला। उसे खोलकर फिर बोलिए।"
            if hi
            else "I couldn't open the Claude app. Open it and ask me again."
        )
    if ctypes.windll.user32.IsIconic(hwnd):
        ctypes.windll.user32.ShowWindow(hwnd, 9)
    d.focus(hwnd)
    time.sleep(0.5)
    if not _is_claude(ctypes.windll.user32.GetForegroundWindow()):
        return (
            "Claude सामने नहीं आया, इसलिए मैंने कुछ टाइप नहीं किया।"
            if hi
            else "Claude didn't come to the front, so I typed nothing."
        )
    d.press(NEW_SESSION)
    time.sleep(1.5)
    if not _is_claude(
        ctypes.windll.user32.GetForegroundWindow()
    ):  # never type into another window
        return (
            "Claude सामने नहीं रहा, इसलिए मैंने कुछ टाइप नहीं किया।"
            if hi
            else "Claude lost the front, so I typed nothing."
        )
    if _in_prompt() is False and not _to_prompt(
        hwnd
    ):  # the cursor is somewhere else: typing would land in the wrong place
        if hi:
            return "Claude में नया सेशन खोल दिया, पर कर्सर मैसेज बॉक्स में नहीं है, इसलिए मैंने कुछ टाइप नहीं किया।"
        return "I opened a new session in Claude, but the cursor isn't in its message box, so I typed nothing."
    d.type_text(text, newline="shift+enter")
    time.sleep(0.4)
    if not _is_claude(ctypes.windll.user32.GetForegroundWindow()):
        return (
            "टाइप करते समय Claude सामने से हट गया। Claude में देख लीजिए।"
            if hi
            else "Claude lost the front while I typed. Have a look at it."
        )
    d.press("enter")
    began = _began(before)
    if isinstance(began, dict):
        _watch(str(began.get("sessionId")), topic, hi)
    using = f"{chosen} skill" if chosen else "no skill named"
    if hi:
        say = f"Claude में नया सेशन शुरू कर दिया, {chosen + ' स्किल से' if chosen else 'बिना स्किल के'}: {topic}।"
        if unknown:
            say += f" “{skill}” नाम की स्किल नहीं मिली{', इसलिए master चुनेगा' if chosen == 'master' else ''}।"
        if began is False:
            say += " पर मुझे नया Code सेशन बनता नहीं दिखा: Claude की विंडो देख लीजिए, शायद वह Chat टैब पर था।"
        return say + " आगे के सवाल Claude आपसे पूछेगा।"
    say = f"Started a new Claude session ({using}): {topic}."
    if unknown:
        say += f" I found no skill called “{skill}”{', so master will pick one' if chosen == 'master' else ''}."
    if began is False:
        say += " But I didn't see a new Code session appear: look at the Claude window, it may have been on the Chat tab."
    return say + " Claude will ask you its questions there."
