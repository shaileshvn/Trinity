"""Plain commands are done exactly as said, in order, and without the AI."""

import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from trinity.server import steps as s
from trinity.server import trinity_brain as b

DO, PLAN = s.do, s.plan


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    for d in (b._DRAFTS, b._ASKED, b._LAST_TASK, b._RUNS):
        d.clear()
    s._HERE.update(app="", at=0.0)
    monkeypatch.setattr(s, "plan", PLAN)
    monkeypatch.setattr(s, "do", lambda step, tool: pytest.fail("touched the PC"))
    monkeypatch.setattr(s, "_in_front", lambda app: False)
    monkeypatch.setattr(b, "log_action", lambda *a: None)
    monkeypatch.setattr(b, "_chat_stream", lambda *a, **k: pytest.fail("asked the AI"))


@pytest.mark.parametrize(
    ("said", "steps"),
    [
        (
            "Open WhatsApp and then search brother",
            "[open('whatsapp'), search('brother' in whatsapp)]",
        ),
        ("व्हाट्सएप खोलो पहले तो।", "[open('whatsapp')]"),
        (
            "व्हाट्सएप खोल और ब्रदर सर्च कर",
            "[open('whatsapp'), search('ब्रदर' in whatsapp)]",
        ),
        ("अब ये जो पॉपअप आ रहा है इसको कैंसिल करो।", "[popup('')]"),
        ("अरे चलो अब जल्दी से यूट्यूब खोलो", "[open('youtube')]"),
        (
            "पहले क्रोम खोलो उसके बाद गूगल पर मौसम सर्च करो",
            "[open('chrome'), search('मौसम' in google)]",
        ),
        (
            "open youtube and search for salt and pepper",
            "[search('salt and pepper' in youtube)]",
        ),
        (
            "open notepad and type hello world, how are you?",
            "[open('notepad'), type('hello world, how are you')]",
        ),
        ("open settings, click on Bluetooth", "[open('settings'), click('Bluetooth')]"),
        ("फिर एंटर दबाओ", "[press('enter')]"),
        ("नहीं, व्हाट्सएप खोलो", "[open('whatsapp')]"),
        ("no wait, open youtube", "[open('youtube')]"),
        ("stop, open youtube and search lofi", "[search('lofi' in youtube)]"),
        ("रुको यूट्यूब खोलो", "[open('youtube')]"),
    ],
)
def test_steps_in_the_order_said(said, steps):
    assert repr(s.plan(said)) == steps


@pytest.mark.parametrize(
    "said",
    [
        "व्हाट्सएप मत खोलो",
        "don't open whatsapp",
        "no don't open whatsapp",
        "open youtube, no",
        "ok",
        "stop, please",
        "नहीं व्हाट्सएप मत खोलो",
        "व्हाट्सएप नहीं खोलो",
        "open WhatsApp and message my brother hello",
        "open notepad and write a poem about rain",
        "search the capital of Japan",
        "click the first video",
        "select all and delete",
        "what is the weather",
        "search the top 10 videos on black holes on youtube",
        "यूट्यूब पर टॉप 5 वीडियो सर्च करो",
        "open youtube and find me 10 trending topics",
        "how do I open settings",
    ],
)
def test_anything_else_is_for_the_ai(said):
    assert s.plan(said) is None


def say(text):
    return "".join(b.reply_stream("t", [{"role": "user", "content": text}]))


@pytest.fixture
def did(monkeypatch):
    out = []
    monkeypatch.setattr(
        s, "do", lambda step, tool: out.append(repr(step)) or "Opened it."
    )
    return out


def test_each_step_once_and_a_short_answer(did):
    assert say("Open WhatsApp and then search brother") == "Searched for brother."
    assert did == ["open('whatsapp')", "search('brother' in whatsapp)"]
    assert say("व्हाट्सएप खोलो पहले तो") == "WhatsApp खोल दिया।"


def test_search_on_this_asks_what_and_uses_the_answer(did):
    assert say("open WhatsApp and search on this") == "What should I search for?"
    assert did == ["open('whatsapp')"]
    assert say("Rahul Sharma") == "Searched for Rahul Sharma."
    assert did[-1] == "search('Rahul Sharma' in whatsapp)"


def test_a_step_that_fails_goes_to_the_ai_with_what_is_left(monkeypatch):
    monkeypatch.setattr(
        s,
        "do",
        lambda step, tool: "Opened." if step.kind == "open" else "I couldn't find it.",
    )
    asked = []

    def ai(messages, *a, **k):
        asked.append(messages[-1]["content"])
        yield "Bluetooth isn't there."
        return {"content": "Bluetooth isn't there."}

    monkeypatch.setattr(b, "_chat_stream", ai)
    assert say("open settings, click on Bluetooth") == "Bluetooth isn't there."
    assert "click on Bluetooth" in asked[0] and "open settings" not in asked[0]


def test_a_popup_is_never_the_window_itself(monkeypatch):
    pytest.importorskip("uiautomation")
    from trinity.server import desktop_control as d

    class Win:
        ClassName, NativeWindowHandle = "Chrome_WidgetWin_1", 1

        class BoundingRectangle:
            top = 0

    items = [d._El("Close", "Button", 990, 10, False)]  # the window's own X
    clicked = []
    monkeypatch.setattr(d, "_window", lambda app: Win)
    monkeypatch.setattr(d, "_snapshot", lambda win, fresh=False: items)
    monkeypatch.setattr(d, "focus", lambda h: True)
    monkeypatch.setattr(d, "click_at", lambda x, y: clicked.append((x, y)))
    assert s._failed(DO(s.Step("popup"), None)) and not clicked
    items.append(d._El("Cancel", "Button", 500, 400, False))
    assert not s._failed(DO(s.Step("popup"), None)) and clicked == [(500, 400)]


# -- stopping ------------------------------------------------------------------------------


def test_stop_ends_the_work_before_its_next_step(monkeypatch):
    ran = []

    def work(conv, messages):
        for i in range(5):
            yield {"type": "tool", "name": "desktop_click", "phase": "start"}
            ran.append(i)
            yield {"type": "tool", "name": "desktop_click", "phase": "end"}

    monkeypatch.setattr(b, "_reply_events", work)
    going = b.reply_events("t", [{"role": "user", "content": "do it"}], "run-1")
    next(going), next(going)
    assert not b.stop("t", "an older one") and b.stop("t", "run-1")
    assert list(going) == [] and ran == [0]
    assert b._LAST_TASK["t"]["ended"] == "stopped"


def test_a_new_command_ends_the_old_one(monkeypatch):
    def work(conv, messages):
        yield {"type": "tool", "name": "x", "phase": "end"}
        yield messages[-1]["content"]

    monkeypatch.setattr(b, "_reply_events", work)
    old = b.reply_events("t", [{"role": "user", "content": "old"}])
    next(old)
    began = time.monotonic()
    assert say("new") == "new" and time.monotonic() - began < 1
    assert list(old) == []


def test_a_stop_reaches_the_pilot_and_whatsapp(monkeypatch):
    from trinity.server import pilot_mode, whatsapp

    class Stop:
        why = ""

    monkeypatch.setattr(pilot_mode, "_DRIVING", [Stop])
    whatsapp._MINE.stops = whatsapp._STOPS[0]
    b._RUNS["t"] = b._Run()
    assert b.stop("t") and Stop.why
    with pytest.raises(whatsapp._Stuck):
        whatsapp._go_ahead()


def test_a_third_ai_is_asked_when_two_stall(monkeypatch):
    from trinity.server import keyring

    def model(messages, own, name, *a, **k):
        time.sleep({"last": 0}.get(name, 1.5))
        yield name

    route = {
        "id": "k",
        "provider": "x",
        "url": "u",
        "headers": {"Authorization": "Bearer k"},
        "strong": False,
    }
    todo = [{**route, "model": m} for m in ("first", "backup", "last")]
    monkeypatch.setattr(keyring, "routes", lambda hard=False, see=False: todo)
    monkeypatch.setattr(keyring, "rest", lambda *a: None)
    monkeypatch.setattr(b, "HEDGE_S", 0.05)
    monkeypatch.setattr(b, "THIRD_S", 0.05)
    monkeypatch.setattr(b, "_chat_stream", model)
    began = time.monotonic()
    assert next(b._relay([{"role": "user", "content": "hi"}], False, None)) == "last"
    assert time.monotonic() - began < 1
