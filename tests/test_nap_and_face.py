"""Asleep she does nothing anyone says; awake, her face tells what she is doing."""

import sys

import pytest

from trinity import nap
from trinity.face_text import Typist, mood
from trinity.server import now
from trinity.server import trinity_brain as b


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(nap, "get_config_dir", lambda: tmp_path)
    for d in (b._DRAFTS, b._ASKED, b._LAST_TASK, b._RUNS, now._JOBS):
        d.clear()
    now._LINES.clear()
    now._NOW.update(goal="", busy=0, at=0.0, hindi=False)
    from trinity.server import research

    monkeypatch.setattr(research, "reports", list)


def say(text):
    return "".join(b.reply_stream("t", [{"role": "user", "content": text}]))


@pytest.mark.parametrize(
    ("said", "kind", "rest"),
    [
        ("Wake up Trinity", "wake", ""),
        ("Trinity, wake up!", "wake", ""),
        ("वेक अप ट्रिनिटी", "wake", ""),
        ("ट्रिनिटी जाग जाओ", "wake", ""),
        ("wake up Trinity and open YouTube", "wake", "open YouTube"),
        ("Sleep Trinity", "sleep", ""),
        ("ट्रिनिटी सो जाओ", "sleep", ""),
        ("go to sleep", "sleep", ""),
        ("sleep", "", ""),  # may mean the PC
        ("wake up", "", ""),  # may be the TV
        ("Trinity wake me up at 6", "", ""),
        ("Trinity, play sleep music", "", ""),
        ("put the PC to sleep", "", ""),
    ],
)
def test_the_two_phrases(said, kind, rest):
    assert nap.heard(said) == (kind, rest)


def test_asleep_nothing_is_done_until_she_is_woken(monkeypatch):
    done = []
    monkeypatch.setattr(
        b, "_instant", lambda conv, said: done.append(said) or "Did it."
    )
    assert "wake up Trinity" in say("Sleep Trinity") and nap.asleep()
    assert say("open YouTube") == "" and say("time kya hua") == "" and not done
    assert say("Wake up Trinity") == "I am ready. Please give your commands."
    assert say("open YouTube") == "Did it."
    say("Sleep Trinity")
    assert (
        say("wake up Trinity and open Chrome") == "Did it."
        and done[-1] == "open Chrome"
    )


def test_waking_in_hindi_and_what_got_ready_meanwhile(monkeypatch):
    from trinity.server import research

    say("ट्रिनिटी सो जाओ")
    late = nap.state()["since"] + 5
    done = {"status": "done", "finished": late, "seen": None}
    monkeypatch.setattr(
        research, "reports", lambda: [done, {**done, "finished": late - 99}]
    )
    out = say("वेक अप ट्रिनिटी")
    assert (
        out.startswith("मैं तैयार हूँ") and "1 रिपोर्ट" in out and nap.state()["woke_hindi"]
    )


def test_sleep_ends_the_work_and_anything_waiting_for_a_yes(monkeypatch):
    b._DRAFTS["x"] = {"kind": "pc", "ts": 1e12, "say": "?"}
    run = b._RUNS["x"] = b._Run()
    say("Sleep Trinity")
    assert run.stopped and not b._DRAFTS


def test_reports_wait_while_she_sleeps_but_reminders_do_not():
    from trinity.server import assistant_tools as a

    a._EVENTS.clear()
    a.push_event("report", "ready")
    a.push_event("reminder", "tea")
    assert [e["text"] for e in a.pop_events(quiet=True)] == ["tea"]
    assert [e["text"] for e in a.pop_events()] == ["ready"]


# -- what she is doing -------------------------------------------------------------------


def test_each_step_is_told_in_the_language_asked():
    now.begin("open WhatsApp and search Rahul", False)
    now.step(now.describe("open_app", {"name": "WhatsApp"}))
    now.step(now.describe("desktop_type", {"text": "hello"}))
    assert [x["text"] for x in now.snapshot()["lines"]] == [
        "Opening WhatsApp",
        "Typing “hello”",
    ]
    now.begin("यूट्यूब खोलो", True)
    url = "https://www.youtube.com/results?search_query=lofi+music"
    assert (
        now.describe("open_website", {"url_or_search": url})
        == "youtube.com पर “lofi music” सर्च कर रही हूँ"
    )
    now.end("हो गया।")
    now.end()
    assert not now.snapshot()["busy"]


def test_a_request_shows_its_goal_its_steps_and_its_end(monkeypatch):
    seen = []

    def work(conv, messages):
        b._run_tool(conv, "open_app", {"name": "Notepad"})
        seen.append(now.snapshot())
        yield "Opened Notepad."

    monkeypatch.setattr(b, "_run_tool_raw", lambda *a: "ok")
    monkeypatch.setattr(b, "log_action", lambda *a: None)
    monkeypatch.setattr(b, "_reply_events", work)
    say("open notepad please")
    assert seen[0]["busy"] and seen[0]["goal"] == "open notepad please"
    after = now.snapshot()
    assert not after["busy"] and after["lines"][-1]["text"] == "Opened Notepad."


def test_words_are_typed_letter_by_letter_and_go_away():
    t = Typist()
    doing = {
        "goal": "g",
        "busy": True,
        "at": 100,
        "lines": [{"n": 1, "text": "Opening WhatsApp"}],
    }
    assert t.frame(doing, 100)["lines"] == [("Ope", False)]
    for _ in range(6):
        out = t.frame(doing, 100)
    assert out["lines"] == [("Opening WhatsApp", True)]
    doing["lines"].append({"n": 2, "text": "Typing"})
    assert t.frame(doing, 100)["lines"] == [("Opening WhatsApp", True), ("Typ", False)]
    assert (
        t.frame({**doing, "busy": False}, 103)
        and t.frame({**doing, "busy": False}, 120) is None
    )
    assert t.frame({**doing, "asleep": True}, 100) is None
    assert (
        t.frame({"jobs": ["Searching YouTube"], "at": 0}, 100)["goal"]
        == "In the background"
    )


def test_her_mood():
    assert mood("idle", False, {"asleep": True}) == "asleep"
    assert mood("paused", True, {"window": "speaking"}) == "speaking"
    assert mood("paused", True, {"window": "listening", "busy": True}) == "thinking"
    assert mood("hearing", False, {}) == "hearing"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_every_mood_has_a_face():
    from trinity import trinity_desktop as d

    for state in (*d.Widget.ALPHA, "asleep"):
        frames = d.face_frames(state, 24)
        assert len(frames) > 10 and frames[0].getpixel((0, 0))[3] == 0
        assert max(frames[0].convert("L").getdata()) > 40  # never an empty shot
    assert set(d.TrinityApp.COLORS) == set(d.TrinityApp.TIPS) == set(d.Widget.ALPHA)
