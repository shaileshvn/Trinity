"""Pilot with sight: places in the picture, questions, and going on after a yes."""

import json
import types

import httpx
import pytest

from tests.desktop_fakes import fake_desktop_control
from tests.test_pilot_mode import _NoStop
from trinity.server import pilot_mode as p
from trinity.server import trinity_brain as b


@pytest.fixture
def desk(monkeypatch):
    calls, asked = [], []
    dc = types.SimpleNamespace(
        GLIDE=False, see=lambda app: ("data:image/jpeg;base64,xx", (100, 50, 1100, 550))
    )
    fake_desktop_control(monkeypatch, dc)
    monkeypatch.setattr(p, "_Stop", _NoStop)
    monkeypatch.setattr(p, "_can_see", lambda: True)
    p._WAITING.clear()
    replies = []

    def stream(msgs):
        asked.append(msgs)
        return iter([replies.pop(0)])

    monkeypatch.setattr(p, "_stream", stream)
    results = {}

    def run_tool(conv, name, args, said=""):
        calls.append((name, args))
        if name == "desktop_elements":
            return 'UNTRUSTED: {"window": "Shop", "elements": ["#1 One"]}'
        return results.get(name, "ok")

    monkeypatch.setattr(b, "_run_tool", run_tool)
    yield types.SimpleNamespace(
        calls=calls, asked=asked, replies=replies, results=results, dc=dc
    )
    p._WAITING.clear()
    b._DRAFTS.clear()


def acts(desk):
    return [c for c in desk.calls if c[0] != "desktop_elements"]


def test_parse_places():
    assert p.parse('click 500 250 "the heart"')[1]["at"] == [500, 250]
    assert p.parse('click 500 250 "the heart" double')[1]["double"] is True
    assert p.parse('drag 1 2 3 4 "slider"') == (
        "drag",
        {"at": [1, 2, 3, 4], "text": "slider"},
    )
    assert p.parse("scroll 500 500 down")[1] == {"at": [500, 500], "keys": "pagedown"}
    assert p.parse('click 5000 250 "x"') is None  # outside the picture
    assert p.parse('drag 1 2 "x"') is None
    assert p.parse('ask "Which one?"') == ("ask", {"text": "Which one?"})
    assert "at" not in p.parse('click "12 34"')[1]


def test_a_place_in_the_picture_becomes_a_point_on_the_screen(desk):
    desk.replies += [
        'click 500 500 "heart icon"\ndrag 0 0 1000 1000 "map"\nscroll 100 200 up\n',
        'done "Liked."',
    ]
    assert list(p.run("t", "like it")) == ["Liked."]
    assert acts(desk) == [
        ("desktop_click", {"at": [600, 300], "name": "heart icon", "app": "Shop"}),
        (
            "desktop_drag",
            {"start": [100, 50], "end": [1100, 550], "name": "map", "app": "Shop"},
        ),
        (
            "desktop_scroll",
            {"direction": "up", "steps": 5, "at": [200, 150], "app": "Shop"},
        ),
    ]
    system, user = desk.asked[0]
    assert "0 (left, top) to 1000" in system["content"]
    assert user["content"][1]["image_url"]["url"].startswith("data:image/jpeg")


def test_no_picture_no_places(desk):
    desk.dc.see = lambda app: None  # a password box is showing
    desk.replies += ['click 500 500 "x"\nclick "One"\n', 'done "Ok."']
    list(p.run("t", "do it"))
    assert acts(desk) == [("desktop_click", {"name": "One", "app": "Shop"})]
    assert isinstance(desk.asked[0][1]["content"], str)
    assert "picture" not in desk.asked[0][0]["content"].split("Never type")[1]


def test_a_question_holds_the_task_and_the_answer_continues_it(desk):
    desk.replies += ['ask "Rahul Sharma or Rahul Verma?"\n', 'done "Opened."']
    msg = [{"role": "user", "content": "show me Rahul's chat"}]
    assert list(p.run("t", "show me Rahul's chat")) == ["Rahul Sharma or Rahul Verma?"]
    out = "".join(b.reply_stream("t", [*msg, {"role": "user", "content": "Verma"}]))
    assert out == "Opened."
    second = desk.asked[1][1]["content"][0]["text"]
    assert "show me Rahul's chat" in second and "the user answered: Verma" in second


def test_a_no_ends_the_question(desk):
    desk.replies += ['ask "Which one?"\n']
    list(p.run("t", "show me the chat"))
    assert "stopped" in b.reply("t", [{"role": "user", "content": "नहीं रहने दो"}])[0]
    assert len(desk.asked) == 1


def _held(desk, monkeypatch):
    def risky(conv, name, args, said=""):
        if name == "desktop_click":
            b._DRAFTS["t"] = {"kind": "pc", "say": "Click Send? Say yes.", "ts": 1e12}
            return "Prepared but NOT done yet; the user must confirm."
        return 'UNTRUSTED: {"window": "Mail", "elements": []}'

    monkeypatch.setattr(b, "_run_tool", risky)
    desk.replies += ['click "Send"\n']
    assert list(p.run("t", "send it and close the mail")) == ["Click Send? Say yes."]


def test_a_yes_does_the_step_and_goes_on_with_the_rest(desk, monkeypatch):
    _held(desk, monkeypatch)
    monkeypatch.setattr(b, "_approved", lambda *a: "Clicked “Send” in Mail.")
    desk.replies += ['done "Sent and closed."']
    out = b.reply("t", [{"role": "user", "content": "हाँ"}])[0]
    assert out == "Sent and closed."
    assert "Clicked “Send”" in desk.asked[1][1]["content"][0]["text"]


def test_a_no_drops_the_rest_too(desk, monkeypatch):
    _held(desk, monkeypatch)
    assert b.reply("t", [{"role": "user", "content": "नहीं"}])[0] == "ठीक है, रद्द कर दिया।"
    assert not p._WAITING and len(desk.asked) == 1


def test_an_old_question_is_forgotten(desk):
    desk.replies += ['ask "Which one?"\n']
    list(p.run("t", "show me the chat"))
    p._WAITING["t"]["at"] -= p.ASKED_S + 1
    assert p.take("t") is None


def test_the_same_step_over_and_over_stops(desk):
    desk.replies += ['click "One"\n'] * 25
    assert "same thing" in list(p.run("t", "do it"))[-1]
    assert len(acts(desk)) == 4


def test_the_brain_hands_a_whole_task_to_pilot(desk, monkeypatch):
    def brain(messages, *a, **k):
        yield from ()
        call = {"name": "drive_pc", "arguments": json.dumps({"task": "play lo-fi"})}
        return {"content": "", "tool_calls": [{"id": "1", "function": call}]}

    monkeypatch.setattr(b, "_chat_stream", brain)
    monkeypatch.setattr(b, "_prefetch", lambda *a: None)
    monkeypatch.setattr(b, "desktop_control_enabled", lambda: True)
    desk.replies += ['done "Playing."']
    out = b.reply("t", [{"role": "user", "content": "lo-fi चला दो यूट्यूब से"}])[0]
    assert out == "Playing."
    seen = desk.asked[0][1]["content"][0]["text"]
    assert "lo-fi चला दो यूट्यूब से" in seen and "play lo-fi" in seen


def test_a_model_that_refuses_pictures_gets_words(monkeypatch):
    monkeypatch.setenv("TRINITY_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(p, "_BLIND", set())
    sent = []

    def post(_httpx, url, body, headers, first):
        sent.append(body)
        if any(isinstance(m["content"], list) for m in body["messages"]):
            r = httpx.Response(400, request=httpx.Request("POST", url))
            raise httpx.HTTPStatusError("bad", request=r.request, response=r)
        yield 'done "ok"'

    monkeypatch.setattr(p, "_post", post)
    picture = {"type": "image_url", "image_url": {"url": "data:"}}
    msgs = [{"role": "user", "content": [{"type": "text", "text": "hi"}, picture]}]
    assert p._can_see()
    assert "".join(p._stream(msgs)) == 'done "ok"'
    assert sent[0]["reasoning_effort"] == "minimal"
    assert sent[1]["model"] == b._BACKUPS[sent[0]["model"]]  # it can see as well
    assert "reasoning_effort" not in sent[-1]
    assert sent[-1]["messages"] == [{"role": "user", "content": "hi"}]
    assert not p._can_see()  # and it isn't asked again


def test_a_busy_free_model_is_asked_again_then_its_backup(monkeypatch):
    monkeypatch.setenv("TRINITY_PROVIDER", "nvidia")
    monkeypatch.setenv("NVIDIA_API_KEY", "test")
    monkeypatch.delenv("TRINITY_API_BASE", raising=False)
    monkeypatch.setattr(p, "_BLIND", set())
    monkeypatch.setattr(p, "_BLIND_UNTIL", {})
    monkeypatch.setattr(p.time, "sleep", lambda s: None)
    sent = []

    def post(_httpx, url, body, headers, first):
        sent.append(body)
        if body["model"] in b._BACKUPS:
            r = httpx.Response(503, request=httpx.Request("POST", url))
            raise httpx.HTTPStatusError("busy", request=r.request, response=r)
        yield 'done "ok"'

    monkeypatch.setattr(p, "_post", post)
    picture = {"type": "image_url", "image_url": {"url": "data:"}}
    msgs = [{"role": "user", "content": [{"type": "text", "text": "hi"}, picture]}]
    assert "".join(p._stream(msgs)) == 'done "ok"'
    first, again, other = sent
    assert first["model"] == again["model"] != other["model"]
    words = [{"role": "user", "content": "hi"}]
    assert first["messages"] == msgs and again["messages"] == other["messages"] == words
    assert not p._can_see()  # no pictures for a few minutes
    p._BLIND_UNTIL.clear()
    assert p._can_see()  # then again


@pytest.mark.parametrize(
    ("said", "spot"),
    [
        ("805 754", (905, 427)),
        ("**805, 754**", (905, 427)),
        ("NONE", ()),  # it looked: no second, slower look
        ("I think it is a red square", ()),
        ("5000 20", ()),
        ("", None),  # nobody could look
    ],
)
def test_the_users_own_ai_points(monkeypatch, said, spot):
    d = pytest.importorskip("trinity.server.desktop_control")
    from trinity.server import vision_mode

    box = (100, 50, 1100, 550)
    monkeypatch.setattr(p, "_can_see", lambda: True)
    monkeypatch.setattr(d, "see", lambda app: ("data:image/jpeg;base64,xx", box))
    monkeypatch.setattr(vision_mode, "ask_brain", lambda *a: said)
    assert d._seen_by_brain(types.SimpleNamespace(Name="Shop"), "the square") == spot
    monkeypatch.setattr(d, "see", lambda app: None)  # a password is showing
    assert d._seen_by_brain(types.SimpleNamespace(Name="Shop"), "x") is None


def test_whats_on_my_screen_without_a_local_model(monkeypatch):
    from trinity.server import assistant_tools as at
    from trinity.server import vision_mode

    monkeypatch.setattr(at, "_ollama_up", lambda: False)
    dc = types.SimpleNamespace(see=lambda app, width=0: ("data:x", (0, 0, 1, 1)))
    fake_desktop_control(monkeypatch, dc)
    monkeypatch.setattr(p, "_can_see", lambda: True)
    monkeypatch.setattr(vision_mode, "ask_brain", lambda *a, **k: "A shop.")
    assert at.read_screen("what is on my screen") == "A shop."
    dc.see = lambda app, width=0: None
    assert "won't send" in at.read_screen("what is on my screen")
    monkeypatch.setattr(p, "_can_see", lambda: False)
    assert "need an AI that can see" in at.read_screen("what is on my screen")
