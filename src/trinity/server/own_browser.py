"""Trinity's own browser at work in the background, signed in where the user signed it in.

The user signs in by hand, in an ordinary Edge window on her profile (nothing drives that
window, and no password passes through here). Later she opens the same sites in a minimised
window of her own, so the mouse and the user's browser stay free.

When a site asks to prove there is a human, she stops and says so: that is for the user.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from trinity.server import browser_control as bc

logger = logging.getLogger(__name__)


class NeedsUser(Exception):
    """Something only the user can do; worded for them."""


_HUMAN = re.compile(
    r"just a moment|verify you are human|are you a robot|unusual traffic|security check",
    re.I,
)
_LOGIN = re.compile(
    r"(^|[./])(accounts|login|signin|auth|sso)[./]|/(login|signin|sign-in|log-in|auth)\b",
    re.I,
)


def _exe() -> str:
    for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        exe = Path(os.environ.get(key, ""), "Microsoft/Edge/Application/msedge.exe")
        if exe.exists():
            return str(exe)
    return bc._browser_binary().get("executable_path", "")


def _sign_in_windows() -> list[Any]:
    """The processes of the ordinary window opened for signing in (not her own)."""
    import psutil

    want, out = str(bc.PROFILE_DIR).lower(), []
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() not in ("msedge.exe", "brave.exe"):
            continue
        try:
            line = " ".join(p.cmdline()).lower()
        except psutil.Error:
            continue
        if want in line and "--remote-debugging" not in line and "--type=" not in line:
            out.append(p)
    return out


def sign_in(url: str) -> None:
    """Open an ordinary window on her profile for the user to sign in with."""
    exe = _exe()
    if not exe:
        raise NeedsUser("I need Microsoft Edge on this PC for my own browser.")
    if bc._worker is not None:
        bc._worker.call(lambda w: w.close(), timeout=20)
    bc.PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(  # noqa: S603 - Edge itself, at a checked https address
        [exe, f"--user-data-dir={bc.PROFILE_DIR}", "--no-first-run", "--disable-background-mode",
         "--no-default-browser-check", "--new-window", url]
    )  # fmt: skip


def finish_sign_in(wait: float = 8) -> None:
    """Close that window the ordinary way (its X), so what it was given is saved."""
    procs = _sign_in_windows()
    if not procs:
        return
    pids, user32 = {p.pid for p in procs}, ctypes.windll.user32

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(hwnd: int, _l: int) -> bool:
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)  # WM_CLOSE
        return True

    user32.EnumWindows(each, 0)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not _sign_in_windows():
            time.sleep(0.5)
            return
        time.sleep(0.3)
    raise NeedsUser("Please close the sign-in window first, then press Check again.")


def rest() -> None:
    """Close her browser when the background work is done, unless the user has it open."""
    if bc._worker is not None:
        try:
            bc._worker.call(lambda w: w.close() if w._hidden else None, timeout=20)
        except Exception:  # noqa: BLE001 - it closes with Trinity at the latest
            logger.debug("her browser not closed", exc_info=True)


class Tab:
    """One background page. Each step is a short job, so other work gets its turn."""

    def __init__(self, url: str) -> None:
        if _sign_in_windows():
            raise NeedsUser(
                "The sign-in window is still open. Finish there and press Check."
            )
        self._w = bc._w()

        def start(w: Any) -> Any:
            page = w.background_page()
            page.goto(url, wait_until="domcontentloaded", timeout=40000)
            return page

        self.page = self._w.call(start, timeout=90)

    def do(self, fn: Any, timeout: float = 45) -> Any:
        return self._w.call(lambda _w: fn(self.page), timeout=timeout)

    def close(self) -> None:
        try:
            self._w.call(lambda _w: self.page.close(), timeout=15)
        except Exception:  # noqa: BLE001 - it is gone either way
            logger.debug("background page not closed", exc_info=True)

    def __enter__(self) -> Tab:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def settle(self, seconds: float = 3) -> None:
        self.do(lambda p: p.wait_for_timeout(int(seconds * 1000)), timeout=seconds + 20)

    def text(self, limit: int = 20000) -> str:
        return self.do(lambda p: p.inner_text("body"))[:limit]

    def refuse_if_blocked(self, name: str) -> None:
        title, body, url = self.do(
            lambda p: (p.title(), p.inner_text("body")[:600], p.url)
        )
        if _HUMAN.search(title) or (len(body) < 500 and _HUMAN.search(body)):
            raise NeedsUser(
                f"{name} wants to check that you're human. Press Connect, do that yourself, then try again."
            )
        u = urlparse(url)
        if _LOGIN.search(f"{u.hostname or ''}{u.path}"):
            raise NeedsUser(
                f"I'm not signed in to {name}. Press Connect and sign in once."
            )


# -- reading ---------------------------------------------------------------------------


def read_site(name: str, url: str, limit: int = 15000) -> str:
    """The text of a page of a connected site, as the user would see it."""
    with Tab(url) as tab:
        tab.settle(5)
        tab.refuse_if_blocked(name)
        return re.sub(r"\n{3,}", "\n\n", tab.text(limit))


def transcript(video: str) -> str:
    """What is said in a video, from YouTube's own "Show transcript" panel; "" if none."""
    try:
        with Tab(f"https://www.youtube.com/watch?v={video}") as tab:

            def show(p: Any) -> str:
                p.evaluate(
                    "() => document.querySelectorAll('video').forEach(v => { v.muted = true; v.pause(); })"
                )
                for button in (
                    "Reject all",
                    "Accept all",
                ):  # the cookie page: the most private choice
                    b = p.get_by_role("button", name=button)
                    if button == "Reject all" and b.count():
                        b.first.click()
                        p.wait_for_timeout(2000)
                # the page holds hidden copies of both buttons
                p.locator("#expand:visible").first.click(timeout=8000)
                p.locator(
                    "ytd-video-description-transcript-section-renderer button:visible"
                ).first.click(timeout=8000)
                rows = p.locator(
                    "ytd-transcript-segment-renderer .segment-text, transcript-segment-view-model span[role=text]"
                )
                rows.first.wait_for(timeout=12000)
                return " ".join(t.strip() for t in rows.all_inner_texts())

            tab.settle(3)
            return re.sub(r"\s+", " ", tab.do(show, timeout=60))[:30000]
    except NeedsUser:
        raise
    except Exception as exc:  # noqa: BLE001 - many videos have none
        logger.info("No transcript for %s: %s", video, type(exc).__name__)
        return ""


# -- ChatGPT ---------------------------------------------------------------------------

CHATGPT = "https://chatgpt.com/"
_BOX = "#prompt-textarea, main textarea:visible, main [contenteditable=true]:visible"
_ANSWER = '[data-message-author-role="assistant"], [data-turn="assistant"]'
_STOP = '[data-testid="stop-button"]'


def chatgpt_ready(tab: Tab) -> None:
    tab.settle(4)
    tab.refuse_if_blocked("ChatGPT")
    signed_out, box = tab.do(
        lambda p: (
            p.locator('[data-testid="login-button"]').count()
            or bool(
                re.search(
                    r"^(log in|sign up for free)$",
                    p.inner_text("body")[:400],
                    re.I | re.M,
                )
            ),
            p.locator(_BOX).count(),
        )
    )
    if signed_out:
        raise NeedsUser("I'm not signed in to ChatGPT. Press Connect and sign in once.")
    if not box:
        raise NeedsUser(
            "ChatGPT didn't show its message box. Press Connect and look at it once."
        )


def ask_chatgpt(
    prompt: str, stopped: Any = lambda: False, wait: float = 300, url: str = CHATGPT
) -> str:
    """Put a request to ChatGPT in the user's own account and bring back its answer."""
    with Tab(url) as tab:
        chatgpt_ready(tab)

        def send(p: Any) -> None:
            box = p.locator(_BOX).first
            box.click()
            box.fill(prompt)
            p.wait_for_timeout(500)
            button = p.locator('[data-testid="send-button"]')
            if button.count():
                button.first.click()
            else:
                box.press("Enter")

        tab.do(send)
        last, same, end = "", 0, time.monotonic() + wait
        while time.monotonic() < end:
            if stopped():
                raise NeedsUser("Stopped.")
            time.sleep(2)
            busy, texts = tab.do(
                lambda p: (
                    p.locator(_STOP).count(),
                    p.locator(_ANSWER).all_inner_texts(),
                )
            )
            now = texts[-1].strip() if texts else ""
            same = same + 1 if now and now == last and not busy else 0
            last = now
            if same >= 2:
                return now
        if len(last) > 400:
            return last
        raise NeedsUser(
            "ChatGPT didn't answer in time. It may be busy, or your limit is reached."
        )
