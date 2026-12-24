"""Trinity's voice: a clear Indian female Edge neural voice with a light metallic effect.

Used by the desktop app, the HUD (/v1/trinity/speak) and Telegram voice notes.
ponytail: plain numpy/scipy filters (comb + doubling + ring mod), no DSP library.
Tune with TRINITY_VOICE / TRINITY_PITCH / TRINITY_FX (0 = clean, 0.2 = default, 1 = robot, 2 = heavy).
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import threading

import numpy as np

from trinity import languages

logger = logging.getLogger("trinity.voice")

VOICE = os.environ.get("TRINITY_VOICE", "en-IN-NeerjaNeural")
PITCH = os.environ.get("TRINITY_PITCH", "+0Hz")
# How much faster than Microsoft's default she talks at 1x ("+20%"). Theirs reads aloud
# rather than converses, the Hindi voice most of all: 178 words a minute against 223.
RATE = os.environ.get("TRINITY_RATE", "")
_PACE = {"hi": 1.22, "en": 1.10}
# Hindi (Devanagari) read by an English voice comes out mangled: it gets a Hindi voice.
HINDI_VOICE = os.environ.get("TRINITY_HINDI_VOICE", languages.get("hi")["tts_voice"])
# Hindi in Latin letters ("haan sir, koi aur baat") too: the model often writes it that
# way, and the Hindi voice reads it far better (Whisper check: 0.97 vs 0.78 match).
# ponytail: a word list, not a language model; grow it from what Trinity actually says.
_HINGLISH = set(languages.get("hi")["latin_words"])


def is_hindi(text: str) -> bool:
    """Devanagari, or mostly Hindi words written in Latin letters."""
    if re.search(languages.get("hi")["script"], text):
        return True
    words = re.findall(r"[a-z]+", text.lower())
    hits = sum(w in _HINGLISH for w in words)
    return hits >= 2 and hits >= 0.25 * len(words)


def fx(audio: np.ndarray, sr: int, amount: float | None = None) -> np.ndarray:
    """Metallic resonance + a second, slightly late voice + a faint digital buzz."""
    from scipy.signal import butter, lfilter

    k = float(os.environ.get("TRINITY_FX", "0.2")) if amount is None else amount
    x = audio.mean(axis=1) if audio.ndim > 1 else audio
    x = x.astype(np.float32)
    if k <= 0:
        return x
    d = int(sr * 0.0085)  # ~118 Hz comb = hollow metal-mask ring
    a = np.zeros(d + 1)
    a[0], a[d] = 1.0, -0.5
    comb = lfilter([1.0], a, x)
    late = np.concatenate([np.zeros(int(sr * 0.021), np.float32), x])[
        : len(x)
    ]  # layered "many voices"
    b, a2 = butter(2, 260 / (sr / 2))
    low = lfilter(b, a2, x)
    t = np.arange(len(x)) / sr
    ring = x * np.sin(2 * np.pi * 46 * t)
    y = x + k * (0.32 * comb + 0.28 * late + 0.55 * low + 0.12 * ring)
    peak = float(np.max(np.abs(y))) or 1.0
    return (y / peak * 0.9).astype(np.float32)


def rate(hindi: bool, speed: float = 1.0) -> str:
    """The voice's rate for a speaking speed (1 = her normal), as edge-tts wants it."""
    m = re.fullmatch(r"([+-]?\d+)%", RATE.strip())
    pace = 1 + int(m[1]) / 100 if m else _PACE["hi" if hindi else "en"]
    return f"{round((min(max(speed, 0.5), 2.0) * pace - 1) * 100):+d}%"


def tight(audio: np.ndarray, sr: int, after: float = 0.14) -> np.ndarray:
    """Without the silence around the words. Every sentence came with ~0.25 s before it
    and ~1 s after, so she seemed to stop and think between them."""
    x = np.abs(audio if audio.ndim == 1 else audio.max(axis=1))
    loud = np.flatnonzero(x > max(0.004, 0.012 * float(x.max(initial=0))))
    if not len(loud):
        return audio
    start = max(0, loud[0] - int(sr * 0.03))
    return audio[start : loud[-1] + int(sr * after)]


def warm() -> None:
    """Import the voice libraries in the background so the first reply isn't late.

    scipy.signal alone took ~40 s to import on a busy PC, and the HUD waited on
    it before speaking the first sentence after every server start.
    """

    def load() -> None:
        import edge_tts  # noqa: F401
        import scipy.signal  # noqa: F401
        import soundfile  # noqa: F401

    threading.Thread(target=load, name="trinity-voice-warm", daemon=True).start()


def keep_ready() -> None:
    """Make the lines said often now, in the background: 0 s later instead of ~1.2 s.
    Called where Trinity really starts, since it goes online."""

    def make() -> None:
        for line in READY:
            try:
                synth(line, speed=_SPEED[0])
            except Exception:  # offline: made when needed
                break

    threading.Thread(target=make, name="trinity-voice-ready", daemon=True).start()


READY = (
    "जी, बोलिए।", "Yes, I'm listening.", "हो गया।", "Done.",
    "ठीक है, रोक दिया।", "Okay, stopped.", "WhatsApp में देख रही हूँ।", "WhatsApp खोल दिया।",
    "Opened WhatsApp.", "YouTube खोल दिया।", "Opened YouTube.", "Chrome खोल दिया।",
    "Opened Chrome.", "क्या सर्च करूँ?", "What should I search for?", "किसे भेजूँ?",
    "पहला या दूसरा बोलिए।", "स्क्रीन पर काम कर रही हूँ।", "लिख दिया।", "बंद कर दिया।",
)  # fmt: skip
_SPEED = [1.0]  # as last asked for: the kept lines are made at it
_KEPT: dict[tuple, tuple[np.ndarray, int]] = {}


def synth(
    text: str, voice: str | None = None, speed: float = 1.0
) -> tuple[np.ndarray, int]:
    """Text -> (mono float32 audio with the Trinity effect, sample rate). Short lines are
    kept, so saying one again takes no time."""
    from trinity import audio_service

    if speed != _SPEED[0]:
        _SPEED[0] = speed
        keep_ready()
    at = (text, voice, speed, audio_service.speaks(), os.environ.get("TRINITY_VOICE_ID", ""))
    if at in _KEPT:
        return _KEPT[at]
    sound = _synth(text, voice, speed)
    if len(text) <= 40:
        if len(_KEPT) >= 60:
            _KEPT.pop(next(iter(_KEPT)))
        _KEPT[at] = sound
    return sound


def _synth(text: str, voice: str | None, speed: float) -> tuple[np.ndarray, int]:
    """Needs internet: the audio service the user picked, or Edge's free voices."""
    from trinity import audio_service

    if audio_service.speaks():
        try:
            audio, sr = audio_service.speak(text)
            return tight(audio, sr), sr
        except audio_service.ServiceError as exc:
            logger.warning("%s; using the free voice", exc)

    import edge_tts
    import soundfile as sf

    async def grab() -> bytes:
        buf = b""
        async for chunk in edge_tts.Communicate(
            text,
            HINDI_VOICE if is_hindi(text) else voice or VOICE,
            rate=rate(is_hindi(text), speed),
            pitch=PITCH,
        ).stream():
            if chunk["type"] == "audio":
                buf += chunk["data"]
        return buf

    data, sr = sf.read(io.BytesIO(asyncio.run(grab())), dtype="float32")
    return fx(tight(data, sr), sr), sr


def wav_bytes(
    audio: np.ndarray, sr: int, fmt: str = "WAV", subtype: str | None = None
) -> bytes:
    import soundfile as sf

    out = io.BytesIO()
    sf.write(out, audio, sr, format=fmt, subtype=subtype)
    return out.getvalue()


if __name__ == "__main__":
    import sys

    sr = 24000
    tone = np.sin(2 * np.pi * 220 * np.arange(sr) / sr).astype(np.float32) * 0.5
    y = fx(tone, sr)
    assert (
        y.shape == tone.shape and np.max(np.abs(y)) <= 0.91 and not np.allclose(y, tone)
    )
    assert np.allclose(fx(tone, sr, 0), tone)
    assert is_hindi("Haan, sir, Vishal sir ne kiya hai. Koi aur baat?")
    assert is_hindi(
        "Aaj Hyderabad mein clear sky hai, temperature 23.7°C aur feels like 24.9°C."
    )
    assert is_hindi("नमस्ते सर")
    assert not is_hindi("It's 12:26 AM. Your latest email is from GitHub.")
    assert not is_hindi("Open my email and read the latest message to me.")
    print("trinity fx ok")
    if len(sys.argv) > 1:  # python -m trinity.trinity_voice out.wav "text"
        a, r = synth(
            sys.argv[2] if len(sys.argv) > 2 else "I am Trinity. How can I help, sir?"
        )
        open(sys.argv[1], "wb").write(wav_bytes(a, r))
        print("wrote", sys.argv[1])
