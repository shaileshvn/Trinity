"""What this user asks every day is done at once, and nothing else is caught by it."""

import sys

import pytest

from trinity.server import quick, steps
from trinity.server import trinity_brain as b
from trinity.trinity_voice import is_hindi

HANDLE, PLAN = (
    quick.handle,
    steps.plan,
)  # the real ones, before conftest puts them aside


@pytest.fixture(autouse=True)
def real(monkeypatch):
    monkeypatch.setattr(quick, "handle", HANDLE)
    monkeypatch.setattr(steps, "_in_front", lambda app: False)
    from trinity.server import assistant_tools

    monkeypatch.setattr(assistant_tools, "memory_facts", lambda limit=40: list(FACTS))
    monkeypatch.setattr(
        quick,
        "_app",
        lambda name: name if name in ("chrome", "edge", "notepad", "vlc") else "",
    )
    FACTS.clear()


FACTS: list[str] = []


def tool(name, args):
    kept = {k: v for k, v in args.items() if v not in (None, "")}
    if name == "remember":
        FACTS.insert(0, args["fact"])
        return f"Remembered: {args['fact']}"
    return f"{name} {kept}"


def ask(said):
    return HANDLE(said, is_hindi(said), tool)


@pytest.mark.parametrize(
    ("said", "starts"),
    [  # every one of these is from her own log
        ("Can you hear me?", "Yes, I can hear you."),
        ("can you listen me?", "Yes, I can hear you."),
        ("how are you?", "I'm doing well."),
        ("kya haal chaal.", "I'm doing well."),
        ("Toh Zara mujhe Ek baat bataao Ki abhi time kya ho raha hai.", "अभी "),
        ("what's the time", "It's "),
        (
            "ज़रा तो मुझे एक बार फिर से बता सकते हो की तुम मेरे लिए क्या क्या चीजें कर सकते हो?",
            "मैं आपके पीसी पर",
        ),
        ("what can you do for me", "I can open apps"),
    ],
)
def test_talk(said, starts):
    assert ask(said).startswith(starts)


def test_remember_and_recall():
    assert (
        ask("what is my name")
        == "I don't know your name yet. Ask me to remember it, and I will."
    )
    assert (
        ask("my name is Arya") is None
    )  # not asked to keep it: nothing is saved unasked
    assert ask("what is the name of this song") is None
    assert ask("सो अभी से याद रख लो, मेरा नाम है आर्या।") == "ठीक है आर्या, याद रख लिया।"
    assert FACTS == ["मेरा नाम है आर्या"]
    assert ask("Mera naam kya hai sabse pahle ye bataao tum.") == "आपका नाम आर्या है।"
    assert ask("what's my name?") == "Your name is आर्या."
    assert (
        ask("remember that my brother's birthday is on 5 March")
        == "Okay, I'll remember that."
    )
    assert FACTS[0] == "my brother's birthday is on 5 March"
    assert ask("what do you remember about me").startswith(
        "I remember: my brother's birthday"
    )


@pytest.mark.parametrize(
    ("said", "does"),
    [
        (", open YouTube and search for top 10 videos related to doomsday that are popular and I can make videos"
         " on this topic.", "{'kind': 'topic_videos', 'topic': 'doomsday', 'count': 10}"),
        ("find 10 trending videos on artificial intelligence", "'topic': 'artificial intelligence', 'count': 10"),
        ("स्पेस पर 5 ट्रेंडिंग वीडियो ढूंढो", "'topic': 'स्पेस', 'count': 5"),
        ("top five most viewed videos on black holes", "'topic': 'black holes', 'count': 5, 'when': 'any'"),
        ("find the top 10 most popular videos of the channel Veritasium and give me the 8th video's script",
         "{'kind': 'channel_videos', 'channel': 'Veritasium', 'count': 10, 'script_of': 8}"),
        ("Fire Spitter channel ke top 10 videos nikalo", "'channel': 'Fire Spitter', 'count': 10"),
        ("write a 60 second script on black holes in hindi",
         "{'kind': 'script', 'topic': 'black holes', 'language': 'hindi', 'length': '60 second'}"),
        ("ब्लैक होल पर एक स्क्रिप्ट लिखो", "{'kind': 'script', 'topic': 'ब्लैक होल'}"),
    ],
)  # fmt: skip
def test_research_starts_without_the_ai(said, does):
    out = ask(said)
    assert out.startswith("background_research") and does in out


@pytest.mark.parametrize(
    ("said", "does"),
    [
        ("And write a message to him.", "whatsapp_message {'here': True}"),
        (
            "write a message to Brother saying I will be late",
            "{'contact': 'Brother', 'message': 'I will be late'}",
        ),
        ("ब्रदर को मैसेज करो", "{'contact': 'Brother', 'contact_hindi': 'ब्रदर'}"),
        ("mere brother ko whatsapp pe message bhejo", "{'contact': 'brother'}"),
        ("message Rahul Sharma on WhatsApp", "{'contact': 'Rahul Sharma'}"),
        ("minimize this", "Minimized."),
        ("इसे मिनिमाइज़ करो", "छोटा कर दिया।"),
        ("maximize chrome", "Maximized."),
        ("show desktop", "Here's the desktop."),
        ("close chrome", "close_app {'name': 'chrome'}"),
        ("क्रोम बंद करो", "close_app {'name': 'chrome'}"),
        ("close this tab", "desktop_keys {'keys': 'ctrl+w'}"),
    ],
)
def test_whatsapp_and_windows(said, does):
    assert does in ask(said)


@pytest.mark.parametrize(
    "said",
    [
        "remember to call mom at 5",
        "do you remember what I said yesterday",
        "do you remember my birthday?",
        "show me videos on cooking",
        "what are the top videos",
        "send an email to Rahul",
        "ब्रदर को बोलो मैं कल आऊँगा",
        "band karo",
        "पंखा बंद करो",
        "close the deal with Rahul",
        "what time is it in London",
        "tell me about black holes",
        "how are you going to do this",
        "open YouTube",
        "That is already logined.",
        "write a script",
        "top 10 videos of this channel and the script of one",
    ],
)
def test_anything_else_goes_to_the_ai(said):
    assert ask(said) is None


@pytest.mark.parametrize(
    ("said", "steps_are"),
    [
        (
            "एक काम करो यूट्यूब पे एक चैनल सर्च करो फायर स्पीटर।",
            "[channel('फायर स्पीटर' in youtube)]",
        ),
        ("ओपन यूट्यूब एंड सर्च फॉर डूम स्टे वीडियोस।", "[search('डूम स्टे वीडियोस' in youtube)]"),
        ("यूट्यूब ऐप को ओपन करो अभी मेरे पीसी पर।", "[open('youtube')]"),
        ("and you open YouTube.", "[open('youtube')]"),
        ("open Veritasium channel", "[channel('Veritasium' in youtube open)]"),
    ],
)
def test_youtube_by_voice(said, steps_are, monkeypatch):
    assert repr(PLAN(said)) == steps_are


def test_pause_this_video_in_hindi():
    from trinity import hindi

    assert hindi.command("इस वीडियो को पॉज़ करो।") == (
        "media_control",
        {"action": "play_pause"},
    )


def test_the_brain_uses_it_before_the_ai(monkeypatch):
    monkeypatch.setattr(b, "log_action", lambda *a: None)
    monkeypatch.setattr(b, "_chat_stream", lambda *a, **k: pytest.fail("asked the AI"))
    b._RUNS.clear()
    out = "".join(
        b.reply_stream("t", [{"role": "user", "content": "Trinity, can you hear me?"}])
    )
    assert out == "Yes, I can hear you."


def test_send_the_message_is_a_yes_and_cancel_this_task_a_no():
    assert b._YES.match("Send the message.") and b._YES.match("send it")
    assert not b._YES.match("send the message to Rahul instead")
    assert b._NO.match("Cancel this task.")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_whatsapp_answers_in_the_users_words(monkeypatch):
    pytest.importorskip("uiautomation")
    from trinity.server import whatsapp as w

    assert w._LEAD.sub("", "please write the message Hi.") == "Hi."
    assert w._LEAD.sub("", "मैसेज लिखो हाय कैसे हो") == "हाय कैसे हो"
    assert w._LEAD.sub("", "Hello, how are you") == "Hello, how are you"
    state = {
        "need": "text",
        "hi": False,
        "names": ["Brother"],
        "key": None,
        "open": False,
        "tries": 0,
        "text": "",
    }
    monkeypatch.setattr(w, "_go_on", lambda st: pytest.fail("typed it as a message"))
    assert w.answer(state, "Cancel this task.") == {"final": "Okay, I sent nothing."}


def test_a_window_is_minimized_not_closed(monkeypatch):
    if sys.platform != "win32":
        pytest.skip("Windows only")
    pytest.importorskip("uiautomation")
    import ctypes

    from trinity.server import desktop_control as d

    shown, pressed = [], []
    monkeypatch.setattr(d, "_front", lambda: 77)
    monkeypatch.setattr(
        d,
        "_find_hwnd",
        lambda want, alias, min_rank=1: 88 if want == "chrome" else None,
    )
    monkeypatch.setattr(d, "press", pressed.append)
    monkeypatch.setattr(
        ctypes.windll.user32,
        "ShowWindow",
        lambda hwnd, code: shown.append((hwnd, code)),
    )
    assert quick.run("window_state", {"how": "minimize"}, "").startswith("Minimized")
    assert quick.run(
        "window_state", {"how": "maximize", "app": "chrome"}, ""
    ).startswith("Maximized")
    assert "can't see" in quick.run(
        "window_state", {"how": "minimize", "app": "nothing"}, ""
    )
    quick.run("window_state", {"how": "show_desktop"}, "")
    assert shown == [(77, 6), (88, 3)] and pressed == ["win+d"]


def test_a_closed_app_is_answered_at_once_not_handed_to_the_ai(monkeypatch):
    monkeypatch.setattr(quick, "_open_now", lambda name: "")
    monkeypatch.setattr(quick, "_app", lambda name: "")
    said = []
    assert (
        HANDLE("minimize whatsapp", False, lambda n, a: said.append(n) or "")
        == "WhatsApp is not open."
    )
    assert (
        HANDLE("व्हाट्सएप को मिनिमाइज़ करो", True, lambda n, a: said.append(n) or "")
        == "WhatsApp अभी खुला नहीं है।"
    )
    assert (
        HANDLE("minimize the risk", False, lambda n, a: said.append(n) or "") is None
        and said == []
    )
