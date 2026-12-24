"""Really happened: two chats called Brother, "message this one", and then silence."""

import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
pytest.importorskip("uiautomation")

from tests.test_whatsapp import Page
from trinity.server import trinity_brain as b
from trinity.server import whatsapp as w

ASKED = "तू जा व्हाट्सएप पर जा कर के मेरे ब्रदर को मैसेज कर"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for d in (b._DRAFTS, b._ASKED, b._FINAL, b._LAST_TASK):
        d.clear()
    monkeypatch.setattr(b, "log_action", lambda *a: None)


def calls_tool(name, args):
    def stream(messages, own_browser=True, **kw):
        yield from ()
        return {
            "tool_calls": [{"id": "1", "function": {"name": name, "arguments": args}}]
        }

    return stream


def say(text):
    return "".join(b.reply_stream("t", [{"role": "user", "content": text}]))


@pytest.fixture
def brothers(monkeypatch):
    page = Page(monkeypatch)
    found = [
        w.Chat("Brother", "Brother", "Yesterday", "chats"),
        w.Chat("Brother's 🫂", "gang", "Tuesday", "chats"),
        w.Chat("Brother", "Brother", "12/11/2026", "chats"),
        w.Chat("Brother's 🫂", "gang", "Tuesday", "groups in common"),
    ]
    monkeypatch.setattr(w, "_results", lambda win: found)
    page.clicked = []
    click = w._click
    monkeypatch.setattr(
        w, "_click", lambda win, row: (page.clicked.append(row), click(win, row))
    )
    monkeypatch.setattr(
        b,
        "_chat_stream",
        calls_tool(
            "whatsapp_message", '{"contact": "Brother", "message": "नमस्ते! कैसे हो?"}'
        ),
    )
    return page


def test_two_brothers_from_the_ask_to_the_message(brothers):
    out = say(ASKED)
    assert out.startswith("WhatsApp में देख रही हूँ।")
    assert (
        "2 चैट" in out
        and "पहला: Brother, आख़िरी बात कल" in out
        and "दूसरा: Brother" in out
    )
    assert "gang" not in brothers.clicked and not brothers.box
    out = say("दूसरे वाले को")
    assert "क्या लिखूँ" in out and not brothers.box  # never the greeting the AI made up
    out = say("हैलो कल मिलते हैं")
    assert "“हैलो कल मिलते हैं”" in out and "हाँ बोलिए" in out and not brothers.sent
    assert say("हाँ") == "Brother को भेज दिया।"
    assert brothers.sent == [("Brother", "हैलो कल मिलते हैं")]


def test_this_one_is_the_open_chat(brothers):
    say(ASKED + " हैलो")
    brothers.title = "Brother"
    assert "भेजने के लिए हाँ बोलिए" in say("इस वाले पे मैसेज कर")
    assert not brothers.sent


def test_an_unclear_answer_is_asked_again_then_given_up_aloud(brothers):
    say(ASKED)
    long = "ना मैं खुद नहीं भेजूंगा यहाँ पर तू भेज"
    assert "समझ नहीं पाई" in say(long)
    assert "समझ नहीं पाई" in say(long)
    assert "कुछ नहीं भेजा" in say(long)
    assert not b._ASKED and not brothers.box


@pytest.mark.parametrize("no", ["नहीं", "रहने दो", "cancel"])
def test_a_no_ends_it(brothers, no):
    say(ASKED)
    assert "नहीं भेजा" in say(no) and not brothers.box


def test_another_subject_is_not_taken_for_an_answer(brothers, monkeypatch):
    say(ASKED)
    assert "बज" in say("कितने बजे हैं") or not b._ASKED


def test_nobody_by_that_name_then_the_right_one(monkeypatch):
    page = Page(monkeypatch, ["Rahul Verma"])
    asked = w.run("whatsapp_message", {"contact": "Rohan", "message": "hi"}, "")
    assert "How is the name saved" in asked["ask"]
    held = w.answer(asked["state"], "Rahul Verma")
    assert held["confirm"].startswith("WhatsApp to Rahul Verma") and page.box == "hi"


def test_a_list_still_filling_in_is_waited_for(monkeypatch):
    Page(monkeypatch)
    one, two = w.Chat("Brother", "a", "Yesterday"), w.Chat("Brother", "b", "Monday")
    looks = iter([[], [one], [one, two]])
    monkeypatch.setattr(w, "_results", lambda win: next(looks, [one, two]))
    assert "ask" in w.run(
        "whatsapp_message", {"contact": "Brother", "message": "hi"}, ""
    )


class Piece:
    def __init__(self, kind, name="", *children):
        self.ControlTypeName, self.Name, self.children = (
            f"{kind}Control",
            name,
            children,
        )

    def GetChildren(self):
        return list(self.children)

    def GetFirstChildControl(self):
        return self.children[0] if self.children else None


def flat(c):
    for x in c.children:
        yield x
        yield from flat(x)


@pytest.mark.parametrize(
    "badge", [(), (Piece("DataItem", "2 unread", Piece("Text", "2")),)]
)
def test_the_whole_name_is_read_with_or_without_unread_messages(monkeypatch, badge):
    # WhatsApp colours the searched word, which cuts the name in pieces
    monkeypatch.setattr(w, "_walk", lambda c, depth=0: flat(c))
    name = Piece(
        "Group",
        "",
        Piece("Text", "Brother"),
        Piece("Text", "'s "),
        Piece("Image", "🫂"),
    )
    cell = Piece(
        "DataItem",
        "Brother's 🫂 Tuesday",
        name,
        Piece("Group", "", Piece("Text", "Tuesday")),
    )
    row = Piece(
        "DataItem", "", Piece("DataItem", "all of it", Piece("Group", "", cell, *badge))
    )
    assert w._title_and_when(row) == ("Brother's 🫂", "Tuesday")


def test_a_page_that_redraws_is_read_again(monkeypatch):
    monkeypatch.setattr(w.time, "sleep", lambda s: None)
    tries = []

    @w._steady("gone")
    def look(ok_at):
        tries.append(1)
        if len(tries) < ok_at:
            raise w._COM_ERROR(-2147220991, "redrawing", None)
        return "read"

    assert look(3) == "read"
    tries.clear()
    assert look(99) == "gone"


def test_typing_in_whatsapp_by_hand_is_refused(monkeypatch):
    ran = []
    monkeypatch.setattr(b, "_run_tool", lambda c, n, a, s="": ran.append(n) or "ok")
    monkeypatch.setattr(
        b,
        "_chat_stream",
        calls_tool("desktop_keys", '{"app": "WhatsApp", "keys": "enter"}'),
    )
    monkeypatch.setattr(b, "_chat", lambda *a, **k: {"content": ""})
    assert "काम अभी बाकी है" in say("उसको भेज दो अभी")
    assert not ran


# -- never silent ------------------------------------------------------------------------


def test_nothing_from_the_ai_is_said_out_loud(monkeypatch):
    def nothing(messages, own_browser=True, **kw):
        yield from ()
        return {"content": ""}

    monkeypatch.setattr(b, "_chat_stream", nothing)
    assert "पूरा नहीं हुआ" in say("मेरे भाई का जन्मदिन याद दिलाना")
    assert "couldn't finish" in say("sort out my birthday plans")


def test_a_long_task_says_it_is_still_going(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(b.time, "time", lambda: clock[0])

    def steps(conv, messages):
        for _ in range(6):
            clock[0] += 5
            yield {"type": "tool", "name": "desktop_click", "phase": "start"}
        yield "Done."

    monkeypatch.setattr(b, "_reply_events", steps)
    assert (
        say("click the third one")
        == "Working on the screen. Still working on it. Done."
    )


def test_what_happened_after_it_was_cut_off(monkeypatch):
    def cut(conv, messages):
        yield {"type": "tool", "name": "desktop_click", "phase": "start"}
        yield "never reached"

    real = b._reply_events
    monkeypatch.setattr(b, "_reply_events", cut)
    going = b.reply_events("t", [{"role": "user", "content": "गाना चलाओ"}])
    next(going)
    going.close()  # the window hung up
    monkeypatch.setattr(b, "_reply_events", real)
    out = say("क्या हुआ?")
    assert "बीच में ही रुक गया" in out and "गाना चलाओ" in out
    done = []
    monkeypatch.setattr(
        b, "_instant", lambda conv, said: done.append(said) or "चला दिया।"
    )
    assert say("हाँ") == "चला दिया।" and done == ["गाना चलाओ"]


def test_stopped_before_the_question_was_heard_leaves_nothing_to_approve(monkeypatch):
    page = Page(monkeypatch, ["Rahul"])
    monkeypatch.setattr(
        b,
        "_chat_stream",
        calls_tool("whatsapp_message", '{"contact": "Rahul", "message": "hello"}'),
    )
    going = b.reply_events("t", [{"role": "user", "content": "message Rahul hello"}])
    for item in going:
        if isinstance(item, dict) and item.get("phase") == "end":
            break
    assert "t" in b._DRAFTS and page.box == "hello"
    going.close()
    end = time.monotonic() + 3
    while page.box and time.monotonic() < end:
        pass
    assert "t" not in b._DRAFTS and page.box == "" and not page.sent


def test_what_happened_after_a_finished_task_is_for_the_ai(monkeypatch):
    b._LAST_TASK["t"] = {"said": "x", "at": time.time(), "ended": "done"}
    monkeypatch.setattr(b, "_reply_events", lambda c, m: iter(["AI"]))
    assert say("क्या हुआ") == "AI"
