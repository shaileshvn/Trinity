"""Trinity desktop app: a tray icon that keeps Trinity running in the background
and always listening for "Trinity".

Run:  .venv\\Scripts\\pythonw.exe -m trinity.trinity_desktop
(the tray menu can also make it start with Windows).

Privacy by design:
- Microphone audio never leaves this PC. The wake word (openWakeWord) and
  speech-to-text (faster-whisper) both run locally. Only the sentence you say
  after "Trinity" is sent, as text, to the Trinity server on 127.0.0.1.
- After a reply Trinity listens for a follow-up for a few seconds only, so
  nearby conversation isn't transcribed and sent to the cloud.
- "Private voice" in the tray speaks with the offline Windows voice, so reply
  text isn't sent to Microsoft's online neural voice either.
- The mic pauses while the HUD page is listening (no double answers), and
  "Listening" in the tray turns it off completely.
"""

from __future__ import annotations

import collections
import ctypes
import json
import logging
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import httpx
import numpy as np

from trinity import audio_service, hindi, nap, voice_id
from trinity.core.paths import get_config_dir

ROOT = Path(__file__).resolve().parents[2]
HOME_DIR = get_config_dir()
KEYS = HOME_DIR / "cloud-keys.env"
SETTINGS = HOME_DIR / "desktop.json"
API = "http://127.0.0.1:8000"
HUD_PORT = 5173  # ensure_services moves API/HUD to free ports if other apps hold these
HUD = "http://localhost:5173/trinity"  # vite binds IPv6 localhost; 127.0.0.1 gives a network error
SR = 16000
CHUNK = 1280  # 80 ms, openWakeWord's frame size
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

log = logging.getLogger("trinity.desktop")

_DEFAULTS = {
    "listening": True,
    "private_voice": False,
    "mic": "",
    "voice": "",  # "" = Trinity voice
    "wake_threshold": 0.5,
    "follow_up_s": 8,
    "pause_s": 0.7,
}
# Hindi vowel signs aren't \w to Python, so \b fails after them: (?!\w) works for both.
_END = r"(?![\w\u0900-\u097f])"
_HALLUCINATION = re.compile(
    r"^\W*(thank you|thanks for watching|you|bye|\.+|okay)\W*$", re.I
)
_STOP = re.compile(
    r"^\W*(stop|wait|enough|quiet|shut up|cancel|ruko|bas|chup|रुको|बस|चुप|चुप रहो|रुक जाओ)"
    + _END
    + r"[\s.,!?।]*$",
    re.I,
)
# ponytail: speech-to-text spellings of "Trinity"; add more here if it misses you.
_TRINITY = hindi.WAKE
_WAKE_PREFIX = re.compile(
    r"^\W*((hey|hi|he|okay|ok|हे|अरे|सुनो)\b)?\W*" + _TRINITY + _END + r"[\s.,!?।:;-]*",
    re.I,
)
_WAKE_ANY = re.compile(
    r"(?<!\w)" + _TRINITY + _END, re.I
)  # detection: "Trinity" anywhere in the burst
_WAKING = re.compile(r"\b(wake|woke|waking)\b|\bup,? tr", re.I)
_STT_HINTS = "Wake up Trinity, Trinity, Telegram, Gmail, calendar, reminder, YouTube, Chrome, Notepad, WhatsApp."
_VIRTUAL = re.compile(
    r"virtual|oculus|vad|stereo mix|sound mapper|hands-free|cable|voicemeeter", re.I
)


# -- settings / environment --------------------------------------------------------


def load_settings() -> dict:
    try:
        s = {**_DEFAULTS, **json.loads(SETTINGS.read_text(encoding="utf-8"))}
        if s["voice"] == "en-GB-RyanNeural":  # the old Trinity voice -> Trinity's
            s["voice"] = ""
        return s
    except (OSError, ValueError):
        return dict(_DEFAULTS)


def save_settings(s: dict) -> None:
    SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")


def load_env() -> None:
    """Same environment as 'Start Trinity.cmd' (keys stay in memory, never logged)."""
    for k, v in {
        "OMNIROUTE_SERVER_HOST": "127.0.0.1",
        "TRINITY_NUM_CTX": "8192",
        "TRINITY_NUM_GPU": "999",
        "UV_NO_SYNC": "1",
        "PYTHONUTF8": "1",  # Hindi in the logs
    }.items():
        os.environ.setdefault(k, v)
    os.environ["PATH"] += os.pathsep + r"C:\Program Files\eSpeak NG"
    try:
        for line in KEYS.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ[k.strip()] = v.strip()
                elif k.strip() in audio_service.SETTINGS:  # emptied in the window
                    os.environ.pop(k.strip(), None)
    except OSError:
        log.warning("No key file at %s", KEYS)


def _changed_at(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _port_open(port: int) -> bool:
    # "localhost" resolves to both ::1 and 127.0.0.1, so this sees a server
    # bound to either family. Vite (the HUD) binds IPv6 localhost only, so a
    # 127.0.0.1-only check would wrongly report it down and open a dead URL.
    try:
        socket.create_connection(("localhost", port), 0.5).close()
        return True
    except OSError:
        return False


_CHILDREN: list[subprocess.Popen] = []


def _is_trinity(port: int) -> bool:
    try:
        return (
            "available"
            in httpx.get(f"http://127.0.0.1:{port}/v1/speech/health", timeout=2).json()
        )
    except (httpx.HTTPError, ValueError, TypeError):
        return False


def _is_hud(port: int) -> bool:
    try:
        return (
            "<title>Trinity</title>"
            in httpx.get(f"http://localhost:{port}/", timeout=2).text
        )
    except httpx.HTTPError:
        return False


def _pick_port(first: int, ours, env: str) -> int:
    """`first`, unless another app already holds it: then the next free port. `env` pins it."""
    if os.environ.get(env, "").isdigit():
        return int(os.environ[env])
    for port in range(first, first + 10):
        if not _port_open(port) or ours(port):
            return port
    return first


def _api_port() -> int:
    return _pick_port(8000, _is_trinity, "TRINITY_API_PORT")


def _uses_local_omniroute() -> bool:
    """False when OMNIROUTE_URL points elsewhere or TRINITY_PROVIDER skips OmniRoute."""
    if os.environ.get("TRINITY_PROVIDER"):
        return False
    url = urlparse(os.environ.get("OMNIROUTE_URL", "http://127.0.0.1:20128"))
    return url.hostname in ("127.0.0.1", "localhost", "::1") and url.port == 20128


def _stt_language() -> str:
    """A Whisper language code, or "auto": Hindi or English, whichever was spoken."""
    return os.environ.get("TRINITY_STT_LANGUAGE", "").strip().lower() or "auto"


_HINDI_LIKE = "hi ur ne mr pa gu sa sd bn as si ta te kn ml".split()


def louder(audio: np.ndarray) -> np.ndarray:
    """A quiet microphone brought up to a normal level (never down, never clipped)."""
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    return audio * min(0.7 / peak, 30.0) if 0.002 < peak < 0.7 else audio


def hindi_or_english(probs: list[tuple[str, float]]) -> str:
    """Whisper picks among ~100 languages and calls spoken Hindi Urdu (or Nepali,
    Marathi...) now and then. Only two are wanted here, so those count as Hindi."""
    p = dict(probs)
    hindi = sum(p.get(c, 0.0) for c in _HINDI_LIKE)
    return "hi" if hindi > p.get("en", 0.0) else "en"


class Hearing:
    """Speech-to-text on this PC. A small model tells Hindi from English in a moment,
    then a model trained on that language writes the words. TRINITY_DESKTOP_STT names
    one model to use for everything instead (e.g. medium: better, but slow on a CPU)."""

    HINDI = "collabora/faster-whisper-small-hindi"
    ENGLISH = "base"  # as right as small.en in tests, in 1.7 s instead of 4
    PICKER = "base"

    def __init__(self) -> None:
        one = os.environ.get("TRINITY_DESKTOP_STT", "").strip()
        lang = _stt_language()
        self.models: dict[str, object] = {}
        self.names = {
            "pick": one or self.PICKER,
            "hi": one or os.environ.get("TRINITY_HINDI_STT", "").strip() or self.HINDI,
            "en": one or self.ENGLISH,
        }
        needed = ("pick", "hi", "en") if lang == "auto" else (lang,)
        for part in needed:
            self._get(part)

    def _get(self, part: str):
        from faster_whisper import WhisperModel

        # A language with no model of its own (say "pt") uses the general one.
        name = self.names.get(part) or "small"
        if name not in self.models:
            self.models[name] = WhisperModel(name, device="cpu", compute_type="int8")
        return self.models[name]

    def detect_language(self, audio):
        return self._get("pick").detect_language(audio)

    def transcribe(self, audio, language: str, **kw):
        model = self._get(language)
        if language != "hi" or self.names["hi"] != self.HINDI:
            return model.transcribe(audio, language=language, **kw)
        # Hints make this one repeat itself, and it writes on after the speaker stops.
        # Those words get no time of their own, so the word times show where to cut.
        seconds = len(audio) / SR
        segs, info = model.transcribe(
            audio,
            language="hi",
            beam_size=2,
            temperature=[0.0],
            condition_on_previous_text=False,
            hotwords=kw.get("hotwords") or "ट्रिनिटी",
            word_timestamps=True,
            max_new_tokens=int(40 + 20 * seconds),
        )
        words = [w for s in segs for w in (s.words or [])]
        text = " ".join(w.word.strip() for w in spoken_words(words))
        return [SimpleNamespace(text=text)], info


def spoken_words(words: list) -> list:
    """The words that were really said: all but the last run of words that take no time,
    and the doubtful or repeated ones that lead into it."""
    end = len(words)
    while end and words[end - 1].end - words[end - 1].start < 0.03:
        end -= 1
    if end < len(words):
        while end > 1 and (
            words[end - 1].probability < 0.6
            or (hindi.WAKE_RE.match(words[end - 1].word.strip()))
        ):
            end -= 1
        words = words[:end]
    return [w for w in words if "\ufffd" not in w.word and w.word.strip() != "।"]


def transcribe(stt, audio: np.ndarray, private: bool = False) -> str:
    """The words as spoken: Hindi in Devanagari, English in Latin letters."""
    lang = _stt_language()
    service = "" if private else audio_service.hears()
    if service == "nvidia" and lang == "auto":
        # It writes Hindi in English letters: that is heard here instead.
        lang = hindi_or_english(stt.detect_language(audio)[2])
    if service and not (service == "nvidia" and lang == "hi"):
        try:
            return audio_service.hear(audio, "" if lang == "auto" else lang)
        except audio_service.ServiceError as exc:
            log.warning("%s; hearing on this PC instead", exc)
    if lang == "auto":
        lang = hindi_or_english(stt.detect_language(audio)[2])
    # temperature: one retry at most, or an unclear sentence takes over 20 s.
    segs, _ = stt.transcribe(
        audio,
        language=lang,
        beam_size=1,
        temperature=[0.0, 0.4],
        vad_filter=True,
        condition_on_previous_text=False,
        initial_prompt=_STT_HINTS if lang == "en" else None,
        hotwords=os.environ.get("TRINITY_STT_HOTWORDS", "").strip() or None,
    )
    return " ".join(seg.text.strip() for seg in segs).strip()


def _omniroute_cmd() -> str | None:
    """OmniRoute's launcher (npm's global install), or None when it isn't installed."""
    appdata = os.environ.get("APPDATA")
    if appdata and (npm := Path(appdata) / "npm" / "omniroute.cmd").exists():
        return str(npm)
    return shutil.which("omniroute")


def _spawn(what: str, cmd: list[str], out, cwd: Path) -> subprocess.Popen | None:  # noqa: ANN001
    """Start a hidden background service. A failure is logged and returns None: one
    service that can't start must not stop the others (or the tray) from coming up."""
    try:
        proc = subprocess.Popen(
            cmd,  # nosemgrep
            cwd=cwd,
            stdout=out,
            stderr=out,
            creationflags=NOWIN,
        )
    except OSError as e:
        log.error("Could not start %s (%s): %s", what, cmd[0], e)
        return None
    _CHILDREN.append(proc)
    return proc


def ensure_services() -> list[str]:
    """Start OmniRoute and the Trinity server (hidden) unless already running.

    Never raises for a service that can't start. Each one is logged and returned as a
    short, plain problem, so the app still comes up (on the local model if need be)
    and can say what is wrong."""
    global API, HUD, HUD_PORT
    problems: list[str] = []
    out = open(HOME_DIR / "desktop-services.log", "ab")  # noqa: SIM115 -- lives as long as the children
    want_omni = _uses_local_omniroute() and not _port_open(20128)
    if want_omni:
        omni = _omniroute_cmd()
        if omni is None:
            log.warning(
                "OmniRoute isn't installed and no TRINITY_PROVIDER is set, so Trinity "
                "answers from the local model only. Run 'Start Trinity.cmd --setup' "
                "to pick a cloud provider, or install OmniRoute "
                "(npm install -g omniroute)."
            )
            problems.append("No cloud brain set up: answering from the local model")
            want_omni = False
        else:
            log.info("Starting OmniRoute")
            if _spawn("OmniRoute", [omni, "--no-open"], out, Path.home()) is None:
                problems.append(
                    "OmniRoute didn't start: answering from the local model"
                )
                want_omni = False
    port = _api_port()
    API = f"http://127.0.0.1:{port}"
    HUD_PORT = _pick_port(5173, _is_hud, "TRINITY_HUD_PORT")
    HUD = f"http://localhost:{HUD_PORT}/trinity"
    if (port, HUD_PORT) != (8000, 5173):
        log.info(
            "Default ports are used by another app; Trinity uses API %d, HUD %d",
            port,
            HUD_PORT,
        )
    # The server runs straight from Trinity's own Python: `trinity gui` would start it
    # through `uv`, which isn't installed everywhere ("uv is required"), so the HUD
    # alone goes through `trinity gui --no-server`.
    server = None
    if not _port_open(port):
        log.info("Starting Trinity server")
        server = _spawn(
            "the Trinity server",
            [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "trinity.cli"]
            + ["serve", "--port", str(port)],
            out,
            ROOT,
        )
        if server is None:
            problems.append("The Trinity server didn't start")
            return problems
    if not _is_hud(HUD_PORT):
        log.info("Starting Trinity HUD")
        hud_cmd = [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "trinity.cli"]
        hud_cmd += ["gui", "--no-browser", "--no-server", "--api-port", str(port)]
        hud_cmd += ["--frontend-port", str(HUD_PORT)]
        if _spawn("the Trinity HUD", hud_cmd, out, ROOT) is None:
            problems.append("The Trinity window (HUD) didn't start")
    for _ in range(180):
        if server is not None and server.poll() is not None:
            log.error(
                "The Trinity server stopped while starting (exit code %s); "
                "its output is in desktop-services.log",
                server.returncode,
            )
            problems.append("The Trinity server stopped while starting")
            return problems
        if (not want_omni or _port_open(20128)) and _port_open(port):
            return problems
        time.sleep(1)
    log.warning("Services did not come up in time")
    if not _port_open(port):
        problems.append("The Trinity server didn't come up within 3 minutes")
    else:
        problems.append("OmniRoute didn't come up within 3 minutes")
    return problems


def stop_server() -> None:
    """Stop Trinity's own server on its port (to load new code), whoever started it."""
    import psutil

    port = int(API.rsplit(":", 1)[1])
    for c in psutil.net_connections("tcp"):
        if c.laddr and c.laddr.port == port and c.status == "LISTEN" and c.pid:
            try:
                proc = psutil.Process(c.pid)
                if "trinity.cli" in " ".join(proc.cmdline()):  # never another app's
                    for parent in proc.parents():  # the venv launcher above it
                        if "trinity.cli" in " ".join(parent.cmdline()):
                            parent.terminate()
                    for child in proc.children(recursive=True):  # e.g. a self-dev agent
                        child.terminate()
                    proc.terminate()
            except psutil.Error:
                pass


def stop_services() -> None:
    import psutil

    for p in _CHILDREN:
        try:
            for c in psutil.Process(p.pid).children(recursive=True):
                c.terminate()
            p.terminate()
        except psutil.Error:
            pass


def set_autostart(on: bool) -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            exe = ROOT / ".venv" / "Scripts" / "pythonw.exe"
            winreg.SetValueEx(
                k, "Trinity", 0, winreg.REG_SZ, f'"{exe}" -m trinity.trinity_desktop --asleep'
            )
        else:
            try:
                winreg.DeleteValue(k, "Trinity")
            except FileNotFoundError:
                pass


def autostart_on() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "Trinity")
            return True
    except OSError:
        return False


# -- presence ------------------------------------------------------------------------------


def report_state(state: str) -> None:
    """Tell the API our voice state, so the humanoid look in the Trinity window follows it."""

    def post():
        try:
            httpx.post(f"{API}/v1/trinity/presence", json={"state": state}, timeout=2)
        except Exception:
            pass

    threading.Thread(target=post, daemon=True).start()


LISTENING = "जी, बोलिए।"  # kept ready by trinity_voice, so it comes at once


def owner_voice(audio: np.ndarray) -> bool:
    """Ask the server whether the owner said this. Unlike the local voice_id check,
    it refuses a clip too short to judge while a send or PC action waits for a yes (#81)."""
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    try:
        r = httpx.post(
            f"{API}/v1/trinity/voice/check",
            params={"rate": SR, "conv": "desktop"},
            content=pcm,
            headers={"Content-Type": "application/octet-stream"},
            timeout=5,
        )
        r.raise_for_status()
        return r.json().get("owner") is not False
    except Exception as exc:
        log.warning("Voice check failed, checking locally: %s", exc)
        return voice_id.is_owner(audio)


# -- voice out ------------------------------------------------------------------------

# PortAudio is reset after a mic error; playback must not run while that happens.
AUDIO_LOCK = threading.Lock()


def _words(text: str) -> list[str]:
    # Hindi too, or Trinity would answer her own Hindi voice.
    return [
        w for w in re.findall(r"[a-z0-9'\u0900-\u097f]+", text.lower()) if len(w) > 2
    ]


def is_echo(heard: str, said: list[str]) -> bool:
    """Most of what was heard is words Trinity just spoke."""
    words, spoken = _words(heard), set(_words(" ".join(said)))
    return len(words) >= 2 and sum(w in spoken for w in words) >= 0.7 * len(words)


def is_barge_in(heard: str, said: list[str]) -> bool:
    """The user talking over Trinity: 3+ real words, under 30% of them its own. Whisper
    invents words from short noise ("I'm sorry, I'm sorry"), so two isn't enough."""
    words, spoken = _words(heard), set(_words(" ".join(said)))
    return len(words) >= 3 and sum(w in spoken for w in words) < 0.3 * len(words)


class Mouth:
    """Speaks sentences in order on its own thread; stop() cuts it off at once."""

    def __init__(self, settings: dict):
        self.s = settings
        self.q: queue.Queue[tuple[int, str]] = queue.Queue()
        # Sentences are synthesized one ahead of playback, so there's no gap between them.
        self.ready: queue.Queue[tuple[int, str, object]] = queue.Queue()
        self.gen = 0
        self.busy = False
        self.last_spoke = 0.0
        self.said: collections.deque = collections.deque(maxlen=8)  # (time, sentence)
        self._sapi = None
        from trinity import trinity_voice

        trinity_voice.warm()  # so the first reply isn't held up by scipy's import
        trinity_voice.keep_ready()
        threading.Thread(target=self._synth, daemon=True, name="trinity-voice").start()
        threading.Thread(target=self._loop, daemon=True, name="trinity-mouth").start()

    def say(self, text: str) -> None:
        # A letter or digit in any script: Russian or Hindi replies were dropped (#160).
        if re.search(r"[^\W_]", text):
            self.q.put((self.gen, text))

    def stop(self) -> None:
        import sounddevice as sd

        self.gen += 1
        sd.stop()
        if self._sapi is not None:
            try:
                self._sapi.Speak("", 3)  # SVSFlagsAsync | SVSFPurgeBeforeSpeak
            except Exception:
                pass

    def echo(self, heard: str) -> bool:
        """True when the mic only caught Trinity's own recent words (the desktop mic has no echo cancelling)."""
        return is_echo(heard, [t for at, t in self.said if time.time() - at < 20])

    @property
    def speaking(self) -> bool:
        return self.busy or not self.q.empty() or not self.ready.empty()

    def _edge(self, text: str) -> np.ndarray | None:
        from trinity import trinity_voice

        return trinity_voice.synth(text, self.s.get("voice") or None)

    def _local(self, text: str, gen: int) -> None:
        import comtypes.client

        if self._sapi is None:
            self._sapi = comtypes.client.CreateObject("SAPI.SpVoice")
        self._sapi.Speak(text, 1)  # async
        while gen == self.gen and not self._sapi.WaitUntilDone(100):
            pass

    def _synth(self) -> None:
        while True:
            gen, text = self.q.get()
            if gen != self.gen:
                continue
            audio = None
            if not self.s["private_voice"]:
                try:
                    audio = self._edge(text)
                except Exception as exc:
                    log.warning(
                        "Online voice failed (%s); using the offline voice",
                        type(exc).__name__,
                    )
            self.ready.put((gen, text, audio))

    def _loop(self) -> None:
        import comtypes
        import sounddevice as sd

        comtypes.CoInitialize()
        while True:
            gen, text, audio = self.ready.get()
            if gen != self.gen:
                continue
            self.busy = True
            self.said.append((time.time(), text))
            try:
                if gen == self.gen:
                    if audio is not None:
                        with AUDIO_LOCK:
                            sd.play(*audio)
                            sd.wait()
                    else:
                        self._local(text, gen)
            except Exception:
                log.warning("Speaking failed", exc_info=True)
            finally:
                self.busy = False
                self.last_spoke = time.time()


# -- brain --------------------------------------------------------------------------------


def _persona(text: str) -> str:
    from trinity.engine.openai_compat_engines import OmniRouteEngine

    text = re.sub(r"[*_#`]+", "", OmniRouteEngine._persona(text))  # never "star star"
    creator = os.environ.get("TRINITY_CREATOR", "").strip()
    if creator:  # swapped in on this PC only, right before speaking
        text = re.sub(
            r"\bcreated by (my|your) creator\b",
            f"created by {creator}",
            text,
            flags=re.I,
        )
    return text


class Brain:
    SYSTEM = (
        "You are Trinity, the user's personal AI assistant, created by your creator. Address the user as 'sir'. "
        "Your manner is calm, confident, precise and a little dramatic, but always loyal and helpful to the user. "
        "You are speaking out loud: answer in one to three short sentences, no lists or markdown. "
        "Reply in the language of the user's last message: to Hindi or Hinglish, in simple spoken Hindi "
        "written in Devanagari (keep English tech words in Latin letters), never Hindi in Latin letters. "
        "You are female: in Hindi say करती हूँ, कर दूँगी, not करता हूँ."
    )

    def __init__(self, mouth: Mouth):
        self.mouth = mouth
        self.history: list[dict] = []

    @classmethod
    def system_prompt(cls) -> str:
        reply_language = os.environ.get("TRINITY_REPLY_LANGUAGE", "").strip()
        if not reply_language:
            return cls.SYSTEM
        return f"{cls.SYSTEM} Always reply in {reply_language}, whatever language the request is in."

    def ask(self, text: str, on_text=None) -> str:
        self.history.append({"role": "user", "content": text})
        messages = [
            {"role": "system", "content": self.system_prompt()},
            {"role": "user", "content": "Who are you, and are you made by NVIDIA?"},
            {
                "role": "assistant",
                "content": "I am Trinity, sir, an Artificial Intelligence created by your creator.",
            },
            *self.history[-12:],
        ]
        gen = self.mouth.gen
        full = pending = ""
        try:
            with httpx.stream(
                "POST",
                f"{API}/v1/trinity/reply/stream",
                timeout=180,
                json={
                    "conversation_id": "desktop",
                    "messages": messages,
                    "spoken": True,
                },
            ) as r:
                r.raise_for_status()
                for delta in r.iter_text():
                    if gen != self.mouth.gen:  # interrupted
                        break
                    full += delta
                    pending += delta
                    while m := re.match(r"^([\s\S]*?[.!?…।])(\s+)", pending):
                        self.mouth.say(_persona(m.group(1)))
                        pending = pending[m.end() :]
        except Exception as exc:
            log.warning("Brain request failed: %s", exc)
            full = full or "Sorry sir, I can't reach my brain right now."
            pending = pending or full
        if gen == self.mouth.gen:
            self.mouth.say(_persona(pending))
        if not full.strip():  # typed for the user, or ignored: not part of the talk
            self.history.pop()
            return full
        # History goes back to the cloud, so it keeps "my creator" (no name).
        self.history.append({"role": "assistant", "content": full.strip()})
        return full


# -- ears ------------------------------------------------------------------------------------


def pick_mic(wanted: str) -> int | None:
    import sounddevice as sd

    mme = next(i for i, h in enumerate(sd.query_hostapis()) if h["name"] == "MME")
    mics = [
        (i, d["name"])
        for i, d in enumerate(sd.query_devices())
        if d["max_input_channels"] > 0 and d["hostapi"] == mme
    ]
    if wanted:
        hit = next((i for i, n in mics if wanted.lower() in n.lower()), None)
        if hit is not None:
            return hit
    default = sd.default.device[0]
    if (
        default is not None
        and default >= 0
        and not _VIRTUAL.search(sd.query_devices(default)["name"])
    ):
        return default
    return next((i for i, n in mics if not _VIRTUAL.search(n)), None)


def list_mics() -> list[str]:
    import sounddevice as sd

    mme = next(i for i, h in enumerate(sd.query_hostapis()) if h["name"] == "MME")
    return [
        d["name"]
        for d in sd.query_devices()
        if d["max_input_channels"] > 0
        and d["hostapi"] == mme
        and not _VIRTUAL.search(d["name"])
    ]


# "Learn my voice" opens the voice setup in the window (recording there, never by ear:
# by ear it learned Trinity's own prompts). The server answers it and "forget my voice".
_LEARN = re.compile(r"\b(learn|train on|record|set up|remember) my voice\b", re.I)


class Ears:
    def __init__(self, app: TrinityApp):
        self.app = app
        self.restart = threading.Event()
        # Typing mode: sentences wait here to be written down, so the microphone keeps
        # listening meanwhile and no word is lost.
        self.jobs: queue.Queue[np.ndarray] = queue.Queue()

    def _typist(self, stt) -> None:
        while True:
            audio = self.jobs.get()
            try:
                self._understand(stt, audio, wake_word=False, typing=True)
            except Exception:
                log.warning("Typing a sentence failed", exc_info=True)

    def _models(self):
        from faster_whisper import WhisperModel

        # No ready-made offline "Trinity" detector exists, so a tiny Whisper model checks the
        # first moment of every burst of speech, then a bigger one that knows Hindi hears the rest.
        wake = WhisperModel("tiny.en", device="cpu", compute_type="int8", cpu_threads=2)
        return wake, Hearing()

    @staticmethod
    def burst_text(wake, audio: np.ndarray) -> str:
        segs, _ = wake.transcribe(
            audio,
            language="en",
            beam_size=1,
            hotwords="Trinity",
            without_timestamps=True,
        )
        heard = " ".join(seg.text for seg in segs)
        log.info("Burst: %r", heard.strip()[:80])
        return heard

    def run(self) -> None:
        import sounddevice as sd

        wake, stt = self._models()
        log.info("Ears ready")
        threading.Thread(
            target=self._typist, args=(stt,), daemon=True, name="trinity-typist"
        ).start()
        voice_id.ensure_model()  # first start: fetch it now, for the voice setup
        while True:
            self.restart.clear()
            dev = pick_mic(self.app.s["mic"])
            try:
                with sd.InputStream(
                    samplerate=SR,
                    channels=1,
                    dtype="int16",
                    blocksize=CHUNK,
                    device=dev,
                ) as stream:
                    log.info(
                        "Listening on %s",
                        sd.query_devices(dev)["name"]
                        if dev is not None
                        else "default mic",
                    )
                    self._loop(stream, wake, stt)
            except Exception:
                log.warning("Microphone error; retrying in 5 s", exc_info=True)
                self.app.set_state("error")
                time.sleep(5)
                # A dead stream (device reset, sleep, a mic unplugged) leaves PortAudio in a bad
                # state; reopening on top of it can corrupt memory and kill the app. Start it fresh.
                try:
                    with AUDIO_LOCK:
                        sd._terminate()
                        sd._initialize()
                except Exception:
                    log.warning("Audio reset failed", exc_info=True)

    def _loop(self, stream, wake, stt) -> None:
        s = self.app.s
        mouth = self.app.mouth
        noise = 300.0
        # The 0.4 s before the trigger: the soft start of "Ul-tron" is under the
        # loudness bar, and Whisper hears nothing without it.
        pre: collections.deque = collections.deque(maxlen=5)
        while not self.restart.is_set():
            chunk = stream.read(CHUNK)[0][:, 0]
            if not s["listening"] or self.app.hud_listening:
                self.app.set_state("paused")
                continue
            level = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
            asleep = bool(self.app.now.get("asleep"))
            follow = not asleep and not mouth.speaking and (
                self.app.typing
                or (
                    time.time() - mouth.last_spoke < s["follow_up_s"]
                    and self.app.conversing
                )
            )
            # While Trinity talks (and for the room's echo just after) its own voice reaches the
            # mic, so only a much louder voice counts.
            echoing = mouth.speaking or time.time() - mouth.last_spoke < 0.6
            # 500 suits a loud microphone; a quiet one never reached it mid-sentence.
            loud = level > max(noise * (6 if echoing else 4), 500 if echoing else 160)
            if follow and loud:
                self.app.set_state("hearing")
                self._hear(stream, stt, [*pre, chunk], noise, wake_word=False)
                pre.clear()
            elif loud:
                frames, quiet, peak = [chunk], 0, level
                # Up to 1.6 s, or until 0.48 s of silence. Staying in needs a lower bar than
                # getting in: a quiet laptop mic dips below the trigger level mid-word.
                while len(frames) < 20 and quiet < 6:
                    c = stream.read(CHUNK)[0][:, 0]
                    frames.append(c)
                    lv = float(np.sqrt(np.mean(c.astype(np.float32) ** 2)))
                    peak = max(peak, lv)
                    quiet = quiet + 1 if lv < max(noise * 1.8, 90) else 0
                audio = np.concatenate([*pre, *frames]).astype(np.float32) / 32768.0
                audio = np.concatenate(
                    [audio, np.zeros(SR // 4, np.float32)]
                )  # Whisper mishears clipped endings
                log.info(
                    "Wake burst %.2fs, peak %.0f, noise %.0f",
                    len(audio) / SR,
                    peak,
                    noise,
                )
                frames = [*pre, *frames]
                pre.clear()
                heard = self.burst_text(wake, louder(audio))
                if asleep:  # only "wake up Trinity" counts: the bigger model makes sure
                    if _WAKE_ANY.search(heard) or _WAKING.search(heard):
                        self._hear(stream, stt, frames, noise, wake_word=False)
                elif _WAKE_ANY.search(heard) and voice_id.is_owner(audio):
                    mouth.stop()
                    self.app.set_state("hearing")
                    self._hear(stream, stt, frames, noise, wake_word=True)
                elif (
                    mouth.speaking
                    and is_barge_in(
                        heard, [t for at, t in mouth.said if time.time() - at < 20]
                    )
                    and voice_id.is_owner(audio)
                ):
                    # You talked over Trinity: stop and listen, no wake word needed.
                    log.info("Barge-in")
                    mouth.stop()
                    self.app.set_state("hearing")
                    self._hear(stream, stt, frames, noise, wake_word=False)
            else:
                pre.append(chunk)
                noise = noise * 0.98 + level * 0.02 if not mouth.speaking else noise
                self.app.set_state(
                    "speaking" if mouth.speaking else "asleep" if asleep else "follow" if follow else "idle"
                )

    def _hear(self, stream, stt, frames, noise, wake_word: bool) -> None:
        s = self.app.s
        start = last_voice = time.time()
        voiced = bool(frames)
        while time.time() - start < 20:
            chunk = stream.read(CHUNK)[0][:, 0]
            frames.append(chunk)
            if float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2))) > max(
                noise * 2.5, 120
            ):
                last_voice, voiced = time.time(), True
            if voiced and time.time() - last_voice > s["pause_s"]:
                break
            if not voiced and time.time() - start > 5:
                self.app.set_state("idle")
                if wake_word:
                    self.app.mouth.say(LISTENING)
                    self.app.conversing = True
                return
        audio = np.concatenate(frames).astype(np.float32) / 32768.0
        if self.app.typing:
            self.jobs.put(audio)
            return
        self.app.set_state("thinking")
        self._understand(stt, audio, wake_word)

    def _understand(
        self, stt, audio: np.ndarray, wake_word: bool, typing: bool = False
    ) -> None:
        started = time.time()
        text = transcribe(stt, louder(audio), private=self.app.s["private_voice"])
        log.info("Written down in %.1f s", time.time() - started)
        kind, _more = nap.heard(text)
        if self.app.now.get("asleep") and kind != "wake":
            self.app.set_state("asleep")
            return  # not even written in the log: she is asleep
        if kind and owner_voice(audio):
            log.info("Heard: %s", kind)
            self.app.conversing = kind == "wake"
            threading.Thread(target=self.app.brain.ask, args=(text,), daemon=True).start()
            return
        text = _WAKE_PREFIX.sub("", text).strip()
        # What is dictated can be private: only its length goes in the log.
        log.info("Heard: %s", f"({len(text)} letters to type)" if typing else text[:200])
        if typing:  # word for word: "okay" and "stop" are for the server to judge
            if re.search(r"[^\W_]", text) and owner_voice(audio):
                self.app.brain.ask(text)
            return
        if not text or _HALLUCINATION.match(text):
            if wake_word:
                self.app.mouth.say(LISTENING)
                self.app.conversing = True
            return
        if not owner_voice(audio):
            log.info("Ignored: not the owner's voice")
            return
        if _LEARN.search(text):
            open_hud()
        if self.app.mouth.echo(text):
            log.info("Ignored: Trinity's own voice")
            return
        if _STOP.match(text):
            self.app.mouth.stop()
            self.app.conversing = False
            return
        self.app.conversing = True
        threading.Thread(target=self.app.brain.ask, args=(text,), daemon=True).start()


# -- HUD window + floating widget ------------------------------------------------------------------

EDGE = next(
    (
        p
        for p in (
            Path(os.environ.get("ProgramFiles(x86)", ""))
            / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", ""))
            / "Microsoft/Edge/Application/msedge.exe",
        )
        if p.is_file()
    ),
    None,
)


def _hud_window() -> int:
    """The open HUD app window (Edge, titled just "Trinity"), or 0."""
    from ctypes import wintypes

    user32, found = ctypes.windll.user32, []

    def check(hwnd, _):
        title, cls = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(hwnd, title, 64)
        user32.GetClassNameW(hwnd, cls, 64)
        if title.value == "Trinity" and cls.value == "Chrome_WidgetWin_1":
            found.append(hwnd)
        return True

    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(check)
    user32.EnumWindows(proc, 0)
    return found[0] if found else 0


_HUD_LAUNCH_LOCK = threading.Lock()


def _focus_hud() -> bool:
    """Bring an existing HUD window to the front, returning True if one was found."""
    hwnd = _hud_window()
    if not hwnd:
        return False
    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    # Windows only lets a background app raise a window right after a key press.
    user32.keybd_event(0x12, 0, 0, 0)  # Alt down
    user32.keybd_event(0x12, 0, 2, 0)  # Alt up
    user32.SetForegroundWindow(hwnd)
    return True


def _acquire_hud_launch_guard() -> int | None:
    """Acquire an in-process lock and Windows named mutex so only one HUD launch runs at once."""
    if not _HUD_LAUNCH_LOCK.acquire(blocking=False):
        return None
    if sys.platform != "win32":
        return 0
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = k32.CreateMutexW(None, False, "Local\\TrinityHudOpening")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        if handle:
            k32.CloseHandle(handle)
        _HUD_LAUNCH_LOCK.release()
        return None
    return handle


def _release_hud_launch_guard(handle: int) -> None:
    try:
        if sys.platform == "win32" and handle:
            ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle(handle)
    finally:
        _HUD_LAUNCH_LOCK.release()


def open_hud() -> None:
    """Open the HUD in its own app window (no tabs, no address bar) once the web server
    is up, or bring the one already open to the front."""
    if _focus_hud():
        return
    guard = _acquire_hud_launch_guard()
    if guard is None:
        return

    def go():
        try:
            # Wait for Trinity's own HUD. Another app (e.g. a different vite site) may hold
            # the default port, so check the page itself, not just that the port is open.
            url = HUD
            for _ in range(120):
                env = os.environ.get("TRINITY_HUD_PORT", "")
                ports = [int(env)] if env.isdigit() else range(5173, 5183)
                port = next((p for p in ports if _is_hud(p)), None)
                if port:
                    url = f"http://localhost:{port}/trinity?app=1"  # app=1: the page can float
                    break
                time.sleep(1)
            if _focus_hud():
                return
            if EDGE:  # fixed exe paths, arg lists, no shell (semgrep false positive)
                subprocess.Popen(
                    [str(EDGE), f"--app={url}", "--window-size=1280,820"],  # nosemgrep
                    creationflags=NOWIN,
                )
            else:
                webbrowser.open(url)
            # Keep the guard briefly until Edge creates its window so rapid clicks don't duplicate it.
            for _ in range(20):
                if _hud_window():
                    break
                time.sleep(0.25)
        finally:
            _release_hud_launch_guard(guard)

    try:
        threading.Thread(target=go, daemon=True, name="trinity-open-hud").start()
    except BaseException:
        _release_hud_launch_guard(guard)
        raise


_HUD_RECT: list[int] = []  # where the HUD window was before it floated


def float_hud(on: bool) -> None:
    """Vision mode while Trinity works on the PC: shrink the HUD window to a small camera
    that stays on top of every app (drag it by its title bar), then put it back."""
    from ctypes import wintypes

    user32, hwnd = ctypes.windll.user32, _hud_window()
    if not hwnd or on == bool(_HUD_RECT):
        return
    flags = 0x0010 | 0x0040  # SWP_NOACTIVATE | SWP_SHOWWINDOW: never steal focus
    pos = (
        ctypes.WINFUNCTYPE(  # typed, so HWND_TOPMOST (-1) reaches Windows as a pointer
            wintypes.BOOL,
            wintypes.HWND,
            wintypes.HWND,
            *[ctypes.c_int] * 4,
            wintypes.UINT,
        )(("SetWindowPos", user32))
    )
    if on:
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        _HUD_RECT[:] = [r.left, r.top, r.right - r.left, r.bottom - r.top]
        user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE: un-maximize first
        work = wintypes.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(work), 0)  # SPI_GETWORKAREA
        k = user32.GetDpiForSystem() / 96
        w, h = round(400 * k), round(290 * k)
        x, y = work.right - w - round(16 * k), work.bottom - h - round(16 * k)
        pos(hwnd, -1, x, y, w, h, flags)  # HWND_TOPMOST
    else:
        pos(hwnd, -2, *_HUD_RECT, flags)  # HWND_NOTOPMOST
        _HUD_RECT.clear()


def face_frames(state: str, size: int):
    """Her floating face: loops filmed from the humanoid (scripts/make_widget_face.py), in a
    round glass with a glowing rim. Grey while she sleeps, starts or has the mic off."""
    from PIL import Image, ImageDraw, ImageOps, ImageSequence

    look = {"follow": "hearing", "thinking": "thinking", "hearing": "hearing", "speaking": "speaking"}.get(state, "idle")
    grey = state in ("starting", "paused", "asleep", "failed", "error")
    big = size * 4
    glass, rim = Image.new("L", (big, big), 0), Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(glass).ellipse((8, 8, big - 8, big - 8), fill=255)
    colour = (120, 110, 110, 255) if grey else (255, 180, 94, 255) if look != "idle" else (255, 59, 47, 255)
    ImageDraw.Draw(rim).ellipse((8, 8, big - 8, big - 8), outline=colour, width=max(8, big // 34))
    glass, rim = glass.resize((size, size), Image.LANCZOS), rim.resize((size, size), Image.LANCZOS)
    frames = []
    with Image.open(Path(__file__).with_name("widget_face") / f"{look}.webp") as im:
        for f in ImageSequence.Iterator(im):
            f = f.convert("RGB").resize((size, size), Image.LANCZOS)
            if grey:
                f = ImageOps.grayscale(f).convert("RGB")
            f.putalpha(glass)
            f.alpha_composite(rim)
            frames.append(f)
    return frames


def see_through(window) -> None:  # noqa: ANN001
    """Clicks go to what is behind this window, and it never takes the keyboard."""
    window.update_idletasks()
    user32 = ctypes.windll.user32
    hwnd = user32.GetParent(window.winfo_id())
    # layered, click-through, never active, not in Alt+Tab
    user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | 0x80000 | 0x20 | 0x8000000 | 0x80)


def widget_label_font(size: int) -> tuple[str, int, str]:
    """Font for the "TRINITY" label under the orb, which is ``size`` pixels wide.

    ``size`` is already scaled to real pixels for the display DPI. Tk reads a
    positive font size as points and scales points by the DPI again, so the
    size is given in pixels instead (a negative size). At 96 DPI the 15 pt
    label is 20 px tall, and it keeps that share of the orb at any scale.
    """
    return ("Segoe UI", -max(13, round(size * 0.16 * 96 / 72)), "bold")


class Widget:
    """Her face, small and always on top, with what she is doing typed below it. Click = open
    Trinity (or wake her), drag = move."""

    KEY = "#010203"  # this colour is see-through on Windows
    ALPHA = {
        "idle": 0.9,
        "follow": 1.0,
        "hearing": 1.0,
        "thinking": 1.0,
        "speaking": 1.0,
        "paused": 0.55,
        "error": 0.9,
        "starting": 0.6,
        "failed": 0.9,
        "asleep": 0.45,
    }
    ACTIVE = ("hearing", "thinking", "speaking", "follow")
    SIZE = 112

    def __init__(self, app: TrinityApp):
        import tkinter as tk

        self.app = app
        self.SIZE = round(
            112 * ctypes.windll.user32.GetDpiForSystem() / 96
        )  # same look at any display scale
        self.root = tk.Tk()
        self.root.withdraw()
        self.win = tk.Toplevel(self.root)
        self.win.overrideredirect(True)
        self.win.attributes(
            "-topmost", True, "-transparentcolor", self.KEY, "-alpha", 0.4
        )
        self.win.configure(bg=self.KEY)
        self.LABEL_H = round(self.SIZE * 0.3)
        self.canvas = tk.Canvas(
            self.win,
            width=self.SIZE,
            height=self.SIZE + self.LABEL_H,
            bg=self.KEY,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack()
        self.img = self.canvas.create_image(0, 0, anchor="nw")
        # "TRINITY" under the orb — shadow first for legibility on any wallpaper.
        font = widget_label_font(self.SIZE)
        ty = self.SIZE + self.LABEL_H // 2
        self.canvas.create_text(
            self.SIZE // 2 + 1, ty + 1, text="TRINITY", fill="#1a0202", font=font
        )
        self.canvas.create_text(
            self.SIZE // 2, ty, text="TRINITY", fill="#ff3b2e", font=font
        )
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = app.s.get("widget_pos") or (sw - self.SIZE - 24, sh - self.SIZE - 90)
        # keep it on screen, counting every monitor (the virtual desktop)
        m = ctypes.windll.user32.GetSystemMetrics
        vx, vy, vw, vh = m(76), m(77), m(78), m(79)
        x, y = (
            min(max(vx, x), vx + vw - self.SIZE),
            min(max(vy, y), vy + vh - self.SIZE),
        )
        y = min(y, self._lowest(y))
        self.win.geometry(f"{self.SIZE}x{self.SIZE + self.LABEL_H}+{x}+{y}")
        self.frames: dict[str, list] = {}
        self.tick, self.press, self.shown = 0, None, None
        # Rendering all looks takes a few seconds, so do it off the UI thread.
        self.pil: dict[str, list] = {}

        def render():
            try:
                for st in (
                    "idle",
                    "starting",
                    "paused",
                    "hearing",
                    "speaking",
                    "thinking",
                    "follow",
                    "error",
                    "failed",
                    "asleep",
                ):
                    self.pil[st] = face_frames(st, self.SIZE)
                self.pop_pil = face_frames("speaking", self.POP)
            except Exception:
                log.exception("Orb rendering failed")

        threading.Thread(target=render, daemon=True, name="trinity-orb").start()
        self._pill_init(tk, sw)
        self._words_init(tk)
        self._pop_init(tk, sw, sh)
        self.menu = tk.Menu(self.win, tearoff=0)
        self.menu.add_command(label="Trinity", command=open_hud)
        self.menu.add_command(
            label="Sleep / wake up",
            command=lambda: app.set_nap(not app.now.get("asleep")),
        )
        self.menu.add_command(label="Hide this widget", command=app.toggle_widget)
        for ev, fn in (
            ("<ButtonPress-1>", self._down),
            ("<B1-Motion>", self._drag),
            ("<ButtonRelease-1>", self._up),
            ("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root)),
        ):
            self.canvas.bind(ev, fn)
        self._frame()

    def _lowest(self, y: int) -> int:
        """How far down her face may stand, so that what she types fits below it, above
        the taskbar. Only on the main screen: others may be taller."""
        from ctypes import wintypes

        work = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(work), 0)
        lowest = work.bottom - self.SIZE - self.LABEL_H - round(128 * self.SIZE / 112)
        return lowest if y < work.bottom else y

    def _words_init(self, tk) -> None:  # noqa: ANN001
        """The little screen under her face where she types what she is doing."""
        from trinity.face_text import Typist

        self.k = self.SIZE / 112
        self.typist, self.words_at = Typist(), ()
        self.words = tk.Toplevel(self.root)
        self.words.overrideredirect(True)
        self.words.attributes("-topmost", True, "-transparentcolor", self.KEY)
        self.words.configure(bg="#ff3b2f")  # shows as a thin edge
        px = lambda n: -round(n * self.k)  # noqa: E731 - font sizes in real pixels
        box = self.words_box = tk.Frame(self.words, bg="#0d0406")
        box.pack(padx=1, pady=1)
        self.WORDS_W = round(300 * self.k)
        common = {"bg": "#0d0406", "anchor": "w", "justify": "left", "wraplength": self.WORDS_W - round(24 * self.k), "width": 1}
        pad = {"fill": "x", "padx": round(12 * self.k)}
        self.goal = tk.Label(box, fg="#c49a95", font=("Segoe UI", px(13)), **common)
        self.goal.pack(pady=(round(8 * self.k), round(2 * self.k)), **pad)
        self.lines = [
            tk.Label(box, fg=c, font=("Segoe UI", px(15)), **common) for c in ("#8f6f6b", "#c49a95", "#ffe8e4")
        ]
        for line in self.lines:
            line.pack(**pad)
        tk.Frame(box, bg="#0d0406", width=self.WORDS_W, height=round(9 * self.k)).pack()
        self.words.withdraw()
        see_through(self.words)

    def _words_frame(self) -> None:
        shown = self.typist.frame(self.app.now) if self.shown else None
        if shown is None:
            if self.words_at:
                self.words.withdraw()
                self.words_at = ()
            return
        caret = "▌" if self.tick % 14 < 8 else " "
        lines = shown["lines"]
        texts = [t if done and i < len(lines) - 1 else t + caret for i, (t, done) in enumerate(lines)]
        texts = [""] * (3 - len(texts)) + texts
        self.goal.configure(text=shown["goal"])
        for label, text in zip(self.lines, texts, strict=True):
            if label.cget("text") != text:
                label.configure(text=text)
            if text and not label.winfo_manager():
                label.pack(fill="x", padx=round(12 * self.k), before=self._after(label))
            elif not text and label.winfo_manager():
                label.pack_forget()
        self.words.update_idletasks()
        h = self.words_box.winfo_reqheight() + 2
        m = ctypes.windll.user32.GetSystemMetrics
        x = self.win.winfo_x() + self.SIZE // 2 - self.WORDS_W // 2
        x = min(max(m(76) + 8, x), m(76) + m(78) - self.WORDS_W - 10)
        y = self.win.winfo_y() + self.SIZE + self.LABEL_H + 4
        if y + h > m(77) + m(79) - round(48 * self.k):  # no room above the taskbar: over her head
            y = self.win.winfo_y() - h - 6
        if (x, y) != self.words_at:
            self.words.geometry(f"+{x}+{y}")
            if not self.words_at:
                self.words.deiconify()
            self.words_at = (x, y)
        self.words.attributes("-topmost", True)

    def _after(self, label):  # noqa: ANN001, ANN202 - what stands below this line
        i = self.lines.index(label)
        below = next((x for x in self.lines[i + 1 :] if x.winfo_manager()), None)
        return below or label.master.winfo_children()[-1]

    POP = 300

    def _pop_init(self, tk, sw: int, sh: int) -> None:  # noqa: ANN001
        """On waking her face comes up large in the middle, says she is ready, and goes."""
        self.POP = round(300 * self.k)
        self.pop_pil: list = []
        self.pop_img: list = []
        self.pop_until, self.pop_text, self.pop_began = 0.0, "", 0.0
        self.woke = None  # the last waking already shown
        w, h = round(520 * self.k), self.POP + round(100 * self.k)
        self.pop = tk.Toplevel(self.root)
        self.pop.overrideredirect(True)
        self.pop.attributes("-topmost", True, "-transparentcolor", self.KEY, "-alpha", 0.0)
        self.pop.configure(bg=self.KEY)
        self.pop_canvas = tk.Canvas(self.pop, width=w, height=h, bg=self.KEY, highlightthickness=0, bd=0)
        self.pop_canvas.pack()
        self.pop_face = self.pop_canvas.create_image((w - self.POP) // 2, 0, anchor="nw")
        font = ("Segoe UI", -round(24 * self.k), "bold")
        y = self.POP + round(14 * self.k)
        self.pop_plate = self.pop_canvas.create_rectangle(0, 0, 0, 0, fill="#0d0406", outline="#ff3b2f")
        self.pop_words = [
            self.pop_canvas.create_text(w // 2 + d, y + d, anchor="n", width=w - 20, justify="center", fill=c, font=font)
            for d, c in ((2, "#1a0202"), (0, "#ffe8e4"))
        ]
        self.pop.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2 - round(40 * self.k)}")
        self.pop.withdraw()
        see_through(self.pop)

    def _pop_frame(self) -> None:
        from PIL import ImageTk

        woke, now = self.app.now.get("woke", 0.0), time.time()
        if self.woke is None:  # just started: an old waking is no news
            if "woke" in self.app.now:
                self.woke = woke
            return
        if woke > self.woke and self.pop_pil:
            self.woke, self.pop_began, self.pop_until = woke, now, now + 5.5
            hi = self.app.now.get("woke_hindi")
            self.pop_text = "मैं तैयार हूँ। कहिए, क्या करना है?" if hi else "I am ready. Please give your commands."
            if not self.pop_img:
                self.pop_img = [ImageTk.PhotoImage(f) for f in self.pop_pil]
            self.pop.deiconify()
        if not self.pop_until:
            return
        left, age = self.pop_until - now, now - self.pop_began
        if left <= 0:
            self.pop.withdraw()
            self.pop_until = 0.0
            return
        self.pop.attributes("-topmost", True, "-alpha", max(0.0, min(1.0, age / 0.35, left / 0.6)))
        self.pop_canvas.itemconfigure(self.pop_face, image=self.pop_img[self.tick % len(self.pop_img)])
        text = self.pop_text[: int(max(0, age - 0.4) * 30)]
        for item in self.pop_words:
            self.pop_canvas.itemconfigure(item, text=text)
        if text and (edge := self.pop_canvas.bbox(self.pop_words[1])):
            gap = round(12 * self.k)
            self.pop_canvas.coords(
                self.pop_plate, edge[0] - gap, edge[1] - gap // 2, edge[2] + gap, edge[3] + gap // 2
            )
        self.pop_canvas.itemconfigure(self.pop_plate, state="normal" if text else "hidden")

    def _pill_init(self, tk, sw: int) -> None:  # noqa: ANN001
        """Pilot mode's pill (drawn by pilot_pill): top centre, see-through to clicks."""
        from trinity import pilot_pill

        self.pill_k = self.SIZE / 112
        w, h = round(pilot_pill.W * self.pill_k), round(pilot_pill.H * self.pill_k)
        self.pill = tk.Toplevel(self.root)
        self.pill.overrideredirect(True)
        self.pill.attributes("-topmost", True, "-transparentcolor", self.KEY)
        self.pill.configure(bg=self.KEY)
        self.pill_label = tk.Label(self.pill, bg=self.KEY, bd=0, highlightthickness=0)
        self.pill_label.pack()
        self.pill.geometry(f"{w}x{h}+{(sw - w) // 2}+{round(10 * self.pill_k)}")
        self.pill.withdraw()
        self.pill_shown = False
        self.pill_last: tuple = ()
        self.pill.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(self.pill.winfo_id())
        ex = user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE: layered, click-through
        user32.SetWindowLongW(hwnd, -20, ex | 0x80000 | 0x20)

    def _pill_frame(self) -> None:
        from PIL import ImageTk

        from trinity import pilot_pill

        status, info = self.app.pilot, self.app.pilot_info
        if bool(status) != self.pill_shown:
            (self.pill.deiconify if status else self.pill.withdraw)()
            self.pill_shown = bool(status)
        if not status:
            return
        working = pilot_pill.mood(status) == "busy" and status != "ready"
        secs = (
            time.time() - info["since"] if working and info["since"] else info["took"]
        )
        frame = (status, info["step"], round(secs, 1), self.tick if working else 0)
        if frame == self.pill_last:  # idle: nothing moves, nothing to draw
            return
        self.pill_last = frame
        self.pill.attributes("-topmost", True)
        img = pilot_pill.render(status, info["step"], secs, self.tick, self.pill_k)
        self.pill_img = ImageTk.PhotoImage(img)  # kept: Tk drops unreferenced images
        self.pill_label.configure(image=self.pill_img)

    def _down(self, e):
        self.press = [e.x_root, e.y_root, self.win.winfo_x(), self.win.winfo_y(), False]

    def _drag(self, e):
        x0, y0, wx, wy, moved = self.press
        dx, dy = e.x_root - x0, e.y_root - y0
        if moved or abs(dx) + abs(dy) > 4:
            self.press[4] = True
            self.win.geometry(f"+{wx + dx}+{wy + dy}")

    def _up(self, _e):
        if self.press and self.press[4]:
            y = min(self.win.winfo_y(), self._lowest(self.win.winfo_y()))
            self.win.geometry(f"+{self.win.winfo_x()}+{y}")
            self.win.update_idletasks()
            self.app.s["widget_pos"] = [self.win.winfo_x(), self.win.winfo_y()]
            save_settings(self.app.s)
        elif self.app.now.get("asleep"):  # switched on by hand
            self.app.set_nap(False)
        else:
            open_hud()
        self.press = None

    def _frame(self):
        if self.app.done:
            self.root.destroy()
            return
        self._pill_frame()
        from trinity.face_text import mood

        state = mood(self.app.state or "starting", self.app.hud_listening, self.app.now)
        visible = self.app.s.get("widget", True)
        if visible != self.shown:
            (self.win.deiconify if visible else self.win.withdraw)()
            self.shown = visible
        self._words_frame()
        self._pop_frame()
        if visible:
            self.win.attributes("-topmost", True, "-alpha", self.ALPHA[state])
            from PIL import ImageTk

            for st in (
                state,
                "idle",
            ):  # the idle look stands in until this state's frames are drawn
                if st not in self.frames and st in self.pil:
                    self.frames[st] = [ImageTk.PhotoImage(f) for f in self.pil[st]]
            frames = self.frames.get(state) or self.frames.get("idle")
            if frames:
                self.tick += 1
                i = (
                    self.tick if state in self.ACTIVE else self.tick // 2
                )  # calm states turn slowly
                self.canvas.itemconfigure(self.img, image=frames[i % len(frames)])
        self.root.after(70, self._frame)

    def run(self):
        self.root.mainloop()


# -- tray app -----------------------------------------------------------------------------------


class TrinityApp:
    COLORS = {
        "idle": (255, 40, 30),
        "follow": (255, 90, 40),
        "hearing": (255, 70, 50),
        "thinking": (255, 150, 30),
        "speaking": (255, 30, 20),
        "paused": (110, 110, 110),
        "error": (180, 0, 200),
        "starting": (110, 110, 110),
        "failed": (180, 0, 200),
        "asleep": (90, 80, 80),
    }
    TIPS = {
        "idle": 'Trinity: say "Trinity"',
        "follow": "Trinity: listening for your follow-up",
        "hearing": "Trinity: hearing you",
        "thinking": "Trinity: thinking",
        "speaking": "Trinity: speaking",
        "paused": "Trinity: microphone off",
        "error": "Trinity: microphone problem (see desktop.log)",
        "starting": "Trinity: starting up",
        "failed": "Trinity: couldn't start (see desktop.log)",
        "asleep": 'Trinity: asleep, say "Wake up Trinity"',
    }

    def __init__(self):
        self.started = time.time()
        self.s = load_settings()
        self.mouth = Mouth(self.s)
        self.brain = Brain(self.mouth)
        self.ears = Ears(self)
        self.hud_listening = False
        self.pilot = ""  # Pilot mode's status while it is on ("" = off)
        self.typing = False  # typing mode: every sentence is typed as it is heard
        self.pilot_info = {"step": 0, "since": 0.0, "took": 0.0}
        self.now: dict = {}  # what she is doing, and whether she is asleep (/now)
        self.conversing = False
        self.state = ""
        self.icon = None
        self.done = False

    def _image(self, rgb):
        from PIL import Image, ImageDraw

        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((4, 4, 60, 60), outline=rgb + (255,), width=6)
        d.ellipse((22, 22, 42, 42), fill=rgb + (255,))
        return img

    def set_state(self, state: str) -> None:
        if state == self.state or self.icon is None:
            return
        self.state = state
        report_state(state)
        self.icon.icon = self._image(self.COLORS[state])
        self.icon.title = self.TIPS[state]

    def _events(self) -> None:
        """Speak reminders / morning brief and pause while the HUD listens."""
        vision = False
        keys_at = _changed_at(KEYS)
        while True:
            if (now := _changed_at(KEYS)) != keys_at:  # a key was saved in the window
                keys_at = now
                load_env()
                audio_service.forget_failures()
            try:
                d = httpx.get(
                    f"{API}/v1/trinity/events", params={"client": "desktop"}, timeout=5
                ).json()
                self.hud_listening = bool(d.get("hud_listening"))
                vision = bool(d.get("vision_on"))
                float_hud(vision and bool(d.get("vision_mini")))
                self.pilot = (
                    (d.get("pilot_status") or "ready") if d.get("pilot_on") else ""
                )
                self.typing = bool(d.get("typing_on"))
                self.pilot_info = {
                    k: d.get(f"pilot_{k}") or 0 for k in ("step", "since", "took")
                }
                if d.get("restart_at", 0) > self.started:  # "Trinity, restart yourself"
                    self._restart()
                for ev in d.get("events", []):
                    if (
                        time.time() - ev.get("ts", 0) < 600
                    ):  # don't read out stale reminders
                        self.mouth.say(_persona(ev["text"]))
                        if self.icon is not None:
                            self.icon.notify(ev["text"][:250], "Trinity")
            except Exception:
                pass
            # the float and Pilot's pill follow quickly
            time.sleep(1 if vision or self.pilot or self.typing else 2)

    def _watch(self) -> None:
        """What she is doing this moment, for the words under her face."""
        with httpx.Client(timeout=3) as web:
            while True:
                try:
                    self.now = web.get(f"{API}/v1/trinity/now").json()
                except Exception:
                    self.now = {k: v for k, v in self.now.items() if k in ("asleep", "woke", "since")}
                busy = self.now.get("busy") or self.now.get("jobs")
                time.sleep(0.3 if busy else 0.7)

    def set_nap(self, asleep: bool) -> None:
        """Sleep or wake by hand."""

        def go() -> None:
            try:
                r = httpx.post(f"{API}/v1/trinity/nap", json={"asleep": asleep}, timeout=8).json()
                self.mouth.say(r.get("say", ""))
                self.conversing = not asleep
            except Exception:
                log.warning("Couldn't switch sleep", exc_info=True)

        threading.Thread(target=go, daemon=True).start()

    def _restart(self) -> None:
        """Finish speaking, stop the services this app started, and exit: the watchdog
        starts a fresh copy, which starts the server again on the current code.
        ponytail: a server this app didn't start keeps running its old code."""
        end = time.time() + 15
        while self.mouth.speaking and time.time() < end:
            time.sleep(0.2)
        log.info("Restarting on request")
        stop_services()
        stop_server()
        os._exit(3)  # nonzero: the watchdog restarts us

    def _set_pilot(self, on: bool) -> None:
        try:
            r = httpx.post(f"{API}/v1/trinity/pilot", params={"on": on}, timeout=5)
            self.pilot = ("ready" if r.json().get("on") else "") if r.is_success else ""
            self.mouth.say(r.json().get("say", ""))
        except Exception:
            log.warning("Couldn't switch Pilot mode", exc_info=True)

    def _set_typing(self, on: bool) -> None:
        try:
            r = httpx.post(f"{API}/v1/trinity/typing", params={"on": on}, timeout=5)
            self.typing = bool(r.is_success and r.json().get("on"))
            self.mouth.say(r.json().get("say", ""))
        except Exception:
            log.warning("Couldn't switch typing mode", exc_info=True)

    def _toggle(self, key: str):
        def fn(_icon, _item):
            self.s[key] = not self.s[key]
            save_settings(self.s)
            if key == "listening" and not self.s[key]:
                self.mouth.stop()

        return fn

    def _set_mic(self, name: str):
        def fn(_icon, _item):
            self.s["mic"] = name
            save_settings(self.s)
            self.ears.restart.set()

        return fn

    def menu(self):
        import pystray
        from pystray import MenuItem as Item

        mics = [
            Item(
                n,
                self._set_mic(n),
                checked=lambda _i, n=n: self.s["mic"] == n,
                radio=True,
            )
            for n in list_mics()
        ]
        return pystray.Menu(
            Item("Trinity", lambda *_: open_hud(), default=True),
            Item(
                "Floating widget",
                lambda *_: self.toggle_widget(),
                checked=lambda _i: self.s.get("widget", True),
            ),
            Item(
                "Asleep",
                lambda *_: self.set_nap(not self.now.get("asleep")),
                checked=lambda _i: bool(self.now.get("asleep")),
            ),
            Item(
                'Listening ("Trinity")',
                self._toggle("listening"),
                checked=lambda _i: self.s["listening"],
            ),
            Item(
                "Private voice (offline, robotic)",
                self._toggle("private_voice"),
                checked=lambda _i: self.s["private_voice"],
            ),
            Item("Microphone", pystray.Menu(*mics)),
            Item(
                "Start with Windows",
                lambda *_: set_autostart(not autostart_on()),
                checked=lambda _i: autostart_on(),
            ),
            Item(
                "Pilot mode (I drive the PC)",
                lambda *_: self._set_pilot(not self.pilot),
                checked=lambda _i: bool(self.pilot),
            ),
            Item(
                "Typing mode (I type what you say)",
                lambda *_: self._set_typing(not self.typing),
                checked=lambda _i: self.typing,
            ),
            pystray.Menu.SEPARATOR,
            Item("Quit Trinity", self.quit),
        )

    def toggle_widget(self) -> None:
        self.s["widget"] = not self.s.get("widget", True)
        save_settings(self.s)

    def quit(self, icon, _item) -> None:
        self.mouth.stop()
        stop_services()
        self.done = True
        icon.stop()

    def notify(self, text: str) -> None:
        """A Windows notification from the tray icon (best effort)."""
        try:
            self.icon.notify(text, "Trinity")
        except Exception:
            log.debug("Notification failed", exc_info=True)

    def _boot(self) -> None:
        self.set_state("starting")
        try:
            problems = ensure_services()
        except Exception:
            log.exception("Trinity couldn't start its services")
            problems = ["Trinity couldn't start its services"]
        if not _port_open(int(API.rsplit(":", 1)[1])):
            # No brain to talk to: listening would only fail. Stay in the tray so the
            # user sees the problem and can Quit; the details are in desktop.log.
            log.error("Trinity isn't running: %s", "; ".join(problems) or "no server")
            self.set_state("failed")
            self.notify(
                (problems[0] if problems else "The Trinity server isn't running")
                + ". Details are in desktop.log."
            )
            return
        if problems:
            self.notify(". ".join(problems) + ".")
        # Online as soon as the brain answers; the voice models keep loading in the background.
        self.set_state("idle")
        threading.Thread(target=self._events, daemon=True, name="trinity-events").start()
        threading.Thread(target=self.ears.run, daemon=True, name="trinity-ears").start()
        threading.Thread(target=self._watch, daemon=True, name="trinity-watch").start()
        if not nap.asleep():
            self.mouth.say("Trinity online.")

    def run(self) -> None:
        import pystray

        self.icon = pystray.Icon(
            "trinity",
            self._image(self.COLORS["starting"]),
            "Trinity: starting up",
            self.menu(),
        )
        threading.Thread(target=self._boot, daemon=True, name="trinity-boot").start()
        self.icon.run_detached()  # tray runs in the background; the widget needs the main thread
        Widget(self).run()
        if self.done:
            # Daemon threads still hold native PortAudio/ctranslate2/COM state; Py_FinalizeEx
            # crashes with 0xc0000374 on Windows, causing watchdog() to restart after Quit.
            logging.shutdown()
            os._exit(0)


def watchdog() -> None:
    """Run the app in a child process and start it again if it crashes.

    The audio and tray libraries are native code; a crash there (Windows heap corruption)
    can't be caught in Python. Quit from the tray exits with 0 and ends this too.
    """
    args = [a for a in sys.argv[1:] if a != "--child"]
    crashes: list[float] = []
    while True:
        rc = subprocess.call(
            [sys.executable, "-m", "trinity.trinity_desktop", "--child", *args]
        )
        if rc == 0:
            return
        # after a crash she comes back as she was: awake or asleep
        args = [a for a in args if a != "--asleep"]
        args += [] if "--again" in args else ["--again"]
        now = time.time()
        crashes = [t for t in crashes if now - t < 300] + [now]
        log.error("Trinity desktop exited with code %#x; restarting", rc & 0xFFFFFFFF)
        if len(crashes) > 5:  # crashing over and over: stop instead of looping forever
            log.error("Trinity desktop keeps crashing; giving up")
            return
        time.sleep(3)


def main() -> None:
    HOME_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=HOME_DIR / "desktop.log",
        encoding="utf-8",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no line per 4-second poll
    if "--child" not in sys.argv:
        watchdog()
        return
    # One copy only (a second one would answer every question twice).
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\TrinityDesktop")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        if "--open" in sys.argv:  # already running: the shortcut just opens the window
            open_hud()
            time.sleep(3)
        return
    try:  # draw the orb at real pixels (sharp) instead of letting Windows stretch it
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    load_env()
    if "--asleep" in sys.argv:  # started with Windows: only her face, until she is woken
        nap.set_asleep(True)
    elif "--again" not in sys.argv:
        nap.set_asleep(False)  # opened by hand: that switches her on
    if not nap.asleep():
        open_hud()  # always show the window with the orb, also after a restart
    try:
        TrinityApp().run()
    except Exception:
        log.exception("Trinity desktop crashed")
        raise


if __name__ == "__main__":
    if "--check" in sys.argv:  # quick self-check, no mic or tray
        assert (
            _WAKE_PREFIX.sub("", "Hey Trinity, what's the time?").strip()
            == "what's the time?"
        )
        assert (
            _WAKE_PREFIX.match(" He Trinity")
            and _WAKE_PREFIX.match("ट्रिनिटी, समय क्या हुआ")
            and not _WAKE_PREFIX.match("Ultraviolet light")
        )
        assert _HALLUCINATION.match("Thank you.") and not _HALLUCINATION.match(
            "thank you for the help"
        )
        assert _STOP.match("stop") and not _STOP.match("stop the music")
        print("mic:", pick_mic(""), list_mics())
        print("desktop checks ok")
    else:
        main()
