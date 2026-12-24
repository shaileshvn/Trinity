"""Typing mode: the words reach the keyboard exactly as they were heard."""

import pytest

from trinity import dictation


@pytest.fixture
def typed(monkeypatch):
    out = []

    def run_tool(conv, name, args, said=""):
        out.append((name, args.get("text", args.get("keys"))))
        return "Typed into Notepad." if name == "desktop_type" else "Pressed ctrl+z."

    dictation.set_on(False)
    yield out, lambda said, **kw: dictation.handle("t", said, run_tool, **kw)
    dictation.set_on(False)


@pytest.mark.parametrize(
    ("said", "text"),
    [
        ("type karo main kal aaunga", "main kal aaunga"),
        ("Type I will come tomorrow, Rahul.", "I will come tomorrow, Rahul."),
        ("टाइप करो मैं कल आऊँगा।", "मैं कल आऊँगा।"),
        ("लिखो कि आज छुट्टी है", "आज छुट्टी है"),
        ("ये टाइप करो: नमस्ते दोस्तों", "नमस्ते दोस्तों"),
        ('type "Hello in Notepad"', "Hello in Notepad"),
    ],
)
def test_one_line_is_typed_exactly(typed, said, text):
    out, say = typed
    assert say(said) == "लिख दिया।"
    assert out == [("desktop_type", text)]


@pytest.mark.parametrize(
    "said",
    [
        "type hello in Notepad",
        "type hello and press enter",
        "एक ईमेल लिखो",
        "what type of phone is this",
        "type of fish in the sea",
        "typing",
        "chrome kholo",
        "bas",
    ],
)
def test_other_requests_are_left_alone(typed, said):
    out, say = typed
    assert say(said) is None
    assert not out


def test_a_one_line_request_belongs_to_pilot_while_it_drives(typed):
    out, say = typed
    assert say("type hello", paused=True) is None


@pytest.mark.parametrize("on", ["typing mode on", "टाइपिंग मोड चालू करो", "start typing"])
@pytest.mark.parametrize("off", ["stop typing", "टाइपिंग बंद करो", "ताइपिंग बन्द करो", "typing mode off", "बस"])
def test_typing_mode(typed, on, off):
    out, say = typed
    assert "चालू" in say(on)
    assert say("मेरा नाम राहुल है।") == ""
    assert say("Chrome kholo") == ""  # not a command now: text
    assert say("नई लाइन") == ""
    assert say("Okay, thank you.") == ""
    assert "बंद" in say(off)
    assert out == [
        ("desktop_type", "मेरा नाम राहुल है। "),
        ("desktop_type", "Chrome kholo "),
        ("desktop_type", "\n"),
        ("desktop_type", "Okay, thank you. "),
    ]
    assert say("मेरा नाम राहुल है") is None


def test_undo_takes_back_only_the_last_sentence_once(typed):
    out, say = typed
    say("typing mode on")
    say("गलत लाइन")
    assert say("ये हटाओ") == ""
    assert out[-1] == ("desktop_keys", "ctrl+z")
    assert "कुछ नहीं" in say("ये हटाओ")


def test_a_refusal_is_said_out_loud(typed):
    dictation.set_on(True)
    refuse = "That's a password field, so I won't type into it."
    assert dictation.handle("t", "secret", lambda *a, **k: refuse) == refuse


def test_it_ends_by_itself(typed):
    out, say = typed
    say("typing mode on")
    dictation.STATE["at"] -= dictation.IDLE_S + 1
    assert say("ये किसी और से बात है") is None
    assert not out
