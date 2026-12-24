"""WhatsApp: the right person, the right words, and nothing sent without a yes."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
pytest.importorskip("uiautomation")

from trinity.server import desktop_control as d
from trinity.server import trinity_brain as b
from trinity.server import whatsapp as w


@pytest.mark.parametrize(
    ("wanted", "fits"),
    [
        ("Rahul", ["Rahul"]),  # the exact one, though others contain it
        ("rahul verma", ["Rahul Verma 🏏"]),
        ("Verma", ["Rahul Verma 🏏", "Neha Verma"]),
        ("Rah", []),  # part of a word is a guess
        ("माँ", ["माँ"]),
        ("", []),
    ],
)
def test_who_a_name_means(wanted, fits):
    chats = ["Rahul", "Rahul Verma 🏏", "Neha Verma", "Rahul's Gym", "माँ"]
    assert w.choose(wanted, chats) == fits


class Page:
    """WhatsApp as the tool sees it."""

    def __init__(self, monkeypatch, chats=("Rahul Verma",), draft=""):
        self.chats, self.box, self.title = list(chats), draft, ""
        self.sent, self.search = [], ""
        page = self

        class Win:
            NativeWindowHandle, ProcessId = 5, 1

        def fill(_win, box, text):
            if box == "search":
                page.search = text
            else:
                page.box = text

        def click(_win, row):
            page.title = row

        monkeypatch.setattr(w, "_open", Win)
        monkeypatch.setattr(w, "_part", lambda win, i: i)
        monkeypatch.setattr(w, "_edit", lambda c: "search")
        monkeypatch.setattr(w, "_fill", fill)
        monkeypatch.setattr(w, "_click", click)
        monkeypatch.setattr(w, "_results", lambda win: [w.Chat(c, c) for c in page.chats])
        monkeypatch.setattr(w, "_chat_title", lambda win: page.title)
        monkeypatch.setattr(w, "_message_box", lambda win: Box())
        monkeypatch.setattr(w, "_written", lambda box: page.box)
        monkeypatch.setattr(w, "_place", lambda c: (0, 0))
        monkeypatch.setattr(w.time, "sleep", lambda s: None)
        monkeypatch.setattr(d, "_front", lambda: 5)
        # which control has focus is asked of the real desktop: a test never depends on it
        monkeypatch.setattr("uiautomation.GetFocusedControl", lambda: Box())

        def press(keys):
            assert keys == "enter"
            page.sent.append((page.title, page.box))
            page.box = ""

        monkeypatch.setattr(d, "press", press)

        class Box:
            def SetFocus(self):
                pass


def ask(**args):
    return w.run("whatsapp_message", args, "")


def test_it_types_and_stops(monkeypatch):
    page = Page(monkeypatch)
    held = ask(contact="Rahul Verma", message="मैं लेट हूँ")
    assert held["confirm"].startswith("WhatsApp to Rahul Verma: “मैं लेट हूँ”")
    assert page.box == "मैं लेट हूँ" and not page.sent
    assert w.execute(held["action"], held["args"]) == "Sent to Rahul Verma."
    assert page.sent == [("Rahul Verma", "मैं लेट हूँ")]


@pytest.mark.parametrize("change", ["title", "box"])
def test_a_changed_chat_or_text_is_not_sent(monkeypatch, change):
    page = Page(monkeypatch)
    held = ask(contact="Rahul Verma", message="hi")
    setattr(page, change, "Boss")
    assert w.execute(held["action"], held["args"]) == w._CHANGED
    assert not page.sent


@pytest.mark.parametrize(
    ("chats", "contact", "says"),
    [
        (["Rahul Verma", "Neha Verma"], "Verma", "First: Rahul Verma. Second: Neha Verma"),
        (["Rahul", "Rahul"], "Rahul", "Which one?"),
        (["Neha"], "Rahul", "couldn't find Rahul"),
    ],
)
def test_no_clear_person_nothing_typed(monkeypatch, chats, contact, says):
    page = Page(monkeypatch, chats)
    assert says in ask(contact=contact, message="hi")["ask"]
    assert page.box == "" and page.title == ""


def test_the_users_own_unsent_text_is_left_alone(monkeypatch):
    page = Page(monkeypatch, draft="I was writing this")
    assert "already something typed" in ask(contact="Rahul Verma", message="hi")["final"]
    assert page.box == "I was writing this"


@pytest.mark.parametrize(
    ("said", "sent", "left"),
    [
        ("हाँ भेज दो", 1, ""),
        ("yes", 1, ""),
        ("नहीं", 0, ""),
        ("what time is it", 0, ""),  # another subject: the text goes too
    ],
)
def test_the_answer(monkeypatch, said, sent, left):
    page = Page(monkeypatch)
    monkeypatch.setattr(b, "log_action", lambda *a: None)
    b._DRAFTS.clear()
    args = {"contact": "Rahul Verma", "message": "hi"}
    assert b._run_tool("t", "whatsapp_message", args).startswith("Prepared but NOT")
    assert page.box == "hi" and not page.sent
    b.reply("t", [{"role": "user", "content": said}])
    assert len(page.sent) == sent and page.box == left


@pytest.mark.parametrize(
    ("said", "saved"),
    [
        ("राहुल", "Rahul"),
        ("पूजा", "Pooja"),
        ("पूजा", "Puja"),
        ("प्रिया शर्मा", "Priya Sharma"),
        ("विकास", "Vikas"),
        ("संजय", "Sanjay"),
        ("अमित", "Amit"),
    ],
)
def test_a_name_said_in_hindi_finds_the_one_saved_in_english(said, saved):
    chats = [saved, "Neha", "Office Group"]
    assert any(w.choose(x, chats) == [saved] for x in w.spellings(said)), w.spellings(said)


def test_a_similar_sound_is_not_enough_when_two_fit():
    assert w.choose("Puja", ["Pooja", "Pujaa"]) == ["Pooja", "Pujaa"]  # it asks
    assert w.choose("Amit", ["Sumit", "Ankit"]) == []


@pytest.mark.parametrize("mine", [True, False])
def test_a_message_to_myself_goes_nowhere_else(monkeypatch, mine):
    page = Page(monkeypatch)
    monkeypatch.setattr(w, "_find_me", lambda win, box: page.__setattr__("title", "+91 1") or "+91 1")
    monkeypatch.setattr(w, "_is_me", lambda win: mine)
    held = ask(contact="myself", message="test")
    assert held["confirm"].startswith("WhatsApp to yourself")
    out = w.execute(held["action"], held["args"])
    assert out == ("Sent to yourself." if mine else w._CHANGED)
    assert len(page.sent) == mine


@pytest.mark.parametrize("recovers", [True, False])
def test_after_send_it_never_says_it_failed(monkeypatch, recovers):
    # Really happened: the page redrew while it was checked, the message had gone out,
    # and she said "That didn't work".
    page = Page(monkeypatch)
    held = ask(contact="Rahul Verma", message="hi")
    box, looks = w._message_box(None), []

    def redrawing(_win):
        if page.sent:
            looks.append(1)
            if not recovers or len(looks) < 3:
                raise OSError("an event was unable to invoke any of the subscribers")
        return box

    monkeypatch.setattr(w, "_message_box", redrawing)
    out = w.execute(held["action"], held["args"])
    assert len(page.sent) == 1
    if recovers:
        assert out == "Sent to Rahul Verma."
    else:
        assert "before sending it again" in out and "didn't work" not in out
