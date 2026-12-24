"""Every AI key the user has given, and which one is asked now.

One key was all there was: when its free limit ran out, she stopped. Now any number of
keys can be saved, also for services that aren't in the list. The next one takes over by
itself when one is used up, refused or silent, and work that needs thinking goes to the
strongest that answers.

Kept in the keys file on this PC, as TRINITY_KEYS=<JSON>. Nothing here ever returns a key,
except to the function that sends the request.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

SETTING = "TRINITY_KEYS"
_LOCK = threading.RLock()
# id -> (not asked until, why): limits and refused keys, forgotten on a restart
_RESTING: dict[str, tuple[float, str]] = {}
_STATE: dict[str, Any] = {"raw": None, "keys": []}

# Stronger models to try for work that needs thinking, best first. Whether a key may use
# one differs per account, so they are tried, and one that fails rests for a while.
STRONG: dict[str, tuple[str, ...]] = {
    "gemini": ("gemini-3.1-pro-preview", "gemini-3.8-flash", "gemini-3.5-flash"),
    "openai": ("gpt-6", "gpt-6-terra"),
    "claude": ("claude-opus-5-6", "claude-sonnet-5-6"),
    "deepseek": ("deepseek-reasoner",),
    "glm": ("glm-5.3",),
    "nvidia": ("nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",),
    "openrouter": (),
}
_HARD = re.compile(
    r"\b(think (hard|deep\w*|carefully|step by step)|deep(ly)? (think|analy[sz]\w+|research|dive)|in (great )?detail|"
    r"detailed|analy[sz]e|analysis|compare|comparison|pros and cons|strategy|strategi\w+|business plan|plan (a|an|my|the)\b|"
    r"step[- ]by[- ]step|explain (why|how)|prove|derive|solve|calculate|debug|refactor|write (a |an |the |me )*"
    r"(code|program|function|script|essay|article|report|proposal|story)|best (model|ai)|higher model|smart(er|est) model|"
    r"use (your|the) (best|strong\w*|big\w*|smart\w*|higher|pro) (model|ai|brain))\b"
    r"|सोच ?कर|सोच ?समझ|ध्यान से|गहराई से|विस्तार से|डिटेल में|विश्लेषण|तुलना|रणनीति|प्लान बनाओ|योजना बनाओ|स्क्रिप्ट लिखो|"
    r"निबंध|कोड लिखो|समझाओ कि|बेस्ट मॉडल|बड़ा मॉडल|हायर मॉडल",
    re.I,
)


def needs_thinking(said: str) -> bool:
    """Work for the stronger model: the user asks for depth, or it is long and involved."""
    said = said or ""
    return bool(_HARD.search(said)) or len(said.split()) > 60


def _providers() -> dict[str, tuple[str, str, str]]:
    from trinity.server.trinity_brain import PROVIDERS

    return PROVIDERS


def _load() -> list[dict[str, Any]]:
    raw = os.environ.get(SETTING, "")
    with _LOCK:
        if raw != _STATE["raw"]:
            try:
                keys = json.loads(raw) if raw.strip() else []
            except ValueError:
                logger.warning("The saved AI keys can't be read; none are used")
                keys = []
            _STATE.update(
                raw=raw, keys=[k for k in keys if isinstance(k, dict) and k.get("key")]
            )
        return [dict(k) for k in _STATE["keys"]]


def _save(keys: list[dict[str, Any]]) -> None:
    from trinity import first_run

    raw = json.dumps(keys, ensure_ascii=True, separators=(",", ":")) if keys else ""
    first_run.write_keys({**first_run.read_keys(), SETTING: raw})
    if raw:
        os.environ[SETTING] = raw
    else:
        os.environ.pop(SETTING, None)


def _all() -> list[dict[str, Any]]:
    """Every key, the main AI's first: the saved list, and the one-per-service keys from
    before (so nothing has to be typed again)."""
    table = _providers()
    main = os.environ.get("TRINITY_PROVIDER", "").strip().lower()
    out = _load()
    have = {(k["provider"], k["key"]) for k in out}
    for name, (_url, key_name, _model) in table.items():
        key = os.environ.get(key_name, "").strip()
        if not key or (name, key) in have:
            continue
        entry = {"id": f"first-{name}", "provider": name, "key": key, "first": True}
        if name == "custom":  # the one service typed in before there was a list
            base = os.environ.get("TRINITY_API_BASE", "").strip()
            model = os.environ.get("TRINITY_BRAIN_MODEL", "").strip()
            if not base or not model:
                continue
            entry.update(base=base, model=model)
        out.append(entry)
    return sorted(out, key=lambda k: (k["provider"] != main, not k.get("first")))


def _base(entry: dict[str, Any]) -> str:
    main = os.environ.get("TRINITY_PROVIDER", "").strip().lower()
    proxy = os.environ.get("TRINITY_API_BASE", "").strip()
    if entry.get("first") and entry["provider"] == main and proxy:
        return proxy.rstrip("/")  # e.g. a proxy in front of that service
    known = _providers().get(entry["provider"], ("",))[0]
    return (entry.get("base") or known).rstrip("/")


def _usual(entry: dict[str, Any]) -> str:
    if entry.get("model"):
        return entry["model"]
    table = _providers()
    main = os.environ.get("TRINITY_PROVIDER", "").strip().lower()
    chosen = os.environ.get("TRINITY_BRAIN_MODEL", "").strip()
    if chosen and entry["provider"] == main:
        return chosen
    return table.get(entry["provider"], ("", "", ""))[2]


def rest(ident: str, seconds: float, why: str) -> None:
    with _LOCK:
        _RESTING[ident] = (time.time() + seconds, why)


def forget_rests() -> None:
    with _LOCK:
        _RESTING.clear()


def _resting(ident: str) -> str:
    until, why = _RESTING.get(ident, (0.0, ""))
    return why if time.time() < until else ""


def failed(route: dict[str, Any], exc: Exception) -> None:
    """Remember what a failure means, so the next request goes elsewhere at once."""
    import httpx

    status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else 0
    ident, model = route["id"], f"{route['id']}|{route['model']}"
    try:
        body = exc.response.text[:400].lower() if status else ""
    except Exception:  # noqa: BLE001 - a body that was never read
        body = ""
    if status in (401, 403) or (status == 400 and "api key" in body):
        rest(ident, 3600, "refused")
    elif (
        status == 402 or "insufficient" in body or "credit" in body or "billing" in body
    ):
        rest(ident, 3600, "no credit")
    elif status == 429:  # this model's limit; the key may still serve another
        rest(model, 600 if "day" in body or "quota" in body else 90, "limit reached")
    elif status in (400, 404):
        rest(model, 3600, "not on this key")
    else:  # overloaded, unreachable, silent
        rest(model, 45, "not answering")


def failed_request(headers: dict[str, str], model: str, exc: Exception) -> None:
    """The same, for a request made elsewhere (Pilot, looking, reports)."""
    key = headers.get("Authorization", "").removeprefix("Bearer ").strip()
    entry = next((e for e in _all() if key and e["key"] == key), None)
    if entry:
        failed({"id": entry["id"], "model": model}, exc)


def routes(hard: bool = False, see: bool = False) -> list[dict[str, Any]]:
    """Whom to ask, in order: [{id, url, headers, model, provider, strong}]. For *hard*
    work the strongest first, then the usual ones. Resting ones are left out, unless
    nothing else is left."""
    from trinity.server.trinity_brain import _BACKUPS

    seeing = {"gemini", "openai", "claude", "nvidia"}
    plain, strong = [], []
    for e in _all():
        if see and e["provider"] not in seeing and not e.get("sees"):
            continue
        base = _base(e)
        if not base:
            continue
        common = {
            "id": e["id"],
            "provider": e["provider"],
            "url": f"{base}/chat/completions",
            "headers": {"Authorization": f"Bearer {e['key']}"},
        }
        usual = _usual(e)
        names = [usual, _BACKUPS.get(usual, "")] if usual else []
        plain += [{**common, "model": m, "strong": False} for m in names if m]
        best = [e["strong"]] if e.get("strong") else STRONG.get(e["provider"], ())
        strong += [
            {**common, "model": m, "strong": True} for m in best if m and m not in names
        ]
    order = (strong + plain) if hard else plain
    awake = [
        r
        for r in order
        if not _resting(r["id"]) and not _resting(f"{r['id']}|{r['model']}")
    ]
    return (
        awake
        or [r for r in plain if _resting(r["id"]) not in ("refused", "no credit")][:2]
    )


def overview() -> list[dict[str, Any]]:
    """For the window: every key without the key, and how it is doing."""
    table, out = _providers(), []
    main = os.environ.get("TRINITY_PROVIDER", "").strip().lower()
    for e in _all():
        usual = _usual(e)
        why = _resting(e["id"]) or _resting(f"{e['id']}|{usual}")
        host = urlparse(_base(e)).hostname or ""
        out.append(
            {
                "id": e["id"],
                "provider": e["provider"],
                "name": e.get("name") or (host if e["provider"] == "custom" else ""),
                "ends": e["key"][-4:] if len(e["key"]) >= 16 else "",
                "model": usual,
                "strong": e.get("strong")
                or next(iter(STRONG.get(e["provider"], ())), ""),
                "main": e["provider"] == main,
                "state": why or "ready",
                "known": e["provider"] in table and e["provider"] != "custom",
            }
        )
    return out


def check(base: str, key: str, model: str) -> str:
    """ "" when the service answers with this key, else why not, for the user."""
    import httpx

    try:
        r = httpx.post(
            f"{base.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": "Say ok."}],
                "max_tokens": 200,
            },
            timeout=25,
        )
    except httpx.HTTPError:
        return "I couldn't reach that service. Check the address and your internet."
    if r.status_code in (401, 403) or (
        r.status_code == 400 and "api key" in r.text.lower()
    ):
        return "The service refused this key."
    if r.status_code == 404:
        return "The service doesn't know that model, or the address is wrong. It usually ends in /v1."
    if r.status_code == 429:
        return ""  # a good key that is used up for now: it takes over when it can
    if not r.is_success:
        return f"The service answered with an error ({r.status_code})."
    return ""


def add(
    provider: str,
    key: str,
    *,
    name: str = "",
    base: str = "",
    model: str = "",
    strong: str = "",
) -> str:
    """Save a key after trying it. ValueError says what is wrong, without the key."""
    table = _providers()
    provider, key = provider.strip().lower(), key.strip()
    if provider not in table:
        raise ValueError("Unknown AI service")
    if not re.fullmatch(r"[!-~]{8,400}", key):
        raise ValueError("That doesn't look like a key")
    entry: dict[str, Any] = {
        "id": uuid.uuid4().hex[:10],
        "provider": provider,
        "key": key,
    }
    if provider == "custom":
        u = urlparse(base.strip())
        here = u.hostname in ("localhost", "127.0.0.1", "::1")
        if (
            not u.hostname
            or not (u.scheme == "https" or (u.scheme == "http" and here))
            or u.username
        ):
            raise ValueError("The service's address must start with https://")
        if not re.fullmatch(r"[\w./:@-]{1,120}", model.strip()):
            raise ValueError("Type the model's name, as the service writes it")
        entry.update(
            base=base.strip().rstrip("/"),
            model=model.strip(),
            name=" ".join(name.split())[:40],
        )
    elif model.strip():
        if not re.fullmatch(r"[\w./:@-]{1,120}", model.strip()):
            raise ValueError("That isn't a model's name")
        entry["model"] = model.strip()
    if strong.strip():
        if not re.fullmatch(r"[\w./:@-]{1,120}", strong.strip()):
            raise ValueError("That isn't a model's name")
        entry["strong"] = strong.strip()
    with _LOCK:
        if any(k["key"] == key and k["provider"] == provider for k in _all()):
            raise ValueError("That key is already saved")
        if why := check(_base(entry), key, _usual(entry)):
            raise ValueError(why)
        _save([*_load(), entry])
    return entry["id"]


def remove(ident: str) -> None:
    from trinity import first_run

    with _LOCK:
        if ident.startswith("first-"):  # the one from before the list: its own setting
            key_name = _providers()[ident.removeprefix("first-")][1]
            first_run.write_keys({**first_run.read_keys(), key_name: ""})
            os.environ.pop(key_name, None)
        else:
            _save([k for k in _load() if k["id"] != ident])
        _RESTING.pop(ident, None)
