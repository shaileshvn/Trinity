
"""TRINITY_PROVIDER sends the voice brain straight to a provider instead of OmniRoute."""

import pytest

from trinity.server import trinity_brain as b


def test_default_is_omniroute(monkeypatch):
    monkeypatch.delenv("TRINITY_PROVIDER", raising=False)
    url, headers, model = b._endpoint(b.CLOUD_MODEL)
    assert url == f"{b.OMNIROUTE}/v1/chat/completions"
    assert headers == {} and model == b.CLOUD_MODEL


def test_each_provider_gets_its_url_key_and_model(monkeypatch):
    for name, (base, key_name, default) in b.PROVIDERS.items():
        if name == "custom":
            continue
        monkeypatch.setenv("TRINITY_PROVIDER", name.upper())
        monkeypatch.setenv(key_name, "test-key")
        url, headers, model = b._endpoint(b.CLOUD_MODEL)
        assert url == f"{base}/chat/completions"
        assert headers == {"Authorization": "Bearer test-key"}
        assert model == default
        assert b._endpoint("my-model")[2] == "my-model"  # TRINITY_BRAIN_MODEL wins


def test_custom_provider_uses_its_base(monkeypatch):
    monkeypatch.setenv("TRINITY_PROVIDER", "custom")
    monkeypatch.setenv("TRINITY_API_BASE", "https://llm.example/v1/")
    monkeypatch.setenv("TRINITY_API_KEY", "k")
    assert b._endpoint("m")[0] == "https://llm.example/v1/chat/completions"


def test_nvidia_endpoint_maps_omniroute_alias_and_prefix(monkeypatch):
    monkeypatch.setenv("TRINITY_PROVIDER", "nvidia")
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key")
    # (a) "trinity-free" maps to provider default even when CLOUD_MODEL is overridden.
    monkeypatch.setattr(b, "CLOUD_MODEL", "custom-combo")
    assert b._endpoint("trinity-free")[2] == b.PROVIDERS["nvidia"][2]
    # (b) 2+ slash OmniRoute-prefixed NIM id drops leading "nvidia/".
    assert b._endpoint("nvidia/qwen/qwen4-35b-a3b")[2] == "qwen/qwen4-35b-a3b"
    # (c) 1-slash NVIDIA id stays unchanged.
    assert (
        b._endpoint("nvidia/nemotron-3.5-lightning-30b-a3b")[2]
        == "nvidia/nemotron-3.5-lightning-30b-a3b"
    )
    # (d) With TRINITY_PROVIDER unset (OmniRoute), pass model through untouched.
    monkeypatch.delenv("TRINITY_PROVIDER", raising=False)
    assert b._endpoint("trinity-free")[2] == "trinity-free"
    assert b._endpoint("nvidia/qwen/qwen4-35b-a3b")[2] == "nvidia/qwen/qwen4-35b-a3b"
    # (e) Another provider (openrouter) does NOT strip leading "nvidia/".
    monkeypatch.setenv("TRINITY_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    assert b._endpoint("nvidia/x/y")[2] == "nvidia/x/y"


def test_paid_providers_that_refuse_a_temperature_never_get_one(monkeypatch):
    sent = {}

    def fake_stream(method, url, **kw):
        sent.update(kw["json"])
        raise b.httpx.ConnectError("stop here")

    monkeypatch.setattr(b.httpx, "stream", fake_stream)
    monkeypatch.setattr(b, "_local", lambda *a, **k: {"content": ""}, raising=False)
    for name, key in (("openai", "OPENAI_API_KEY"), ("claude", "ANTHROPIC_API_KEY")):
        sent.clear()
        monkeypatch.setenv("TRINITY_PROVIDER", name)
        monkeypatch.setenv(key, "test-key")
        try:
            list(b._chat_stream([{"role": "user", "content": "hi"}], own_browser=False))
        except b.httpx.ConnectError:
            pass
        assert sent["model"] and "temperature" not in sent


def test_a_silent_nvidia_model_hands_over_and_never_thinks(monkeypatch):
    import httpx

    from trinity.server import trinity_brain as b

    monkeypatch.setenv("TRINITY_PROVIDER", "nvidia")
    monkeypatch.setenv("NVIDIA_API_KEY", "k" * 9)
    monkeypatch.delenv("TRINITY_API_BASE", raising=False)
    asked = []

    def stream(_method, url, json, **kw):
        asked.append(json)
        if len(asked) == 1:
            raise httpx.ReadTimeout("silent")
        text = 'data: {"choices":[{"delta":{"content":"Hi."}}]}\n\ndata: [DONE]\n\n'
        client = httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, text=text))
        )
        return client.stream("POST", url)

    monkeypatch.setattr(b.httpx, "stream", stream)
    assert "".join(b._chat_stream([{"role": "user", "content": "hi"}])) == "Hi."
    assert asked[0]["model"] in b._BACKUPS
    assert asked[1]["model"] == b._BACKUPS[asked[0]["model"]]
    assert all(q["chat_template_kwargs"] == {"enable_thinking": False} for q in asked)


@pytest.mark.parametrize(
    ("said", "language"),
    [
        ("Can you hear me?", "English"),
        ("यूट्यूब खोलो", "Hindi"),
        ("mujhe batao aaj kya hai", "Hindi"),
    ],
)
def test_she_answers_in_the_language_spoken(monkeypatch, said, language):
    from trinity.server import trinity_brain as b

    monkeypatch.delenv("TRINITY_REPLY_LANGUAGE", raising=False)
    assert language in b._reply_in(said)


def _racers(monkeypatch, plan):
    """plan: model -> (seconds before it speaks, what it says or raises)."""
    import time

    from trinity.server import trinity_brain as b

    monkeypatch.setenv("TRINITY_PROVIDER", "nvidia")
    monkeypatch.setenv("NVIDIA_API_KEY", "k" * 9)
    from trinity.server import keyring

    keyring.forget_rests()
    monkeypatch.delenv("TRINITY_KEYS", raising=False)
    monkeypatch.setattr(b, "HEDGE_S", 0.05)
    first = b.PROVIDERS["nvidia"][2]
    asked, real = [], b._chat_stream

    def one(messages, own, model, *a, alone=False, **k):
        if not alone:
            return (yield from real(messages, own, model, *a, **k))
        name = "first" if b._endpoint(model)[2] == first else "backup"
        asked.append(name)
        wait, what = plan[name]
        time.sleep(wait)
        if isinstance(what, Exception):
            raise what
        yield what
        return {"content": what, "tool_calls": None}

    monkeypatch.setattr(b, "_chat_stream", one)
    return b, asked


def _ask(b):
    return "".join(b._chat_stream([{"role": "user", "content": "hi"}], True, b.CLOUD_MODEL))


def test_a_quick_first_model_answers_alone(monkeypatch):
    b, asked = _racers(monkeypatch, {"first": (0, "Best."), "backup": (0, "Other.")})
    assert _ask(b) == "Best." and asked == ["first"]


def test_a_slow_first_model_is_raced_and_stays_raced_for_a_while(monkeypatch):
    import time

    b, asked = _racers(monkeypatch, {"first": (1, "Best."), "backup": (0, "Other.")})
    t = time.time()
    assert _ask(b) == "Other." and time.time() - t < 0.6
    assert asked == ["first", "backup"]
    from trinity.server import keyring

    # the slow one is left alone for a while: the next request starts with the other
    assert [r["model"] for r in keyring.routes()] == [b._BACKUPS[b.PROVIDERS["nvidia"][2]]]


def test_a_failed_first_model_hands_over_at_once(monkeypatch):
    import httpx

    down = httpx.ConnectError("down")
    b, _ = _racers(monkeypatch, {"first": (0, down), "backup": (0, "Other.")})
    monkeypatch.setattr(b, "HEDGE_S", 60)
    assert _ask(b) == "Other."


def test_in_a_task_the_better_model_gets_longer(monkeypatch):
    plan = {"first": (0.2, "Best."), "backup": (0, "Other.")}
    b, asked = _racers(monkeypatch, plan)
    monkeypatch.setattr(b, "HEDGE_TASK_S", 2)
    task = [{"role": "user", "content": "hi"}, {"role": "tool", "content": "ok"}]
    assert "".join(b._chat_stream(task, True, b.CLOUD_MODEL)) == "Best."
    assert asked == ["first"]


def test_two_silent_models_are_reported_soon(monkeypatch):
    import time

    b, _ = _racers(monkeypatch, {"first": (3, "a"), "backup": (3, "b")})
    monkeypatch.setattr(b, "SILENT_S", 0.2)
    t = time.time()
    with pytest.raises(b._NoBrain):
        _ask(b)
    assert time.time() - t < 1.5


@pytest.mark.parametrize(
    ("said", "page"),
    [
        ("Open Windows settings and go to the display page", "display settings"),
        ("open bluetooth settings", "bluetooth settings"),
        ("ब्लूटूथ सेटिंग खोलो", "bluetooth settings"),
        ("open settings", None),
        ("open display settings and set the scale to 125 percent", None),
        ("turn off bluetooth in settings", None),
    ],
)
def test_settings_pages_open_by_name(said, page):
    from trinity.server import trinity_brain as b

    assert b._settings_page(said) == page


def test_gemini_falls_back_to_the_other_key_and_names_the_right_service(monkeypatch):
    import httpx

    from trinity.server import trinity_brain as b

    monkeypatch.setenv("TRINITY_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "g" * 9)
    monkeypatch.setenv("NVIDIA_API_KEY", "n" * 9)
    monkeypatch.delenv("TRINITY_API_BASE", raising=False)
    from trinity.server import keyring

    keyring.forget_rests()
    monkeypatch.delenv("TRINITY_KEYS", raising=False)
    asked = []

    def stream(_method, url, json, headers, **kw):
        asked.append((url.split("/")[2], json["model"], headers["Authorization"][-1]))
        ok = "nvidia" in url
        text = 'data: {"choices":[{"delta":{"content":"Hi."}}]}\n\ndata: [DONE]\n\n'
        client = httpx.Client(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(200 if ok else 429, text=text if ok else "")
            )
        )
        return client.stream("POST", url)

    monkeypatch.setattr(b.httpx, "stream", stream)
    assert "".join(b._chat_stream([{"role": "user", "content": "hi"}])) == "Hi."
    google = "generativelanguage.googleapis.com"
    assert [a[:2] for a in asked[:2]] == [
        (google, "gemini-3.1-flash-lite"),
        (google, "gemini-3.5-flash-lite"),
    ]
    assert asked[-1] == (  # the other key's own best model, not only its quick one
        "integrate.api.nvidia.com",
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "n",
    )


def test_gemini_thinks_as_little_as_each_model_allows():
    from trinity.server import trinity_brain as b

    assert b.gemini_effort("gemini-3.1-flash-lite") == "minimal"
    assert b.gemini_effort("gemini-3.8-flash") == "low"
    assert b.gemini_effort("gemini-3.1-flash-lite", "low") == "low"
