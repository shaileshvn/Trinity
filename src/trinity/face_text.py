"""What the floating face types: which lines, and how far each has got. No drawing here."""

from __future__ import annotations

import time
from typing import Any

LINGER = 6.0  # the last words stay this long after the work is done
SPEED = 3  # letters a frame (70 ms): quick, but you see it being typed


class Typist:
    def __init__(self) -> None:
        self.seen: dict[int, int] = {}  # line number -> letters shown
        self.key = ""

    def frame(
        self, now: dict[str, Any], at: float | None = None
    ) -> dict[str, Any] | None:
        """{goal, lines: [(text so far, finished)]}, or None when there is nothing to say."""
        at = time.time() if at is None else at
        if now.get("asleep"):
            return None
        fresh = now.get("busy") or at - now.get("at", 0) < LINGER
        lines = (
            [(x["n"], x["text"]) for x in now.get("lines", [])][-3:] if fresh else []
        )
        goal = now.get("goal", "") if lines or (fresh and now.get("busy")) else ""
        if not lines and not goal:
            jobs = now.get("jobs", [])
            if not jobs:
                self.seen.clear()
                return None
            hi = now.get("hindi")
            goal = "बैकग्राउंड में" if hi else "In the background"
            # a job has no number of its own: a new text is a new line
            lines = [(hash(jobs[-1]), jobs[-1])]
        out = []
        for i, (n, text) in enumerate(lines):
            shown = self.seen.get(n, 0)
            if i == len(lines) - 1:
                shown = min(len(text), shown + SPEED)
            else:
                shown = len(text)
            self.seen[n] = shown
            out.append((text[:shown], shown == len(text)))
        self.seen = {n: self.seen[n] for n, _ in lines}
        return {"goal": goal, "lines": out}


def mood(state: str, hud: bool, now: dict[str, Any]) -> str:
    """How her face looks: the open window's state counts while that window listens."""
    if now.get("asleep"):
        return "asleep"
    if hud:
        state = {"speaking": "speaking", "thinking": "thinking"}.get(
            now.get("window", ""), "idle"
        )
    if now.get("busy") and state in ("idle", "follow"):
        return "thinking"
    return state
