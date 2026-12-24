"""Her idea bank and content calendar: ideas kept by voice, planned on a day, ticked off."""

from datetime import date, datetime, timedelta

import pytest

from trinity.server import claude_desk, creator, ideas, quick, steps
from trinity.server import creator_brief as cb
from trinity.server import research as r
from trinity.trinity_voice import is_hindi

HANDLE = quick.handle
TODAY = date.today()
THU = date(2026, 12, 24)  # a Thursday


def iso(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    for mod in (ideas, creator, r):
        monkeypatch.setattr(mod, "get_config_dir", lambda: tmp_path)
    creator._CACHE.update(at=0.0, data=None)
    creator._store({"channels": [{"id": "UC1", "name": "Fire Lab"}, {"id": "ig:firelab", "name": "Fire Lab", "kind": "instagram"},
                                 {"id": "UC2", "name": "Dharma Lab"}], "goals": []})  # fmt: skip
    ideas._LAST["id"] = ""
    started = []
    monkeypatch.setattr(claude_desk, "start", lambda topic, skill="", details="", hi=False: (
        started.append((topic, skill)) or f"Started in Claude: {topic}"))  # fmt: skip
    return {"dir": tmp_path, "started": started}


def do(said="", **args):
    return ideas.run("idea_desk", args, said)


def final(said="", **args):
    return do(said, **args)["final"]


# -- the store ---------------------------------------------------------------------------


def test_an_idea_waits_is_planned_and_is_done():
    a = ideas.add("  Why trucks have chains. ")
    assert a["text"] == "Why trucks have chains" and ideas.state(a) == "waiting"
    b = ideas.add("Black holes", "Dharma Lab", iso(2))
    assert (b["channel"], b["day"], ideas.state(b)) == ("UC2", iso(2), "planned")
    c = ideas.add("Old one")
    ideas.change(c["id"], done=True)
    shown = ideas.everything()
    assert [(x["text"], ideas.state(x)) for x in shown] == [
        ("Black holes", "planned"), ("Why trucks have chains", "waiting"), ("Old one", "done")]  # fmt: skip
    assert shown[0]["channel_name"] == "Dharma Lab" and shown[2]["done_at"] > 0
    assert ideas.change(c["id"], done=False)["done_at"] == 0
    assert ideas.remove(a["id"]) is True and ideas.remove(a["id"]) is False
    assert len(ideas.everything()) == 2


def test_what_cannot_be_kept_is_said_plainly():
    ideas.add("Black holes")
    with pytest.raises(ValueError, match="already in your bank"):
        ideas.add("black  holes!")
    with pytest.raises(ValueError, match="What's the idea"):
        ideas.add("  . ")
    with pytest.raises(ValueError, match="I need a date"):
        ideas.add("Volcanoes", day="friday-ish")
    with pytest.raises(ValueError, match="isn't one of your channels"):
        ideas.add("Volcanoes", channel="Somebody Else")
    with pytest.raises(ValueError, match="no longer in your bank"):
        ideas.change("nope", done=True)
    assert [x["text"] for x in ideas.everything()] == ["Black holes"]


def test_a_done_idea_may_be_kept_again_and_a_removed_channel_drops_off():
    a = ideas.add("Black holes", "Fire Lab")
    ideas.change(a["id"], done=True)
    assert ideas.add("Black holes")["id"] != a["id"]
    creator._store({"channels": [], "goals": []})
    assert (
        ideas.everything()[-1]["channel_name"] == ""
        and ideas.everything()[-1]["channel"] == ""
    )


def test_a_long_idea_is_cut_and_the_bank_has_a_limit(monkeypatch):
    assert len(ideas.add("x" * 400)["text"]) == 200
    monkeypatch.setattr(ideas, "_MAX", 2)
    ideas.add("two")
    with pytest.raises(ValueError, match="bank is full"):
        ideas.add("three")


# -- which day ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "day"),
    [("today", "2026-12-24"), ("tomorrow", "2026-12-25"), ("day after tomorrow", "2026-12-26"), ("friday", "2026-12-25"),
     ("thursday", "2026-12-24"), ("this monday", "2026-12-28"), ("monday", "2026-12-28"), ("next monday", "2026-12-28"),
     ("next friday", "2027-01-01"), ("on Saturday", "2026-12-26"), ("26 december", "2026-12-26"),
     ("December 26th", "2026-12-26"), ("the 26th", "2026-12-26"), ("the 26th of december", "2026-12-26"),
     ("3rd", "2027-01-03"), ("2 january", "2027-01-02"), ("20 december", "2027-12-20"), ("2027-02-01", "2027-02-01"),
     ("2027 02 01", "2027-02-01"), ("aaj", "2026-12-24"), ("kal", "2026-12-25"), ("parso", "2026-12-26"),
     ("shukravar", "2026-12-25"), ("agle somvar", "2026-12-28"), ("agle shukravar", "2027-01-01"),
     ("शुक्रवार को", "2026-12-25"), ("कल", "2026-12-25"), ("परसों", "2026-12-26"), ("रविवार", "2026-12-27"),
     ("someday", ""), ("31 february", ""), ("2027-13-01", ""), ("", "")],
)  # fmt: skip
def test_a_day_is_read_however_it_is_said(said, day):
    assert ideas.day_of(said, THU) == day


def test_a_day_is_named_the_way_it_is_said():
    assert [ideas.day_name(d, False, THU) for d in ("2026-12-24", "2026-12-25", "2026-12-27", "2027-01-02")] == [
        "today", "tomorrow", "Sunday", "Saturday 2 January"]  # fmt: skip
    assert [ideas.day_name(d, True, THU) for d in ("2026-12-24", "2026-12-25", "2026-12-27", "2027-01-02")] == [
        "आज", "कल", "रविवार", "2 जनवरी, शनिवार"]  # fmt: skip
    assert [ideas.ago_name(d, False, THU) for d in ("2026-12-23", "2026-12-21", "2026-12-10")] == [
        "yesterday", "Monday", "10 December"]  # fmt: skip


# -- which idea --------------------------------------------------------------------------


def test_a_few_words_find_the_idea():
    a = ideas.add("Why trucks have chains")
    b = ideas.add("Why planes have winglets")
    c = ideas.add("ट्रक में चेन क्यों होती है")
    pool = ideas.everything()
    assert [x["id"] for x in ideas.find("the trucks idea", pool)] == [a["id"]]
    assert [x["id"] for x in ideas.find("truck chain", pool)] == [
        a["id"]
    ]  # the ear spells loosely
    assert [x["id"] for x in ideas.find("winglets", pool)] == [b["id"]]
    assert [x["id"] for x in ideas.find("ट्रक वाला", pool)] == [c["id"]]
    assert {x["id"] for x in ideas.find("why", pool)} == {
        a["id"],
        b["id"],
    }  # both fit: she asks which
    assert ideas.find("volcanoes", pool) == [] and ideas.find("the video", pool) == []
    assert [x["id"] for x in ideas.find("WHY PLANES HAVE WINGLETS", pool)] == [b["id"]]
    assert [x["id"] for x in ideas.find("it", pool)] == [
        c["id"]
    ]  # the one last spoken of


# -- by voice: what she does -------------------------------------------------------------


def test_she_keeps_an_idea_and_asks_when_none_is_given():
    assert (
        final(do="add", text="Why trucks have chains")
        == "Saved: “Why trucks have chains”."
    )
    assert final(
        do="add", text="Black holes", channel="Dharma Lab", day="tomorrow"
    ) == ("Saved: “Black holes” for Dharma Lab. It's planned for tomorrow.")
    assert (
        final(do="add", text="why trucks have chains")
        == "That idea is already in your bank."
    )
    asked = do(do="add")
    assert asked["ask"] == "What's the idea?"
    assert (
        ideas.answer(asked["state"], "How a zip works.")["final"]
        == "Saved: “How a zip works”."
    )
    assert (
        ideas.answer(do(do="add")["state"], "leave it")["final"]
        == "Okay, I'll leave it."
    )
    assert len(ideas.everything()) == 3


def test_she_keeps_it_in_hindi_too():
    assert (
        final("आइडिया सेव करो", do="add", text="ट्रक में चेन क्यों होती है")
        == "सेव कर लिया: “ट्रक में चेन क्यों होती है”।"
    )
    assert do("आइडिया सेव करो", do="add")["ask"] == "आइडिया क्या है?"
    assert (
        final("आइडिया सेव करो", do="add", text="ट्रक में चेन क्यों होती है")
        == "यह आइडिया पहले से आपके बैंक में है।"
    )
    assert (
        final("इसे कल के लिए रखो", do="plan", text="it", day="kal")
        == "“ट्रक में चेन क्यों होती है” कल के लिए रख दिया।"
    )
    assert (
        final("ट्रक वाला वीडियो हो गया", do="done", text="ट्रक वाला")
        == "“ट्रक में चेन क्यों होती है” पूरा हुआ, निशान लगा दिया।"
    )


def test_she_plans_moves_and_unplans_an_idea():
    a = ideas.add("Why trucks have chains")
    assert (
        final(do="plan", text="the trucks idea", day="tomorrow")
        == "“Why trucks have chains” is planned for tomorrow."
    )
    assert ideas.everything()[0]["day"] == iso(1)
    assert (
        final(do="plan", text="trucks", day=iso(3))
        == f"“Why trucks have chains” moved to {ideas.day_name(iso(3), False)}."
    )
    assert (
        final(do="unplan", text="it")
        == "“Why trucks have chains” is off the calendar and back in your ideas."
    )
    assert ideas.everything()[0]["day"] == "" and ideas.everything()[0]["id"] == a["id"]
    assert (
        final(do="unplan", text="trucks") == "I don't have an idea like that."
    )  # nothing planned fits


def test_planning_something_new_keeps_it_as_an_idea_with_its_day():
    assert final(
        do="plan", text="volcano lightning", day="tomorrow", channel="Fire Lab"
    ) == ("New idea “volcano lightning” for Fire Lab, planned for tomorrow.")
    assert [(x["text"], x["day"], x["channel"]) for x in ideas.everything()] == [
        ("volcano lightning", iso(1), "UC1")
    ]
    assert (
        final(do="plan", text="quasars") == "I don't have an idea like that."
    )  # no day: nothing is made up


def test_she_asks_for_the_day_and_takes_the_answer():
    ideas.add("Why trucks have chains")
    asked = do(do="plan", text="trucks")
    assert asked["ask"] == "Which day?"
    assert ideas.answer(asked["state"], "what's the weather") is None  # they moved on
    assert (
        ideas.answer(asked["state"], "tomorrow")["final"]
        == "“Why trucks have chains” is planned for tomorrow."
    )
    assert do(do="plan", text="trucks", day="sometime soon")["ask"] == "Which day?"


def test_she_asks_which_one_when_two_fit():
    a = ideas.add("Why trucks have chains")
    b = ideas.add("Why planes have winglets")
    asked = do(do="plan", text="why", day="tomorrow")
    assert (
        asked["ask"]
        == "Which one: “Why trucks have chains”, or “Why planes have winglets”?"
    )
    assert (
        ideas.answer(asked["state"], "the second one")["final"]
        == "“Why planes have winglets” is planned for tomorrow."
    )
    asked = do(do="done", text="why")
    assert (
        ideas.answer(asked["state"], "the trucks one")["final"]
        == "Marked “Why trucks have chains” as done."
    )
    assert ideas.answer(asked["state"], "hmm something else entirely") is None
    states = {x["id"]: ideas.state(x) for x in ideas.everything()}
    assert states == {a["id"]: "done", b["id"]: "planned"}


def test_she_marks_done_and_removes():
    ideas.add("Why trucks have chains")
    ideas.add("Black holes")
    assert (
        final(do="done", text="trucks video")
        == "Marked “Why trucks have chains” as done."
    )
    assert (
        final(do="done", text="trucks") == "I don't have an idea like that."
    )  # already done
    assert (
        final(do="remove", text="trucks")
        == "Removed “Why trucks have chains” from your ideas."
    )
    assert final(do="remove", text="volcano") == "I don't have an idea like that."
    assert do(do="remove")["ask"] == "Which idea?"
    assert [x["text"] for x in ideas.everything()] == ["Black holes"]
    assert do(do="dance").startswith("Not done: idea_desk does")


def test_she_reads_out_the_bank():
    assert (
        final(do="list") == "Your idea bank is empty. Tell me an idea and I'll keep it."
    )
    assert final("मेरे आइडिया बताओ", do="list").startswith(
        "आपके आइडिया बैंक में अभी कुछ नहीं है।"
    )
    for text in ("One", "Two", "Three", "Four", "Five"):
        ideas.add(text)
    ideas.add("Black holes", day=iso(1))
    assert final(do="list") == (
        "5 ideas are waiting: “One”, “Two”, “Three”, “Four”, and 1 more. 1 is planned: “Black holes” tomorrow."
    )
    assert final("मेरे आइडिया बताओ", do="list") == (
        "5 आइडिया बाकी हैं: “One”, “Two”, “Three”, “Four”, और 1 और। 1 प्लान में है: कल “Black holes”।"
    )
    for row in ideas.everything():
        if not row["day"]:
            ideas.remove(row["id"])
    assert (
        final(do="list")
        == "No idea is waiting without a day. 1 is planned: “Black holes” tomorrow."
    )


def test_she_reads_out_the_week():
    ideas.add("Trucks", "Fire Lab", "2026-12-25")
    done = ideas.add("Planes", day="2026-12-25")
    ideas.change(done["id"], done=True)
    ideas.add("Ships", "ig:firelab", "2026-12-27")
    ideas.add("Next week's one", day="2026-12-29")
    ideas.add("Late one", day="2026-12-15")
    ideas.add("Waiting one")
    assert ideas.say_week(False, "this", THU) == (
        "This week: Friday, “Trucks” for Fire Lab and “Planes”, done. Sunday, “Ships” for Fire Lab on Instagram. "
        "“Late one” from 15 December is still open. 1 idea is waiting without a day."
    )
    assert (
        ideas.say_week(False, "next", THU)
        == "Next week: Tuesday, “Next week's one”. 1 idea is waiting without a day."
    )
    assert ideas.say_week(True, "this", THU) == (
        "इस हफ़्ते: शुक्रवार, Fire Lab के लिए “Trucks” और “Planes” (हो गया)। रविवार, Fire Lab के लिए “Ships”। "
        "15 दिसंबर का “Late one” अभी बाकी है। 1 आइडिया बिना दिन के बाकी है।"
    )
    for row in ideas.everything():
        ideas.remove(row["id"])
    assert ideas.say_week(False, "this", THU) == "Nothing is planned this week."
    assert ideas.say_week(True, "next", THU) == "अगले हफ़्ते कुछ प्लान नहीं है।"


def test_she_reads_out_a_day_and_what_comes_next():
    assert (
        ideas.say_next(False, THU)
        == "Your idea bank is empty. Tell me an idea and I'll keep it."
    )
    ideas.add("Waiting one")
    assert (
        ideas.say_day(False, "2026-12-24", THU)
        == "Nothing is planned for today. 1 idea is waiting without a day."
    )
    assert (
        ideas.say_next(False, THU)
        == "Nothing is planned. Your oldest waiting idea is “Waiting one”."
    )
    ideas.add("Trucks", "Fire Lab", "2026-12-26")
    assert ideas.say_day(False, "2026-12-24", THU) == (
        "Nothing is planned for today. Next is “Trucks” for Fire Lab on Saturday."
    )
    assert (
        ideas.say_day(True, "2026-12-24", THU)
        == "आज के लिए कुछ प्लान नहीं है। अगला है शनिवार को Fire Lab के लिए “Trucks”।"
    )
    assert ideas.say_day(False, "2026-12-26", THU) == "Saturday: “Trucks” for Fire Lab."
    assert (
        ideas.say_next(False, THU)
        == "Next up is “Trucks” for Fire Lab, planned for Saturday."
    )
    assert ideas.say_next(True, THU) == "अगला है Fire Lab के लिए “Trucks”, शनिवार के लिए।"
    ideas.add("Late one", day="2026-12-22")
    assert (
        ideas.say_next(False, THU)
        == "First “Late one”: it was planned for Tuesday and is still open."
    )
    assert final(do="day", day="tomorrow").startswith(
        "Nothing is planned for tomorrow."
    )
    assert final(do="week", week="next").startswith(
        ("Next week:", "Nothing is planned next week.")
    )


def test_the_planned_video_goes_to_claude(home):
    assert final(do="make") == "Nothing is planned. Put an idea on a day first."
    ideas.add("Later one", day=iso(3))
    ideas.add("Why trucks have chains", day=iso(0))
    ideas.add("Waiting one")
    assert (
        final(do="make", skill="raiden") == "Started in Claude: Why trucks have chains"
    )
    assert final(do="make", text="waiting") == "Started in Claude: Waiting one"
    assert final(do="make", text="it") == "Started in Claude: Waiting one"
    assert final(do="make", text="volcano") == "I don't have an idea like that."
    assert home["started"] == [
        ("Why trucks have chains", "raiden"),
        ("Waiting one", ""),
        ("Waiting one", ""),
    ]
    ideas.change(
        ideas.everything()[0]["id"], done=True
    )  # today's is made: the next planned one is next
    assert final(do="make") == "Started in Claude: Later one"


# -- by voice: what she understands ------------------------------------------------------


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(quick, "handle", HANDLE)
    monkeypatch.setattr(steps, "_in_front", lambda app: False)

    def tool(name, args):
        return f"{name} { ({k: v for k, v in args.items() if v not in (None, '')}) }"

    return lambda said: HANDLE(said, is_hindi(said), tool)


@pytest.mark.parametrize(
    ("heard", "does"),
    [
        ("save an idea: why trucks have chains", "{'do': 'add', 'text': 'why trucks have chains'}"),
        ("Save this video idea about black holes.", "{'do': 'add', 'text': 'black holes'}"),
        ("add an idea for Dharma Lab why temples face east",
         "{'do': 'add', 'text': 'why temples face east', 'channel': 'Dharma Lab'}"),
        ("note down an idea how zips work for friday", "{'do': 'add', 'text': 'how zips work', 'day': 'friday'}"),
        ("remember this idea the physics of cricket swing", "{'do': 'add', 'text': 'the physics of cricket swing'}"),
        ("new video idea why the sky is blue", "{'do': 'add', 'text': 'why the sky is blue'}"),
        ("I have a video idea", "{'do': 'add'}"),
        ("save an idea", "{'do': 'add'}"),
        ("ek idea save karo black holes par video", "{'do': 'add', 'text': 'black holes par video'}"),
        ("black holes ka idea save kar lo", "{'do': 'add', 'text': 'black holes'}"),
        ("आइडिया सेव करो ट्रक में चेन क्यों होती है", "{'do': 'add', 'text': 'ट्रक में चेन क्यों होती है'}"),
        ("what are my ideas", "{'do': 'list'}"),
        ("show me my video ideas", "{'do': 'list'}"),
        ("how many ideas do I have", "{'do': 'list'}"),
        ("idea bank dikhao", "{'do': 'list'}"),
        ("मेरे आइडिया बताओ", "{'do': 'list'}"),
        ("kitne ideas bache hain", "{'do': 'list'}"),
        ("what's on my content calendar", "{'do': 'week', 'week': 'this'}"),
        ("show me the content calendar for next week", "{'do': 'week', 'week': 'next'}"),
        ("what's my plan for this week", "{'do': 'week', 'week': 'this'}"),
        ("what am I making today", "{'do': 'day', 'day': 'today'}"),
        ("what am I uploading on friday", "{'do': 'day', 'day': 'friday'}"),
        ("what video is planned for tomorrow", "{'do': 'day', 'day': 'tomorrow'}"),
        ("is hafte ka plan kya hai", "{'do': 'week', 'week': 'this'}"),
        ("कल क्या बनाना है", "{'do': 'day', 'day': 'kal'}"),
        ("aaj kaun sa video banana hai", "{'do': 'day', 'day': 'aaj'}"),
        ("what should I make next", "{'do': 'next'}"),
        ("what's my next video", "{'do': 'next'}"),
        ("agla video kaun sa hai", "{'do': 'next'}"),
        ("ab kya banau", "{'do': 'next'}"),
        ("plan a video on volcano lightning for friday", "{'do': 'plan', 'text': 'volcano lightning', 'day': 'friday'}"),
        ("schedule the pyramids video for Fire Lab on saturday",
         "{'do': 'plan', 'text': 'pyramids', 'day': 'saturday', 'channel': 'Fire Lab'}"),
        ("shukravar ko pyramids wala video rakho", "{'do': 'plan', 'text': 'pyramids', 'day': 'shukravar'}"),
        ("kal pyramids par video banana hai", "{'do': 'plan', 'text': 'pyramids', 'day': 'kal'}"),
        ("शुक्रवार को पिरामिड वाला वीडियो रखो", "{'do': 'plan', 'text': 'पिरामिड', 'day': 'shukravar'}"),
        ("delete the pyramids idea", "{'do': 'remove', 'text': 'pyramids'}"),
        ("remove the idea about pyramids from my idea bank", "{'do': 'remove', 'text': 'pyramids'}"),
        ("pyramids wala idea hatao", "{'do': 'remove', 'text': 'pyramids'}"),
        ("make today's video", "{'do': 'make'}"),
        ("make today's video with the raiden skill", "{'do': 'make', 'skill': 'raiden'}"),
        ("start my next idea in claude", "{'do': 'make'}"),
        ("aaj ka video banao", "{'do': 'make'}"),
        ("agla video shuru karo", "{'do': 'make'}"),
    ],
)  # fmt: skip
def test_idea_phrases(ask, heard, does):
    assert ask(heard) == (does and f"idea_desk {does}")


def test_an_idea_in_the_bank_is_known_by_a_few_words(ask):
    ideas.add("Why trucks have chains")
    ideas.add("Black holes", day=iso(2))
    assert (
        ask("plan the trucks idea for friday")
        == "idea_desk {'do': 'plan', 'text': 'trucks', 'day': 'friday'}"
    )
    assert (
        ask("move black holes to monday")
        == "idea_desk {'do': 'plan', 'text': 'black holes', 'day': 'monday'}"
    )
    ideas._LAST["id"] = ""
    assert ask("put it on saturday") is None  # nothing was spoken of yet
    ideas._LAST["id"] = ideas.everything()[0]["id"]
    assert (
        ask("put it on saturday")
        == "idea_desk {'do': 'plan', 'text': 'it', 'day': 'saturday'}"
    )
    assert ask("plan the trucks video") == "idea_desk {'do': 'plan', 'text': 'trucks'}"
    assert (
        ask("mark the trucks video as done")
        == "idea_desk {'do': 'done', 'text': 'trucks'}"
    )
    assert (
        ask("the trucks video is done") == "idea_desk {'do': 'done', 'text': 'trucks'}"
    )
    assert (
        ask("I have uploaded the black holes video")
        == "idea_desk {'do': 'done', 'text': 'black holes'}"
    )
    assert (
        ask("trucks wala video ho gaya") == "idea_desk {'do': 'done', 'text': 'trucks'}"
    )
    assert (
        ask("take black holes off the calendar")
        == "idea_desk {'do': 'unplan', 'text': 'black holes'}"
    )
    assert (
        ask("black holes wala video calendar se hatao")
        == "idea_desk {'do': 'unplan', 'text': 'black holes'}"
    )
    assert (
        ask("take the trucks idea off the calendar") is None
    )  # it has no day: not hers to answer


@pytest.mark.parametrize(
    "heard",
    ["schedule a meeting for friday", "set a reminder for tomorrow", "remind me to call mom tomorrow",
     "what's on my calendar today", "put the kettle on", "schedule a video call for friday",
     "mark the task as done", "delete the file notes", "move the window to the left", "play the next video",
     "what's next", "I have an idea", "that's a good idea", "remove the meeting from my calendar",
     "mera video ban gaya", "the video is ready", "plan a trip for saturday", "what do you think of this idea?",
     "what's the plan", "how many videos did I upload this week", "kal mausam kaisa hai", "kal subah 8 baje jagana"],
)  # fmt: skip
def test_other_requests_are_not_taken_for_ideas(ask, heard):
    assert "idea_desk" not in str(ask(heard))


def test_other_tools_keep_their_phrases(ask):
    assert ask("make a video on black holes with the raiden skill") == (
        "claude_video {'topic': 'black holes', 'skill': 'raiden'}"
    )
    assert ask("remember that my studio is in Pune").startswith(
        "Okay"
    ) or "remember" in ask("remember that my studio is in Pune")
    assert ask("give me my brief") == "creator_desk {'do': 'brief'}"
    assert "creator_desk" in ask("make me a plan for this week")


# -- the brief and the report ------------------------------------------------------------


def test_the_brief_line_names_todays_plan_and_what_is_still_open():
    assert ideas.brief_line(False, THU) == ""
    ideas.add("Trucks", "Fire Lab", "2026-12-24")
    ideas.add("Later", day="2026-12-26")
    assert ideas.brief_line(False, THU) == "Planned for today: “Trucks” for Fire Lab."
    ideas.add("Ships", day="2026-12-24")
    ideas.add("Planes", day="2026-12-24")
    ideas.add("Late one", day="2026-12-23")
    assert ideas.brief_line(False, THU) == (
        "Planned for today: “Trucks” for Fire Lab and “Ships” and 1 more. “Late one” from yesterday is still open."
    )
    assert ideas.brief_line(True, THU) == (
        "आज का प्लान: Fire Lab के लिए “Trucks” और “Ships” और 1 और। कल का “Late one” अभी बाकी है।"
    )
    ideas.add("Older", day="2026-12-10")
    assert ideas.brief_line(False, THU).endswith(
        "2 planned videos from earlier are still open."
    )


def test_the_daily_brief_tells_todays_plan_even_without_a_channel(monkeypatch):
    from trinity import nap
    from trinity.server import assistant_tools

    creator._store({"channels": [], "goals": []})
    said = []
    monkeypatch.setattr(
        assistant_tools, "push_event", lambda kind, text: said.append((kind, text))
    )
    monkeypatch.setattr(nap, "asleep", lambda: False)
    monkeypatch.setattr(cb, "_hindi", lambda: False)
    cb._TRIES.update(day="", n=0, next=0.0)
    nine = datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=30)
    assert (
        cb.tick(nine) == [] and said == []
    )  # no channel and nothing planned: nothing to tell
    ideas.add("Why trucks have chains", day=TODAY.isoformat())
    assert cb.tick(nine) == ["brief"]
    assert said == [
        (
            "brief",
            "Good morning. Here's your brief. Planned for today: “Why trucks have chains”.",
        )
    ]
    assert cb.tick(nine) == []
    assert cb.brief(False) == "Planned for today: “Why trucks have chains”."


def test_the_report_carries_the_calendar():
    assert ideas.report_lines(False, THU) == []
    ideas.add("Trucks", "Fire Lab", "2026-12-25")
    made = ideas.add("Planes", day="2026-12-22")
    ideas.change(made["id"], done=True)
    ideas.add("Next week's one", day="2026-12-29")
    ideas.add("Late one", day="2026-12-15")
    ideas.add("Waiting one")
    assert ideas.report_lines(False, THU) == [
        "## Calendar",
        "- Tue 22 Dec: “Planes”, done",
        "- Fri 25 Dec: “Trucks” (Fire Lab)",
        "- Planned earlier and still open: “Late one”",
        "- Ideas waiting without a day: 1, such as “Waiting one”",
    ]
    assert "- Tue 29 Dec: “Next week's one”" in ideas.report_lines(True, THU)
    for row in ideas.everything():
        if row["day"]:
            ideas.remove(row["id"])
    assert ideas.report_lines(False, THU)[1] == "- Nothing is planned this week."


# -- the dashboard -----------------------------------------------------------------------


def test_the_dashboard_keeps_plans_and_removes_ideas():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from trinity.server.dashboard_routes import router

    app = FastAPI()
    app.include_router(router)
    web = TestClient(app, base_url="http://127.0.0.1:8000")
    first = web.get("/v1/trinity/ideas").json()
    assert first["ideas"] == [] and first["today"] == TODAY.isoformat()
    assert [c["name"] for c in first["channels"]] == [
        "Fire Lab",
        "Fire Lab",
        "Dharma Lab",
    ]
    view = web.post(
        "/v1/trinity/ideas", json={"text": "Why trucks have chains", "channel": "UC2"}
    ).json()
    ident = view["ideas"][0]["id"]
    assert view["ideas"][0]["channel_name"] == "Dharma Lab"
    assert (
        web.post(
            "/v1/trinity/ideas", json={"text": "why trucks have chains"}
        ).status_code
        == 400
    )
    assert web.post("/v1/trinity/ideas", json={"text": ""}).status_code == 422
    assert (
        web.post("/v1/trinity/ideas", json={"text": "x", "day": "soon"}).status_code
        == 400
    )
    view = web.post(
        f"/v1/trinity/ideas/{ident}", json={"day": iso(2), "channel": ""}
    ).json()
    assert (view["ideas"][0]["day"], view["ideas"][0]["channel"]) == (iso(2), "")
    view = web.post(
        f"/v1/trinity/ideas/{ident}",
        json={"done": True, "text": "Why lorries have chains"},
    ).json()
    assert (view["ideas"][0]["done"], view["ideas"][0]["text"]) == (
        True,
        "Why lorries have chains",
    )
    assert web.post("/v1/trinity/ideas/nope", json={"done": True}).status_code == 400
    assert web.post(f"/v1/trinity/ideas/{ident}/remove", json={}).json()["ideas"] == []
    assert web.post(f"/v1/trinity/ideas/{ident}/remove", json={}).status_code == 404
