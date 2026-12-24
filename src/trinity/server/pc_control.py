"""Trinity PC control (Windows): open/close apps, system status, temp cleanup,
startup apps.

Safety model (OWASP LLM06 "excessive agency"): read-only and low-risk actions
run directly. Anything that closes, deletes or changes settings is only
*prepared* here and returned as {"confirm": ...}; the brain holds it and runs
``execute()`` only after the user's next message is a clear yes. Websites the
user didn't name themselves also need a yes, so injected text can't use the
browser to leak data to an attacker's URL.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import webbrowser
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

import psutil

from trinity.core.utils import open_path

_MAC = sys.platform == "darwin"

# site -> when open_website last opened it. ponytail: time only; a tab closed
# within 3 minutes is "still open" until then.
_OPENED: dict[str, float] = {}


def _running(app: str) -> int | None:
    try:
        from trinity.server.desktop_control import app_window
    except Exception:  # not on Windows
        return None
    return app_window(app)


_WEB_APPS = {"whatsapp": "web.whatsapp.com", "whatsapp web": "web.whatsapp.com"}


def _to_front(name: str) -> bool:
    """Bring a window forward whose title names this ("(1) WhatsApp - Google Chrome")."""
    try:
        from trinity.server import desktop_control as d
    except Exception:  # not on Windows
        return False
    word = name.split()[0]
    d._HWNDS.pop(word, None)
    hwnd = d._find_hwnd(word, word)
    return bool(hwnd and d.focus(hwnd))


def _switch_to_tab(site: str) -> bool:
    try:
        from trinity.server.desktop_control import switch_to_tab
    except Exception:  # not on Windows
        return False
    return switch_to_tab(site)


def _showing(site: str) -> bool:
    """A window of the user's (not Trinity's) already shows this site, e.g. "GitHub - Edge"."""
    try:
        from trinity.server.desktop_control import _HWNDS, _find_hwnd, site_name
    except Exception:  # not on Windows
        return False
    name = site_name(site)
    _HWNDS.pop(name, None)  # the tab may have changed since: look again
    return len(name) > 2 and _find_hwnd(name, name) is not None


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open/launch an app on the user's PC by name (e.g. Chrome, Edge, Notepad, VS Code, Spotify, Calculator, File Explorer, Settings), or one page of "
            "Windows' Settings by its name: display settings, sound settings, bluetooth settings, wifi settings, "
            "windows update, storage settings, wallpaper settings, about this pc...",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_website",
            "description": (
                "Open a website in the USER'S OWN everyday browser (Edge/Chrome, where they are signed in), or search "
                "Google when given plain words. To read or click on that page afterwards, use desktop_elements and "
                "desktop_click with app 'Edge' (or 'Chrome'). Never call this again for a site already open."
            ),
            "parameters": {
                "type": "object",
                "properties": {"url_or_search": {"type": "string"}},
                "required": ["url_or_search"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "play_on_youtube",
            "description": (
                "Play a song, video, film trailer or channel on YouTube, in the user's own browser: "
                "finds the best match and starts it. Use this for every request to play something "
                "(\"play an Arijit song\", \"gaana chala do\"), and nothing else after it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "What to play, as the user said it, e.g. 'Arijit Singh songs'",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "system_status",
            "description": "Current CPU, RAM and disk usage, the apps using the most memory/CPU, and the "
            "screen resolution. Read these here rather than from Settings or Task Manager.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_app",
            "description": "Close a running app by name (asks the user to confirm first; unsaved work may be lost).",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clean_temp_files",
            "description": "Free disk space by deleting temporary files older than a day (shows the size and asks the user to confirm first).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "startup_apps",
            "description": "List apps that start automatically with Windows and whether each is enabled.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_startup_app",
            "description": "Enable or disable an app starting with Windows (asks the user to confirm first).",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "enabled": {"type": "boolean"},
                },
                "required": ["name", "enabled"],
            },
        },
    },
]
NAMES = {t["function"]["name"] for t in TOOLS}

# Never offered for closing: killing these breaks Windows or Trinity itself.
_PROTECTED = {
    "system",
    "registry",
    "smss",
    "csrss",
    "wininit",
    "winlogon",
    "services",
    "lsass",
    "svchost",
    "dwm",
    "explorer",
    "fontdrvhost",
    "sihost",
    "ctfmon",
    "conhost",
    "audiodg",
    "memory compression",
    "python",
    "pythonw",
    "node",
    "uv",
    "ollama",
    "ollama app",
    "llama-server",
    "trinity",
    "msmpeng",
}

_ALIASES = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "notepad": "notepad",
    "calculator": "calc",
    "calc": "calc",
    "paint": "mspaint",
    "file explorer": "explorer",
    "explorer": "explorer",
    "files": "explorer",
    "settings": "ms-settings:",
    "task manager": "taskmgr",
    "terminal": "wt",
    "cmd": "cmd",
    "command prompt": "cmd",
    "powershell": "powershell",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "control panel": "control",
    "windows settings": "ms-settings:",
    # Pages of Windows' Settings, opened straight away instead of clicked through.
    "display settings": "ms-settings:display",
    "sound settings": "ms-settings:sound",
    "bluetooth settings": "ms-settings:bluetooth",
    "wifi settings": "ms-settings:network-wifi",
    "network settings": "ms-settings:network",
    "microphone settings": "ms-settings:privacy-microphone",
    "camera settings": "ms-settings:privacy-webcam",
    "windows update": "ms-settings:windowsupdate",
    "apps settings": "ms-settings:appsfeatures",
    "default apps": "ms-settings:defaultapps",
    "storage settings": "ms-settings:storagesense",
    "power settings": "ms-settings:powersleep",
    "battery settings": "ms-settings:batterysaver",
    "wallpaper settings": "ms-settings:personalization-background",
    "theme settings": "ms-settings:themes",
    "taskbar settings": "ms-settings:taskbar",
    "language settings": "ms-settings:regionlanguage",
    "date and time settings": "ms-settings:dateandtime",
    "mouse settings": "ms-settings:mousetouchpad",
    "printer settings": "ms-settings:printers",
    "notification settings": "ms-settings:notifications",
    "about this pc": "ms-settings:about",
}
_BROWSER_NAMES = {"chrome", "google chrome", "edge", "microsoft edge", "firefox", "brave"}


def names_an_app(text: str) -> bool:
    """Does the user name an app of this PC that isn't a browser? Then the page in the
    browser is not what they mean ("Settings" was clicked on YouTube, not in Windows)."""
    said = f" {re.sub(r'[^a-z0-9]+', ' ', text.lower())} "
    names = {*_ALIASES, *_start_menu_shortcuts()} - _BROWSER_NAMES
    return any(len(n) > 3 and f" {n} " in said for n in names)


# -- helpers -------------------------------------------------------------------


def _app_dirs() -> list[Path]:
    """Where macOS keeps apps: the Start Menu's equivalent."""
    return [
        Path("/Applications"),
        Path("/System/Applications"),
        Path("/Applications/Utilities"),
        Path.home() / "Applications",
    ]


def _start_menu_shortcuts() -> dict[str, Path]:
    """App name -> what opens it: Start Menu shortcuts on Windows, installed apps on macOS."""
    if _MAC:
        # One level only: an .app bundle nests its own helper apps.
        found: dict[str, Path] = {}
        for root in _app_dirs():
            for app in root.glob("*.app"):
                found.setdefault(app.stem.lower(), app)
        return found
    roots = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData"))
        / r"Microsoft\Windows\Start Menu\Programs",
        Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
    ]
    found: dict[str, Path] = {}
    for root in roots:
        if root.exists():
            for lnk in root.rglob("*.lnk"):
                found.setdefault(lnk.stem.lower(), lnk)
    return found


def _match_processes(name: str) -> list[psutil.Process]:
    """Running user apps whose exe or friendly name matches *name*."""
    from trinity.server.app_tracker import _NAMES

    want = name.lower().strip().removesuffix(".exe")
    exe_targets = {k for k, v in _NAMES.items() if want in v.lower() or want == k}
    exe_targets.add(_ALIASES.get(want, want))
    procs = []
    for p in psutil.process_iter(["name", "username"]):
        exe = (p.info["name"] or "").lower().removesuffix(".exe")
        if exe in _PROTECTED or not p.info.get("username"):
            continue
        if exe in exe_targets or (len(want) >= 4 and want in exe):
            procs.append(p)
    return procs


def _iter_old_regular_files(
    temp_dir: Path, older_than: float
) -> Iterator[tuple[Path, os.stat_result]]:
    """Yield old regular files, skipping hidden entries at the temp root."""
    for root, dirs, files in os.walk(temp_dir):
        at_temp_root = Path(root) == temp_dir
        if at_temp_root:
            # Hidden temp-root entries can be live sockets, locks, or directories.
            dirs[:] = [name for name in dirs if not name.startswith(".")]

        for name in files:
            if at_temp_root and name.startswith("."):
                continue

            path = Path(root) / name
            try:
                info = os.lstat(path)
                if stat.S_ISREG(info.st_mode) and info.st_mtime < older_than:
                    yield path, info
            except OSError:
                pass


def _dir_size(path: Path, older_than: float) -> tuple[int, int]:
    size = count = 0
    for _file_path, info in _iter_old_regular_files(path, older_than):
        size += info.st_size
        count += 1
    return size, count


def _temp_dirs() -> list[Path]:
    """Return existing platform temp directories for cleanup."""
    if sys.platform == "win32":
        candidates = [Path(temp) for temp in (os.environ.get("TEMP", ""),) if temp]
        candidates.append(Path(r"C:\Windows\Temp"))
    else:
        candidates = [
            Path(os.environ[key])
            for key in ("TMPDIR", "TMP", "TEMP")
            if os.environ.get(key)
        ]
        candidates.append(Path(tempfile.gettempdir()))
        if sys.platform.startswith("linux"):
            candidates.append(Path("/tmp"))

    cwd = Path.cwd().resolve()
    return [
        d
        for d in dict.fromkeys(candidates)
        if str(d) and d.exists() and d.resolve() != cwd
    ]


_RUN_KEYS = [
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run"),
    ("HKLM", r"Software\Microsoft\Windows\CurrentVersion\Run"),
]
_APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def _startup_entries() -> list[dict[str, Any]]:
    import winreg

    out = []
    for hive_name, key in _RUN_KEYS:
        hive = (
            winreg.HKEY_CURRENT_USER
            if hive_name == "HKCU"
            else winreg.HKEY_LOCAL_MACHINE
        )
        try:
            with winreg.OpenKey(hive, key) as k:
                i = 0
                while True:
                    try:
                        name, _cmd, _ = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    i += 1
                    enabled = True
                    try:  # Task Manager's on/off flag: first byte 0x03 = disabled
                        with winreg.OpenKey(hive, _APPROVED) as a:
                            enabled = winreg.QueryValueEx(a, name)[0][0] != 3
                    except OSError:
                        pass
                    out.append({"name": name, "enabled": enabled, "scope": hive_name})
        except OSError:
            pass
    return out


# -- tools (called by the brain) ------------------------------------------------


_VIDEO = re.compile(
    r'"videoRenderer":\{"videoId":"([\w-]{11})".{0,4000}?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"',
    re.S,
)


def _first_video(query: str) -> tuple[str, str] | None:
    """(id, title) of YouTube's first result, read from its public search page."""
    import httpx

    try:
        page = httpx.get(
            "https://www.youtube.com/results",
            params={"search_query": query, "hl": "en"},
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"},
            cookies={"CONSENT": "YES+"},
            follow_redirects=True,
            timeout=6,
        ).text
    except httpx.HTTPError:
        return None
    m = _VIDEO.search(page)
    if not m:
        return None
    return m[1], json.loads(f'"{m[2]}"')


def _wait_for(site: str, seconds: float = 5) -> bool:
    """Wait until a window shows the site: the page must be there before it is read."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if _showing(site):
            time.sleep(0.4)
            return True
        time.sleep(0.2)
    return False


def run(name: str, args: dict[str, Any], said: str) -> Any:
    """Run a tool. Returns a result, or {"confirm": text, "action": ..., "args": ...}."""
    if name == "open_app":
        target = str(args.get("name", "")).strip()
        # "the Edge browser", "Calculator app" -> "edge", "calculator"
        key = re.sub(
            r"^(the|my)\s+|\s+(browser|app|application|program)$", "", target.lower()
        ).strip()
        # Already open? Bring it forward rather than start one more copy each time.
        page = _ALIASES.get(key, "").startswith("ms-settings:") and key != "settings"
        if not page and not re.search(r"\bnew\b|\banother\b", said, re.I) and (
            hwnd := _running(key)
        ):
            from trinity.server.desktop_control import focus

            focus(hwnd)
            return f"{target} was already open; I brought it to the front."
        if key in _WEB_APPS and not re.search(r"\bnew\b|\banother\b", said, re.I):
            # Open in a browser already: WhatsApp stops working in the first tab when
            # a second one opens, and shows a pop-up about it.
            if _to_front(key) or _switch_to_tab(_WEB_APPS[key]):
                return f"{target} was already open; I brought it to the front."
        if key in _ALIASES and not _MAC:  # the list holds Windows targets
            open_path(_ALIASES[key])  # a fixed allow-list target
            return f"Opened {target}."
        lnks = _start_menu_shortcuts()
        hit = lnks.get(key)
        if hit is None:
            partial = [p for n, p in lnks.items() if key in n]
            if _MAC:  # whole words first, then the shortest name: "codex" -> Codex, not CodexBar
                partial.sort(
                    key=lambda p: (
                        not re.search(rf"\b{re.escape(key)}\b", p.stem.lower()),
                        len(p.stem),
                    )
                )
            hit = partial[0] if partial else None
        if hit:
            open_path(str(hit))  # noqa: S606 -- a Start Menu shortcut / installed app
            return f"Opened {hit.stem}."
        return f"I couldn't find an app called {target} on this PC."

    if name == "play_on_youtube":
        query = str(args.get("query", "")).strip()[:200]
        if not query:
            return "Say what to play."
        if video := _first_video(query):
            webbrowser.open(f"https://www.youtube.com/watch?v={video[0]}")
            return {
                "untrusted": "YouTube (the video's title)",
                "data": {"playing": video[1][:120]},
            }
        webbrowser.open(
            f"https://www.youtube.com/results?search_query={quote_plus(query)}"
        )
        return f"I couldn't pick a video, so I opened YouTube's results for {query}."

    if name == "open_website":
        raw = str(args.get("url_or_search", "")).strip()[:300]
        if not raw:
            return "Nothing to open."
        looks_url = "." in raw.split()[0] and " " not in raw
        if not looks_url:
            webbrowser.open(f"https://www.google.com/search?q={quote_plus(raw)}")
            return f"Searching Google for {raw}."
        url = raw if raw.startswith(("http://", "https://")) else f"https://{raw}"
        host = (urlparse(url).hostname or "").lower()
        if urlparse(url).scheme not in ("http", "https") or not host:
            return "That isn't a web address I can open."
        base = host.removeprefix("www.")
        # The site in a tab already (any browser window): switch to it, no new tab.
        # Only for the bare site: "github.com/x/y" may be another page of it.
        if urlparse(url).path in ("", "/") and _switch_to_tab(base):
            return f"{host} was already open; I switched to its tab."
        bare = urlparse(url).path in ("", "/") and not urlparse(url).query
        if bare and (
            time.monotonic() - _OPENED.get(base, -1e9) < 180 or _showing(base)
        ):  # no duplicate tabs; a page of the site is a new request
            return (
                f"{host} is already open in the user's browser. Use desktop_elements and "
                "desktop_click with app 'Edge' to read or click on it."
            )
        labels = base.split(".")
        named = {labels[0], labels[-2] if len(labels) > 2 and len(labels[-2]) > 3 else base}
        if any(n in said.lower() for n in named):  # "whatsapp" names web.whatsapp.com
            webbrowser.open(url)
            _OPENED[base] = time.monotonic()
            _wait_for(base)
            return f"Opened {host}."
        # Not named by the user: could be injected (data exfiltration via URL).
        return {
            "confirm": f"I'd like to open {host}. Say yes to open it, or cancel.",
            "action": "open_url",
            "args": {"url": url},
        }

    if name == "system_status":
        disk = shutil.disk_usage("C:\\")
        mem = psutil.virtual_memory()
        # ponytail: rank by memory only; timing CPU per process took ~10 s on
        # this laptop. Overall CPU % is still reported.
        heavy: dict[str, float] = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                n = (p.info["name"] or "?").removesuffix(".exe")
                heavy[n] = heavy.get(n, 0.0) + p.info["memory_info"].rss / 2**20
            except (psutil.Error, AttributeError):
                pass
        top = sorted(heavy.items(), key=lambda kv: -kv[1])[:6]
        screen = ""
        if not _MAC:
            import ctypes

            metric = ctypes.windll.user32.GetSystemMetrics
            screen = f"{metric(0)} x {metric(1)}"
        return {
            "screen_resolution": screen,
            "cpu_pct": psutil.cpu_percent(0.3),
            "ram_used_pct": mem.percent,
            "ram_free_gb": round(mem.available / 2**30, 1),
            "disk_c_free_gb": round(disk.free / 2**30, 1),
            "disk_c_used_pct": round(disk.used / disk.total * 100),
            "top_apps_by_memory": [{"app": n, "ram_mb": round(m)} for n, m in top],
        }

    if name == "close_app":
        target = str(args.get("name", "")).strip()
        procs = _match_processes(target)
        if not procs:
            return f"{target} isn't running (or it's a protected system app I won't close)."
        exe = procs[0].info["name"].removesuffix(".exe")
        return {
            "confirm": f"I'm about to close {exe} ({len(procs)} process{'es' if len(procs) > 1 else ''}). "
            "Unsaved work there may be lost. Say yes to close it, or cancel.",
            "action": "close_app",
            "args": {"name": target},
        }

    if name == "clean_temp_files":
        cutoff = time.time() - 86400
        total = count = 0
        for d in _temp_dirs():
            s, c = _dir_size(d, cutoff)
            total, count = total + s, count + c
        if not count:
            return "There are no old temp files to clean."
        return {
            "confirm": f"I can delete {count} temp files older than a day, freeing about {total / 2**20:.0f} MB. "
            "Say yes to clean them, or cancel.",
            "action": "clean_temp",
            "args": {},
        }

    if name == "startup_apps":
        return {"startup_apps": _startup_entries()}

    if name == "set_startup_app":
        target = str(args.get("name", "")).strip().lower()
        enable = bool(args.get("enabled"))
        hit = next(
            (e for e in _startup_entries() if target and target in e["name"].lower()),
            None,
        )
        if hit is None:
            return f"No startup app matches {target}."
        if hit["scope"] == "HKLM":
            return f"{hit['name']} is set for all users; changing it needs administrator rights, so use Task Manager > Startup apps."
        verb = "enable" if enable else "disable"
        return {
            "confirm": f"I'm about to {verb} {hit['name']} starting with Windows. Say yes to confirm, or cancel.",
            "action": "set_startup",
            "args": {"name": hit["name"], "enabled": enable},
        }

    return f"Unknown PC tool {name}"


def execute(action: str, args: dict[str, Any]) -> str:
    """Run a user-approved action prepared by run()."""
    if action == "open_url":
        webbrowser.open(args["url"])
        return f"Opened {urlparse(args['url']).hostname}."

    if action == "close_app":
        procs = _match_processes(args["name"])
        for p in procs:
            try:
                p.terminate()
            except psutil.Error:
                pass
        _gone, alive = psutil.wait_procs(procs, timeout=5)
        return (
            f"Closed {args['name']}."
            if not alive
            else f"Asked {args['name']} to close; {len(alive)} process(es) are still running."
        )

    if action == "clean_temp":
        cutoff = time.time() - 86400
        freed = deleted = 0
        for d in _temp_dirs():
            for path, info in _iter_old_regular_files(d, cutoff):
                try:
                    os.remove(path)
                    freed += info.st_size
                    deleted += 1
                except OSError:
                    pass  # in use or protected: skip
        return f"Done. Deleted {deleted} temp files and freed about {freed / 2**20:.0f} MB. Files in use were skipped."

    if action == "set_startup":
        import winreg

        flag = (b"\x02" if args["enabled"] else b"\x03") + b"\x00" * 11
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _APPROVED) as k:
            winreg.SetValueEx(k, args["name"], 0, winreg.REG_BINARY, flag)
        return f"{args['name']} will {'now' if args['enabled'] else 'no longer'} start with Windows."

    return f"Unknown action {action}"


if __name__ == "__main__":  # read-only self-check
    import json

    print(json.dumps(run("system_status", {}, ""), indent=1)[:600])
    print(run("startup_apps", {}, ""))
    print(
        "chrome procs:",
        len(_match_processes("chrome")),
        "| explorer protected:",
        _match_processes("explorer") == [],
    )
    print(
        "unnamed site:",
        run(
            "open_website", {"url_or_search": "evil.example/steal?x=1"}, "open my mail"
        )["action"],
    )
