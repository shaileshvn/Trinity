"""Many AI keys: the next takes over by itself, and hard work goes to the strongest."""

import json

import httpx
import pytest

from trinity import nap
from trinity.server import keyring as k
from trinity.server import trinity_brain as b


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    for name in ("TRINITY_KEYS", "TRINITY_API_BASE", "TRINITY_BRAIN_MODEL", "TRINITY_API_KEY", "OPENAI_API_KEY",
                 "ANTHROPIC_API_KEY", "ZAI_API_KEY", "DEEPSEEK_API_KEY", "OPENROUTER_API_KEY"):  # fmt: skip
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TRINITY_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "g" * 20)
    monkeypatch.setenv("NVIDIA_API_KEY", "n" * 20)
    saved = {}
    from trinity import first_run

    monkeypatch.setattr(first_run, "read_keys", lambda: dict(saved))
    monkeypatch.setattr(first_run, "write_keys", lambda v: saved.update(v))
    monkeypatch.setattr(k, "check", lambda base, key, model: "")
    k.forget_rests()
    return saved


def error(status, text=""):
    r = httpx.Response(status, text=text, request=httpx.Request("POST", "https://x"))
    return httpx.HTTPStatusError("x", request=r.request, response=r)


def names(**kw):
    return [(r["provider"], r["model"]) for r in k.routes(**kw)]


def test_the_main_ai_first_then_every_other_key():
    assert names() == [
        ("gemini", "gemini-3.1-flash-lite"),
        ("gemini", "gemini-3.5-flash-lite"),
        ("nvidia", "nvidia/nemotron-3.5-super-vl-120b-a12b"),
        ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b"),
    ]


def test_hard_work_starts_with_the_strongest():
    assert names(hard=True)[0] == ("gemini", "gemini-3.1-pro-preview")
    assert names(hard=True)[-4:] == names()
    assert k.needs_thinking("think step by step and compare these two plans")
    assert k.needs_thinking("इसे विस्तार से समझाओ")
    assert not k.needs_thinking("open YouTube") and not k.needs_thinking(
        "what time is it"
    )


@pytest.mark.parametrize(
    ("failure", "left"),
    [
        (
            error(429, "quota exceeded for the day"),
            "gemini-3.5-flash-lite",
        ),  # that model only
        (error(401), "nvidia/nemotron-3.5-super-vl-120b-a12b"),  # the whole key
        (error(402), "nvidia/nemotron-3.5-super-vl-120b-a12b"),
        (error(400, "API key not valid"), "nvidia/nemotron-3.5-super-vl-120b-a12b"),
        (error(503), "gemini-3.5-flash-lite"),
        (httpx.ConnectError("down"), "gemini-3.5-flash-lite"),
    ],
)
def test_a_key_that_is_used_up_or_refused_is_passed_over(failure, left):
    k.failed(k.routes()[0], failure)
    assert k.routes()[0]["model"] == left
    assert b._endpoint(b.BRAIN_MODEL)[2] == left  # Pilot, looking and reports follow


def test_when_all_rest_she_still_tries_rather_than_give_up():
    for r in k.routes():
        k.failed(r, error(429))
    assert names()[0] == ("gemini", "gemini-3.1-flash-lite")
    for key in k.overview():  # every key refused: nothing is left to ask
        k.rest(key["id"], 60, "refused")
    assert k.routes() == []


def test_more_keys_are_saved_tried_and_never_shown(keys, monkeypatch):
    k.add("gemini", "second-gemini-key-0001")
    k.add(
        "custom",
        "groq-key-000000000001",
        name="Groq",
        base="https://api.groq.com/openai/v1",
        model="llama-4",
    )
    assert [r["provider"] for r in k.routes()] == ["gemini"] * 4 + ["nvidia"] * 2 + [
        "custom"
    ]
    assert k.routes()[-1]["url"] == "https://api.groq.com/openai/v1/chat/completions"
    seen = json.dumps(k.overview())
    assert (
        "0001" in seen
        and "second-gemini" not in seen
        and "groq-key" not in seen
        and "gggg" in seen
    )
    assert [o["name"] for o in k.overview() if o["provider"] == "custom"] == ["Groq"]
    with pytest.raises(ValueError, match="already saved"):
        k.add("gemini", "second-gemini-key-0001")
    monkeypatch.setattr(
        k, "check", lambda base, key, model: "The service refused this key."
    )
    with pytest.raises(ValueError, match="refused"):
        k.add("openai", "sk-" + "x" * 30)
    assert len(json.loads(keys["TRINITY_KEYS"])) == 2  # the refused one isn't saved
    k.remove(json.loads(keys["TRINITY_KEYS"])[0]["id"])
    assert len(json.loads(keys["TRINITY_KEYS"])) == 1


@pytest.mark.parametrize(
    ("base", "model", "why"),
    [
        ("http://evil.example/v1", "m", "https"),
        ("https://user:pw@x.com/v1", "m", "https"),
        ("file:///c:/keys", "m", "https"),
        ("https://api.x.com/v1", "", "model"),
        ("https://api.x.com/v1", "a b; rm", "model"),
    ],
)
def test_a_custom_service_needs_a_real_address_and_model(base, model, why):
    with pytest.raises(ValueError, match=why):
        k.add("custom", "k" * 20, base=base, model=model)


def test_the_relay_moves_on_at_once_and_says_when_all_are_used_up(monkeypatch):
    asked = []

    def stream(messages, own, model, *a, **kw):
        asked.append(model)
        if "gemini" in model:
            raise error(429)
        yield "Hi."
        return {"content": "Hi."}

    monkeypatch.setattr(b, "_chat_stream", stream)
    assert "".join(b._relay([{"role": "user", "content": "hi"}], False, None)) == "Hi."
    assert asked == [
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash-lite",
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
    ]
    asked.clear()
    assert "".join(b._relay([{"role": "user", "content": "hi"}], False, None)) == "Hi."
    assert asked == [
        "nvidia/nemotron-3.5-super-vl-120b-a12b"
    ]  # Gemini rests: no time lost on it

    def none(messages, own, model, *a, **kw):
        raise error(429)
        yield

    monkeypatch.setattr(b, "_chat_stream", none)
    with pytest.raises(b._NoBrain, match="reached their limit"):
        list(b._relay([{"role": "user", "content": "hi"}], False, None))


# -- "go to sleep" is said to her, not to the PC ------------------------------------------


@pytest.mark.parametrize(
    ("said", "hers"),
    [
        (
            "so I want that system status checked. I am fully operational. Hey Trinity, go to sleep.",
            True,
        ),
        ("system status checked I am fully operational hey Trinity go to sleep", True),
        ("Hey Trinity, go to sleep", True),
        ("put the PC to sleep", False),
        ("Trinity put the computer to sleep", False),
        ("पीसी को स्लीप कर दो", False),
    ],
)
def test_sleep_means_her_unless_the_pc_is_named(said, hers, tmp_path, monkeypatch):
    from trinity.server import assistant_tools

    monkeypatch.setattr(nap, "get_config_dir", lambda: tmp_path)
    assert (nap.heard(said)[0] == "sleep") == hers
    out = assistant_tools.run("power", {"action": "sleep"}, said)
    assert ("final" in out and nap.asleep()) if hers else out.get("action") == "power"
