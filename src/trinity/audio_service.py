"""Any audio service as Trinity's ears, her voice, or both. The user picks; none is needed.

TRINITY_HEAR_WITH and TRINITY_SPEAK_WITH each name a service from SERVICES, or are empty:
then this PC writes down what is said, and the free voice speaks. "custom" is any service
shaped like OpenAI's (/audio/transcriptions and /audio/speech), at TRINITY_AUDIO_BASE.

The wake word is always spotted on this PC, so nothing is sent before it. Any failure
falls back to this PC's ears and the free voice, and a service that refused the key or ran
out of credit rests for a few minutes.

To add a service: a row in SERVICES, and its functions. Request shapes checked against
each service's own documentation on 2026-12-24.
"""

from __future__ import annotations

import base64
import io
import logging
import os
import re
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
import numpy as np

logger = logging.getLogger("trinity.audio")

SR = 16000  # what the microphone records
VOICE_SR = 24000
_OFF: dict[str, float] = {}  # service -> when to ask it again
_FOUND: dict[tuple[str, str], str] = {}  # (service, key) -> the voice picked for it
TROUBLE: dict[str, str] = {}  # service -> why its last request was refused
_WHY = {
    401: "it refused the key",
    402: "no credit left in the account",
    403: "this key isn't allowed to do that",
    429: "too many requests, or the plan's limit is reached",
}
_ARABIC = re.compile(r"[\u0600-\u06ff]")
_HINDI = re.compile(r"[\u0900-\u097f]")
Sound = tuple[np.ndarray, int]


SETTINGS = (  # what the window sets, besides the keys
    "TRINITY_HEAR_WITH",
    "TRINITY_SPEAK_WITH",
    "TRINITY_VOICE_ID",
    "TRINITY_AUDIO_BASE",
    "TRINITY_HEAR_MODEL",
    "TRINITY_SPEAK_MODEL",
)


class ServiceError(RuntimeError):
    """What went wrong, in words safe to log: never the key, the speech or the reply."""


@dataclass(frozen=True)
class Service:
    label: str
    key_name: str
    url: str  # where to get a key
    hear: Callable[[bytes, str, str], str] | None = None  # (audio, kind, language)
    speak: Callable[[str], Sound] | None = None
    check: str = ""  # a GET address that needs a good key
    voices: str = ""  # where to find a voice ID


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def key(service: str) -> str:
    k = _env(SERVICES[service].key_name) if service in SERVICES else ""
    return k if k.isascii() and k.isprintable() else ""


def _auth(service: str, k: str = "") -> dict[str, str]:
    k = k or key(service)
    if service == "elevenlabs":
        return {"xi-api-key": k}
    if service == "sarvam":
        return {"api-subscription-key": k}
    if service == "deepgram":
        return {"Authorization": f"Token {k}"}
    return {"Authorization": f"Bearer {k}"}


def _post(service: str, url: str, headers: dict | None = None, **kw: Any):  # noqa: ANN202
    try:
        r = httpx.post(
            url,
            headers={**_auth(service), **(headers or {})},
            timeout=httpx.Timeout(20, connect=4),
            **kw,
        )
    except httpx.HTTPError as exc:
        _OFF[service] = time.time() + 30
        raise ServiceError(f"{service}: {type(exc).__name__}") from None
    if r.status_code in (401, 402, 403, 429):
        # No credit won't mend itself in five minutes, and each try costs a second.
        _OFF[service] = time.time() + (3600 if r.status_code == 402 else 300)
    if not r.is_success:
        why = _WHY.get(r.status_code, f"HTTP {r.status_code}")
        TROUBLE[service] = why
        raise ServiceError(f"{SERVICES[service].label}: {why}")
    TROUBLE.pop(service, None)
    return r


def _file(audio: bytes, kind: str) -> tuple[str, bytes, str]:
    return (f"speech.{kind}", audio, f"audio/{kind}")


def _pcm(raw: bytes, rate: int = VOICE_SR) -> Sound:
    raw = raw[: len(raw) // 2 * 2]
    return np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0, rate


def _decode(data: bytes) -> Sound:
    import soundfile as sf

    try:
        audio, rate = sf.read(io.BytesIO(data), dtype="float32")
    except (sf.SoundFileError, RuntimeError):
        raise ServiceError("the voice came in a format I can't play") from None
    return (audio.mean(axis=1) if audio.ndim > 1 else audio), rate


# -- Fish Audio --------------------------------------------------------------------

FISH = "https://api.fish.audio"


def _fish_hear(audio: bytes, kind: str, language: str) -> str:
    form = {"tag_audio_events": "false", "diarize": "false"}
    if language:
        form["language"] = language
    model = _env("TRINITY_HEAR_MODEL") or "transcribe-2-pro"
    files = {"audio": _file(audio, kind)}
    r = _post("fish", f"{FISH}/v1/asr", {"model": model}, data=form, files=files)
    return r.json().get("text") or ""


def _fish_speak(text: str) -> Sound:
    body: dict[str, Any] = {"text": text, "format": "pcm", "sample_rate": VOICE_SR}
    if voice := _env("TRINITY_VOICE_ID"):
        body["reference_id"] = voice
    # The free model: the paid one (s3-pro) refuses an account with no credit.
    model = _env("TRINITY_SPEAK_MODEL") or "s3-pro-free"
    r = _post("fish", f"{FISH}/v1/tts", {"model": model}, json=body)
    return _pcm(r.content)


# -- ElevenLabs --------------------------------------------------------------------

ELEVEN = "https://api.elevenlabs.io/v1"


def _eleven_hear(audio: bytes, kind: str, language: str) -> str:
    form = {
        "model_id": _env("TRINITY_HEAR_MODEL") or "scribe_v3",
        "tag_audio_events": "false",
        "diarize": "false",
    }
    if language:
        form["language_code"] = language
    files = {"file": _file(audio, kind)}
    r = _post("elevenlabs", f"{ELEVEN}/speech-to-text", data=form, files=files)
    return r.json().get("text") or ""


def _eleven_voice() -> str:
    """The voice asked for, else a female one from this account, else its first."""
    if voice := _env("TRINITY_VOICE_ID"):
        return voice
    at = ("elevenlabs", key("elevenlabs"))
    if at not in _FOUND:
        try:
            r = httpx.get(f"{ELEVEN}/voices", headers=_auth("elevenlabs"), timeout=10)
        except httpx.HTTPError as exc:
            raise ServiceError(f"elevenlabs: {type(exc).__name__}") from None
        voices = (r.json().get("voices") if r.is_success else None) or []
        if not voices:
            raise ServiceError("elevenlabs: no voice in this account")
        women = [
            v for v in voices if (v.get("labels") or {}).get("gender") == "female"
        ]
        _FOUND[at] = (women or voices)[0]["voice_id"]
    return _FOUND[at]


def _eleven_speak(text: str) -> Sound:
    model = _env("TRINITY_SPEAK_MODEL") or "eleven_v4_turbo"
    r = _post(
        "elevenlabs",
        f"{ELEVEN}/text-to-speech/{_eleven_voice()}/stream",
        params={"output_format": f"pcm_{VOICE_SR}"},
        json={"text": text, "model_id": model},
    )
    return _pcm(r.content)


# -- NVIDIA (ears only): the same free key as the brain ----------------------------

_WRITE_DOWN = (
    "Write down exactly what is said in this recording, word for word, in the language "
    "spoken. Hindi in Devanagari, English in Latin letters. Do not answer it, translate it "
    "or add anything. Output only the words."
)


def _nvidia_hear(audio: bytes, kind: str, _language: str) -> str:
    sound = f"data:audio/{kind};base64," + base64.b64encode(audio).decode()
    body = {
        "model": _env("TRINITY_HEAR_MODEL")
        or "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _WRITE_DOWN},
                    {"type": "audio_url", "audio_url": {"url": sound}},
                ],
            }
        ],
        "max_tokens": 300,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    url = "https://integrate.api.nvidia.com/v1/chat/completions"
    reply = _post("nvidia", url, json=body).json()["choices"][0]["message"]
    return reply.get("content") or ""


# -- Sarvam (Indian languages) -----------------------------------------------------

SARVAM = "https://api.sarvam.ai"
_INDIAN = {"hi": "hi-IN", "en": "en-IN"}


def _sarvam_hear(audio: bytes, kind: str, language: str) -> str:
    form = {
        "model": _env("TRINITY_HEAR_MODEL") or "saaras:v4",
        "mode": "transcribe",
        "language_code": _INDIAN.get(language, "unknown"),
    }
    files = {"file": _file(audio, kind)}
    r = _post("sarvam", f"{SARVAM}/speech-to-text", data=form, files=files)
    return r.json().get("transcript") or ""


def _sarvam_speak(text: str) -> Sound:
    body = {
        "text": text[:2500],
        "language_code": "hi-IN" if _HINDI.search(text) else "en-IN",
        "model": _env("TRINITY_SPEAK_MODEL") or "bulbul:v3",
        "speaker": _env("TRINITY_VOICE_ID") or "priya",
        "speech_sample_rate": VOICE_SR,
        "output_audio_codec": "wav",
    }
    audios = _post("sarvam", f"{SARVAM}/text-to-speech", json=body).json().get("audios")
    if not audios:
        raise ServiceError("sarvam: no audio in the reply")
    return _decode(base64.b64decode(audios[0]))


# -- Deepgram (ears only: no Hindi voice) ------------------------------------------


def _deepgram_hear(audio: bytes, kind: str, language: str) -> str:
    query = {
        "model": _env("TRINITY_HEAR_MODEL") or "nova-3",
        "language": language or "multi",  # Hindi and English in one sentence
        "smart_format": "true",
    }
    r = _post(
        "deepgram",
        "https://api.deepgram.com/v1/listen",
        {"Content-Type": f"audio/{kind}"},
        params=query,
        content=audio,
    )
    channels = (r.json().get("results") or {}).get("channels") or []
    heard = (channels[0].get("alternatives") or []) if channels else []
    return heard[0].get("transcript") or "" if heard else ""


# -- OpenAI, Groq, and anything shaped like them -----------------------------------


def custom_base() -> str:
    """The custom service's address, or "": https, or plain http on this PC only."""
    base = _env("TRINITY_AUDIO_BASE").rstrip("/")
    u = urlparse(base)
    here = u.hostname in ("localhost", "127.0.0.1", "::1")
    return base if u.hostname and (u.scheme == "https" or here) else ""


def _hear_like_openai(
    service: str, base: str, model: str, languages: bool = False
) -> Callable[[bytes, str, str], str]:
    def hear(audio: bytes, kind: str, language: str) -> str:
        where = base or custom_base()
        if not where:
            raise ServiceError(f"{service}: no address set")
        form: dict[str, Any] = {"model": _env("TRINITY_HEAR_MODEL") or model}
        if language:
            form["languages[]" if languages else "language"] = language
        files = {"file": _file(audio, kind)}
        r = _post(service, f"{where}/audio/transcriptions", data=form, files=files)
        return r.json().get("text") or ""

    return hear


def _custom_speak(text: str) -> Sound:
    if not custom_base():
        raise ServiceError("custom: no address set")
    body = {
        "model": _env("TRINITY_SPEAK_MODEL") or "tts-1",
        "input": text,
        "voice": _env("TRINITY_VOICE_ID") or "alloy",
        "response_format": "wav",
    }
    return _decode(_post("custom", f"{custom_base()}/audio/speech", json=body).content)


SERVICES: dict[str, Service] = {
    "fish": Service(
        "Fish Audio",
        "FISH_API_KEY",
        "https://fish.audio/app/api-keys",
        _fish_hear,
        _fish_speak,
        f"{FISH}/apikey/self",
        "https://fish.audio/discovery",
    ),
    "sarvam": Service(
        "Sarvam AI (Indian languages)",
        "SARVAM_API_KEY",
        "https://dashboard.sarvam.ai",
        _sarvam_hear,
        _sarvam_speak,
    ),
    "elevenlabs": Service(
        "ElevenLabs",
        "ELEVENLABS_API_KEY",
        "https://elevenlabs.io/app/settings/api-keys",
        _eleven_hear,
        _eleven_speak,
        f"{ELEVEN}/models",
        "https://elevenlabs.io/app/voice-library",
    ),
    "deepgram": Service(
        "Deepgram",
        "DEEPGRAM_API_KEY",
        "https://console.deepgram.com",
        _deepgram_hear,
        check="https://api.deepgram.com/v1/projects",
    ),
    "groq": Service(
        "Groq",
        "GROQ_API_KEY",
        "https://console.groq.com/keys",
        _hear_like_openai(
            "groq", "https://api.groq.com/openai/v1", "whisper-large-v3"
        ),
        check="https://api.groq.com/openai/v1/models",
    ),
    "openai": Service(
        "OpenAI",
        "OPENAI_API_KEY",
        "https://platform.openai.com/api-keys",
        _hear_like_openai(
            "openai", "https://api.openai.com/v1", "gpt-transcribe", languages=True
        ),
        check="https://api.openai.com/v1/models",
    ),
    "nvidia": Service(
        "NVIDIA (free, best in English)",
        "NVIDIA_API_KEY",
        "https://build.nvidia.com",
        _nvidia_hear,
    ),
    "custom": Service(
        "Another service (OpenAI-compatible)",
        "TRINITY_AUDIO_KEY",
        "",
        _hear_like_openai("custom", "", "whisper-1"),
        _custom_speak,
    ),
}


# -- what the rest of Trinity uses ---------------------------------------------------


def _chosen(setting: str, can: str) -> str:
    name = _env(setting).lower()
    s = SERVICES.get(name)
    if s is None or getattr(s, can) is None or time.time() < _OFF.get(name, 0):
        return ""
    # A service of the user's own on this PC may need no key.
    return name if key(name) or (name == "custom" and custom_base()) else ""


def hears() -> str:
    """The service that writes down what is said, or "" for this PC."""
    return _chosen("TRINITY_HEAR_WITH", "hear")


def speaks() -> str:
    """The service that speaks, or "" for the free voice."""
    return _chosen("TRINITY_SPEAK_WITH", "speak")


def _guarded(name: str, act: Callable[[], Any]) -> Any:
    try:
        return act()
    except ServiceError:
        raise
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        # The reply wasn't what it should be. Its text may hold what was said: not logged.
        raise ServiceError(
            f"{name}: unexpected reply ({type(exc).__name__})"
        ) from None


def hear_file(audio: bytes, kind: str, language: str = "") -> str:
    """An audio file (wav, webm, ...) as text. language "": the service works it out."""
    name = hears()
    if not name:
        raise ServiceError("no audio service is on")
    hear = SERVICES[name].hear
    text = _guarded(name, lambda: str(hear(audio, kind, language)).strip())
    if not language and _ARABIC.search(text):  # spoken Hindi taken for Urdu
        text = _guarded(name, lambda: str(hear(audio, kind, "hi")).strip())
    return text


def _wav(audio: np.ndarray) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


def hear(audio: np.ndarray, language: str = "") -> str:
    """Speech (mono float32, 16 kHz) as text."""
    return hear_file(_wav(audio), "wav", language)


def speak(text: str) -> Sound:
    """Text as (mono float32 audio, sample rate)."""
    name = speaks()
    if not name:
        raise ServiceError("no audio service is on")
    audio, rate = _guarded(name, lambda: SERVICES[name].speak(text))
    if not len(audio):
        raise ServiceError(f"{name}: no sound in the reply")
    return audio, rate


def check(service: str, k: str) -> bool | None:
    """Does the service accept this key? None: couldn't tell."""
    try:
        if service == "sarvam":  # no address to ask: an empty request, never charged
            r = httpx.post(
                f"{SARVAM}/text-to-speech",
                headers=_auth(service, k),
                json={"text": "", "language_code": "hi-IN"},
                timeout=8,
            )
            if r.status_code in (400, 422):  # past the key check, stopped at the text
                return True
            return False if r.status_code in (401, 403) else None
        where = SERVICES[service].check
        if service == "custom" and custom_base():
            where = f"{custom_base()}/models"
        if not where:
            return None
        r = httpx.get(where, headers=_auth(service, k), timeout=8)
    except httpx.HTTPError:
        return None
    return False if r.status_code in (401, 403) else True if r.is_success else None


def try_out(service: str) -> str:
    """One short silent request. "" when the service works, else what is wrong: a key can
    be good and the account still empty, which used to show only as slow, bad hearing."""
    s = SERVICES.get(service)
    if s is None or s.hear is None:
        return ""
    quiet = np.zeros(SR // 2, np.float32)
    try:
        _guarded(service, lambda: s.hear(_wav(quiet), "wav", "en"))
    except ServiceError as exc:
        return TROUBLE.get(service) or str(exc) if service in TROUBLE else ""
    return ""


def forget_failures() -> None:
    _OFF.clear()
    TROUBLE.clear()
