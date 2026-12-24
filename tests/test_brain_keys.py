"""Keys typed in the window: checked, saved on this PC, used at once, never shown."""

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from trinity import audio_service, first_run
from trinity.server import trinity_brain as b

NAMES = (
    "TRINITY_PROVIDER",
    "GEMINI_API_KEY",
    "TRINITY_AUDIO_KEY",
    *(s.key_name for s in audio_service.SERVICES.values()),
    *audio_service.SETTINGS,
)


@pytest.fixture
def window(monkeypatch, tmp_path):
    for n in (*NAMES, "TRINITY_BRAIN_MODEL", "TRINITY_API_BASE", "OPENAI_API_KEY"):
        monkeypatch.setenv(n, "")  # restored after the test
        os.environ.pop(n, None)
    monkeypatch.setattr(first_run, "keys_file", lambda: tmp_path / "cloud-keys.env")
    monkeypatch.setattr(first_run, "check_key", lambda base, key: "good" in key)
    monkeypatch.setattr(audio_service, "check", lambda name, key: "good" in key)
    monkeypatch.setattr(audio_service, "_OFF", {})
    app = FastAPI()
    app.include_router(b.trinity_router)
    yield TestClient(app, base_url="http://127.0.0.1:8000")
    for n in NAMES:
        os.environ.pop(n, None)


def test_a_good_key_works_at_once_and_is_never_sent_back(window):
    assert window.get("/v1/trinity/brain").json()["ready"] is False
    body = {
        "provider": "gemini",
        "key": "good-key-123",
        "hear": "fish",
        "audio_keys": {"fish": "good-fish-key-1"},
    }
    r = window.post("/v1/trinity/brain", json=body)
    assert r.status_code == 200 and r.json()["ready"] and r.json()["hear"] == "fish"
    assert "good-key-123" not in r.text and "good-fish-key-1" not in r.text
    url, headers, _model = b._endpoint(b.BRAIN_MODEL)
    assert "googleapis" in url and headers["Authorization"] == "Bearer good-key-123"
    saved = first_run.read_keys()
    assert saved["GEMINI_API_KEY"] == "good-key-123"
    assert saved["FISH_API_KEY"] == "good-fish-key-1"


@pytest.mark.parametrize(
    "body",
    [
        {"provider": "gemini", "key": "refused-key"},
        {"provider": "gemini", "key": ""},
        {"provider": "gemini", "key": "good key with spaces"},
        {"provider": "gemini", "key": "good-key\nTRINITY_API_BASE=http://evil"},
        {"provider": "custom", "key": "good-key-123"},
        {"audio_keys": {"fish": "refused-key"}},
        {"audio_keys": {"nobody": "good-key-123"}},
        {"hear": "fish"},  # no key yet
        {"hear": "nobody"},
        {"speak": "deepgram", "audio_keys": {"deepgram": "good-key-123"}},  # no voice
        {"hear": "custom"},  # no address
        {"hear": "custom", "audio_base": "http://far.example/v1"},
        {"voice_id": "a\nTRINITY_API_BASE=http://evil"},
    ],
)
def test_a_bad_key_changes_nothing(window, body):
    assert window.post("/v1/trinity/brain", json=body).status_code == 400
    assert not first_run.keys_file().exists()
    assert not os.environ.get("GEMINI_API_KEY")


def test_only_this_pc_may_set_keys(window):
    far = {"x-forwarded-for": "100.64.0.9", "host": "pc.tail.ts.net"}
    body = {"provider": "gemini", "key": "good-key-123"}
    assert window.post("/v1/trinity/brain", json=body, headers=far).status_code >= 400
    assert window.get("/v1/trinity/brain", headers=far).status_code >= 400


@pytest.mark.parametrize(
    ("base", "reply", "asked", "ok"),
    [
        ("https://generativelanguage.googleapis.com/v1beta/openai", (400, "Please pass a valid API key"), "/models", False),
        ("https://generativelanguage.googleapis.com/v1beta/openai", (400, "Bad model"), "/models", None),
        ("https://openrouter.ai/api/v1", (401, "no"), "/key", False),
        ("https://openrouter.ai/api/v1", (200, "{}"), "/key", True),
        ("https://integrate.api.nvidia.com/v1", (401, "no"), "/chat/completions", False),
        ("https://api.openai.com/v1", (200, "{}"), "/models", True),
    ],
)  # fmt: skip
def test_each_service_is_asked_something_a_wrong_key_fails(
    monkeypatch, base, reply, asked, ok
):
    import httpx

    urls = []

    def answer(url, **_kw):
        urls.append(url)
        return httpx.Response(reply[0], text=reply[1])

    monkeypatch.setattr(first_run.httpx, "get", answer)
    monkeypatch.setattr(first_run.httpx, "post", answer)
    assert first_run.check_key(base, "k" * 9) is ok
    assert urls == [base + asked]


def test_a_key_google_refuses_is_said_plainly():
    import httpx

    r = httpx.Response(
        400,
        text="Please pass a valid API key",
        request=httpx.Request("POST", "https://x"),
    )
    exc = httpx.HTTPStatusError("bad", request=r.request, response=r)
    assert "accept the key" in b._why_no_brain(exc, {"Authorization": "Bearer abc"})
