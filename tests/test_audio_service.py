"""Each audio service gets the request its own documentation asks for."""

import base64
import io
import wave

import httpx
import numpy as np
import pytest

from trinity import audio_service as a

QUIET = np.zeros(1600, np.float32)
TONE = (np.sin(np.arange(2400) / 8) * 9000).astype("<i2").tobytes()
SECRET = "sk-very-secret-1"


def _wav(pcm=TONE, rate=24000):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


@pytest.fixture
def web(monkeypatch):
    """What was sent, and what comes back."""
    for name in (*a.SETTINGS, *(s.key_name for s in a.SERVICES.values())):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(a, "_OFF", {})
    monkeypatch.setattr(a, "_FOUND", {})
    sent, replies = [], []

    def answer(request):
        request.read()
        sent.append(request)
        return replies.pop(0) if len(replies) > 1 else replies[0]

    client = httpx.Client(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(a.httpx, "post", client.post)
    monkeypatch.setattr(a.httpx, "get", client.get)
    return sent, replies


def _use(monkeypatch, name, what="HEAR"):
    monkeypatch.setenv(a.SERVICES[name].key_name, SECRET)
    monkeypatch.setenv(f"TRINITY_{what}_WITH", name)
    if name == "custom":
        monkeypatch.setenv("TRINITY_AUDIO_BASE", "https://voice.example/v1/")


HEARING = {
    "fish": ("api.fish.audio/v1/asr", {"text": "नमस्ते"}, "Bearer", b'name="audio"'),
    "elevenlabs": (
        "api.elevenlabs.io/v1/speech-to-text",
        {"text": "नमस्ते"},
        "",
        b"scribe_v3",
    ),
    "sarvam": (
        "api.sarvam.ai/speech-to-text",
        {"transcript": "नमस्ते"},
        "",
        b"saaras:v4",
    ),
    "deepgram": (
        "api.deepgram.com/v1/listen",
        {"results": {"channels": [{"alternatives": [{"transcript": "नमस्ते"}]}]}},
        "Token",
        b"RIFF",
    ),
    "groq": (
        "api.groq.com/openai/v1/audio/transcriptions",
        {"text": "नमस्ते"},
        "Bearer",
        b"whisper-large-v3",
    ),
    "openai": (
        "api.openai.com/v1/audio/transcriptions",
        {"text": "नमस्ते"},
        "Bearer",
        b"gpt-transcribe",
    ),
    "nvidia": (
        "integrate.api.nvidia.com/v1/chat/completions",
        {"choices": [{"message": {"content": "नमस्ते"}}]},
        "Bearer",
        b"data:audio/wav;base64,UklGR",
    ),
    "custom": (
        "voice.example/v1/audio/transcriptions",
        {"text": "नमस्ते"},
        "Bearer",
        b"whisper-1",
    ),
}


def test_every_service_that_hears_is_tested():
    assert set(HEARING) == {n for n, s in a.SERVICES.items() if s.hear}


@pytest.mark.parametrize("name", HEARING)
def test_hearing(web, monkeypatch, name):
    sent, replies = web
    where, reply, scheme, inside = HEARING[name]
    _use(monkeypatch, name)
    replies.append(httpx.Response(200, json=reply))
    assert a.hear(QUIET) == "नमस्ते"
    r = sent[0]
    assert where in str(r.url) and inside in r.content
    assert name == "nvidia" or b"RIFF" in r.content
    header = {"elevenlabs": "xi-api-key", "sarvam": "api-subscription-key"}
    got = r.headers[header.get(name, "authorization")]
    assert got == f"{scheme} {SECRET}".strip()
    if name == "fish":  # the model goes in a header, or the old one is billed
        assert r.headers["model"] == "transcribe-2-pro"
    if name == "deepgram":
        assert r.url.params["language"] == "multi"
        assert r.headers["content-type"] == "audio/wav"


def test_spoken_hindi_taken_for_urdu_is_asked_again_as_hindi(web, monkeypatch):
    sent, replies = web
    _use(monkeypatch, "fish")
    replies += [httpx.Response(200, json={"text": t}) for t in ("کروم کھولو", "क्रोम खोलो")]
    assert a.hear(QUIET) == "क्रोम खोलो"
    assert b'name="language"' not in sent[0].content
    assert b'name="language"' in sent[1].content


SPEAKING = {
    "fish": ("api.fish.audio/v1/tts", httpx.Response(200, content=TONE)),
    "elevenlabs": ("/text-to-speech/v1/stream", httpx.Response(200, content=TONE)),
    "sarvam": (
        "api.sarvam.ai/text-to-speech",
        httpx.Response(200, json={"audios": [base64.b64encode(_wav()).decode()]}),
    ),
    "custom": ("voice.example/v1/audio/speech", httpx.Response(200, content=_wav())),
}


def test_every_service_that_speaks_is_tested():
    assert set(SPEAKING) == {n for n, s in a.SERVICES.items() if s.speak}


@pytest.mark.parametrize("name", SPEAKING)
def test_speaking(web, monkeypatch, name):
    sent, replies = web
    where, reply = SPEAKING[name]
    _use(monkeypatch, name, "SPEAK")
    monkeypatch.setenv("TRINITY_VOICE_ID", "v1")
    replies.append(reply)
    audio, rate = a.speak("नमस्ते")
    assert rate == 24000 and len(audio) == 2400 and 0.2 < abs(audio).max() < 0.4
    assert where in str(sent[0].url)
    assert name == "elevenlabs" or b"v1" in sent[0].content


def test_fish_speaks_free_without_a_voice_id(web, monkeypatch):
    sent, replies = web
    _use(monkeypatch, "fish", "SPEAK")
    replies.append(httpx.Response(200, content=TONE))
    a.speak("hi")
    assert sent[0].headers["model"] == "s3-pro-free"
    assert b"reference_id" not in sent[0].content


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(401, text=SECRET),
        httpx.Response(402, text="no credit"),
        httpx.Response(200, text=f"not json {SECRET}"),
        httpx.Response(200, json=[SECRET]),
    ],
)
def test_a_failure_leaks_nothing(web, monkeypatch, reply):
    _use(monkeypatch, "fish")
    web[1].append(reply)
    with pytest.raises(a.ServiceError) as e:
        a.hear(QUIET)
    assert SECRET not in str(e.value) and e.value.__cause__ is None
    if reply.status_code in (401, 402):
        assert a.hears() == ""  # it rests, and this PC hears meanwhile
        a.forget_failures()
        assert a.hears() == "fish"


def test_nothing_is_on_until_the_user_picks_it(web, monkeypatch):
    monkeypatch.setenv("FISH_API_KEY", SECRET)
    assert a.hears() == a.speaks() == ""
    monkeypatch.setenv("TRINITY_SPEAK_WITH", "deepgram")  # it has no voice
    monkeypatch.setenv("DEEPGRAM_API_KEY", SECRET)
    assert a.speaks() == ""


@pytest.mark.parametrize(
    ("base", "ok"),
    [
        ("https://voice.example/v1", True),
        ("http://127.0.0.1:9000/v1", True),
        ("http://voice.example/v1", False),  # the key and speech, in the open
        ("file:///c:/x", False),
        ("", False),
    ],
)
def test_the_custom_address(web, monkeypatch, base, ok):
    monkeypatch.setenv("TRINITY_AUDIO_BASE", base)
    monkeypatch.setenv("TRINITY_HEAR_WITH", "custom")
    assert bool(a.hears()) == ok


def test_the_voice_and_the_ears_fall_back(monkeypatch):
    desktop = pytest.importorskip("trinity.trinity_desktop")
    monkeypatch.setattr(a, "hears", lambda: "fish")

    def down(*_a):
        raise a.ServiceError("fish: HTTP 500")

    monkeypatch.setattr(a, "hear", down)
    monkeypatch.setenv("TRINITY_STT_LANGUAGE", "hi")

    class Local:
        def transcribe(self, *_a, **_k):
            return [type("S", (), {"text": "यहीं सुना"})()], None

    assert desktop.transcribe(Local(), QUIET) == "यहीं सुना"
    monkeypatch.setattr(a, "hear", lambda *_a: pytest.fail("sent"))
    assert desktop.transcribe(Local(), QUIET, private=True) == "यहीं सुना"


def test_a_good_key_with_no_credit_is_told_when_it_is_saved(web, monkeypatch):
    _use(monkeypatch, "fish")
    web[1].append(httpx.Response(402))
    assert a.try_out("fish") == "no credit left in the account"
    assert a.TROUBLE["fish"] and a.hears() == ""
    a.forget_failures()
    web[1][:] = [httpx.Response(200, json={"text": ""})]  # silence: it works
    assert a.try_out("fish") == ""


def test_nvidia_hears_english_and_this_pc_hears_hindi(monkeypatch):
    desktop = pytest.importorskip("trinity.trinity_desktop")
    monkeypatch.delenv("TRINITY_STT_LANGUAGE", raising=False)
    monkeypatch.setattr(a, "hears", lambda: "nvidia")
    monkeypatch.setattr(a, "hear", lambda *_a: "open notepad")

    class Local:
        def __init__(self, lang):
            self.lang = lang

        def detect_language(self, _audio):
            return self.lang, 1.0, [(self.lang, 1.0)]

        def transcribe(self, *_a, **_k):
            return [type("S", (), {"text": "यहीं सुना"})()], None

    assert desktop.transcribe(Local("en"), QUIET) == "open notepad"
    assert desktop.transcribe(Local("hi"), QUIET) == "यहीं सुना"


def test_a_quiet_microphone_is_brought_up_and_silence_is_not():
    desktop = pytest.importorskip("trinity.trinity_desktop")
    assert abs(desktop.louder(np.array([0.03, -0.01], np.float32))).max() > 0.6
    assert abs(desktop.louder(np.full(9, 0.0005, np.float32))).max() < 0.001
    assert abs(desktop.louder(np.array([0.9], np.float32))).max() < 1
