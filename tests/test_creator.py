"""Her creator desk: the user's channels, this week's uploads, goals, the report,
and handing a video job to Claude."""

import sys
import time
from datetime import date, datetime, timedelta

import pytest

from trinity.server import claude_desk, creator, instagram, quick, steps
from trinity.server import creator_brief as cb
from trinity.server import research as r
from trinity.server import youtube as y
from trinity.trinity_voice import is_hindi

HANDLE = quick.handle
MONDAY = creator.week_start()
TODAY = date.today()


def fig(ident="UC1", name="Fire Lab", subs=12300, views=1_234_567, videos=240):
    return {"id": ident, "name": name, "handle": "@firelab", "url": f"https://www.youtube.com/channel/{ident}",
            "subscribers": subs, "subscribers_text": creator.short(subs), "views": views, "videos": videos,
            "joined": "Jan 1, 2024"}  # fmt: skip


def up(n, at, short=False, views=1000):
    return {
        "id": f"v{n}",
        "title": f"Video {n}",
        "at": at,
        "views": views,
        "short": short,
        "url": f"https://y/{n}",
    }


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(creator, "get_config_dir", lambda: tmp_path)
    monkeypatch.setattr(r, "get_config_dir", lambda: tmp_path)
    creator._CACHE.update(at=0.0, data=None)
    figs = {
        "/channel/UC1": fig(),
        "/channel/UC2": fig("UC2", "Dharma Lab", 800, 90_000, 31),
    }
    ups = {
        "UC1": [
            up(1, MONDAY + 3600),
            up(2, MONDAY + 7200, short=True),
            up(3, MONDAY - 3600),
        ],
        "UC2": [up(4, MONDAY + 60)],
    }
    monkeypatch.setattr(
        y,
        "find_channel",
        lambda who: {
            "name": who,
            "path": "/channel/UC2" if "dharma" in who.lower() else "/channel/UC1",
        },
    )
    monkeypatch.setattr(creator, "figures", lambda path: dict(figs[path]))
    monkeypatch.setattr(creator, "uploads", lambda ident: list(ups[ident]))
    pages = {"firelab": ig("firelab", "Fire Lab", 5400, 88, [post("AAA", MONDAY + 600, reel=True, plays=9000),
                                                           post("BBB", MONDAY + 7200, likes=120),
                                                           post("CCC", MONDAY - 86400)])}  # fmt: skip

    def read(name, fresh=False):
        if name not in pages:
            raise instagram.NotFound(f"Instagram has no page called @{name}.")
        if isinstance(pages[name], Exception):
            raise pages[name]
        return {**pages[name], "posts": list(pages[name]["posts"])}

    monkeypatch.setattr(instagram, "read", read)
    from trinity.server import assistant_tools

    monkeypatch.setattr(assistant_tools, "push_event", lambda kind, text: None)
    return {"figs": figs, "ups": ups, "dir": tmp_path, "pages": pages}


def post(code, at, reel=False, plays=0, likes=0, text=""):
    return {"id": code, "title": text, "at": at, "views": plays, "likes": likes, "comments": 0, "short": reel,
            "url": f"https://www.instagram.com/{'reel' if reel else 'p'}/{code}/"}  # fmt: skip


def ig(name, full, followers, posts, newest=(), signed_in=True):
    return {"id": f"ig:{name}", "kind": "instagram", "name": full, "handle": f"@{name}",
            "url": f"https://www.instagram.com/{name}/", "subscribers": followers, "subscribers_text": "", "views": 0,
            "videos": posts, "following": 12, "private": False, "posts": list(newest), "signed_in": signed_in}  # fmt: skip


def note(ident, days_ago, **numbers):
    creator._note(
        {"id": ident, "subscribers": 0, "views": 0, "videos": 0, **numbers},
        (TODAY - timedelta(days=days_ago)).isoformat(),
    )


def test_the_week_starts_on_monday_midnight():
    start = datetime.fromtimestamp(
        creator.week_start(datetime(2026, 12, 24, 15, 30).timestamp())
    )
    assert (start.year, start.month, start.day, start.hour, start.weekday()) == (
        2026,
        12,
        21,
        0,
        0,
    )


def test_a_channel_is_added_once_listed_and_removed():
    assert creator.add("Fire Lab")["name"] == "Fire Lab"
    with pytest.raises(ValueError, match="already tracking Fire Lab"):
        creator.add("fire lab")
    with pytest.raises(ValueError, match="Which channel"):
        creator.add("  ")
    assert [c["name"] for c in creator.channels()] == ["Fire Lab"]
    assert (
        creator.remove("the fire lab channel") == "Fire Lab"
        and creator.channels() == []
    )
    assert creator.remove("nothing") == ""


def test_a_channel_youtube_does_not_know_is_said_plainly(monkeypatch):
    def none(who):
        raise y.NotFound(f"I couldn't find a channel called {who}")

    monkeypatch.setattr(y, "find_channel", none)
    with pytest.raises(ValueError, match="couldn't find a channel called Nobody"):
        creator.add("Nobody")


def test_this_weeks_uploads_are_counted_from_monday(home):
    creator.add("Fire Lab")
    creator.add("Dharma Lab")
    view = creator.overview()
    fire, dharma = view["channels"]
    assert (fire["week"], fire["week_shorts"], fire["week_full"], dharma["week"]) == (
        2,
        1,
        False,
        1,
    )
    assert (
        creator.say_week(False)
        == "This week, since Monday, you uploaded 3 videos, 1 of them Shorts: 2 on Fire Lab, 1 on Dharma Lab."
    )
    assert (
        creator.say_week(False, "dharma lab")
        == "This week, since Monday, you uploaded 1 video on Dharma Lab."
    )
    assert creator.say_week(True).startswith(
        "इस हफ़्ते, सोमवार से अब तक, आपने 3 वीडियो अपलोड किए, जिनमें 1 शॉर्ट्स हैं: Fire Lab पर 2"
    )
    home["ups"]["UC1"] = [
        up(n, MONDAY + n) for n in range(15)
    ]  # the feed holds 15: there may be more
    creator.overview(fresh=True)
    assert "15 or more videos on Fire Lab" in creator.say_week(False, "Fire Lab")


def test_nothing_uploaded_and_no_channel_are_said():
    assert creator.say_stats(False).startswith(
        "I'm not tracking a channel of yours yet"
    )
    assert creator.say_week(True).startswith("अभी आपका कोई चैनल जुड़ा नहीं है")


def test_stats_are_said_short_in_both_languages():
    creator.add("Fire Lab")
    assert (
        creator.say_stats(False)
        == "Fire Lab: 12.3K subscribers, 1.2M views, 240 videos, 2 uploaded this week."
    )
    assert (
        creator.say_stats(True)
        == "Fire Lab: 12.3 हज़ार सब्सक्राइबर, 12.3 लाख व्यूज़, 240 वीडियो, इस हफ़्ते 2 अपलोड।"
    )
    assert (
        creator.short(950),
        creator.short(1_500_000),
        creator.short(25_000_000, True),
    ) == ("950", "1.5M", "2.5 करोड़")


def test_one_channel_failing_does_not_hide_the_other(monkeypatch, home):
    creator.add("Fire Lab")
    creator.add("Dharma Lab")

    def broken(path):
        if path.endswith("UC1"):
            raise y.NotFound("gone")
        return dict(home["figs"][path])

    monkeypatch.setattr(creator, "figures", broken)
    view = creator.overview(fresh=True)
    assert view["channels"][0]["error"] and view["channels"][1]["subscribers"] == 800
    assert "Dharma Lab: 800 subscribers" in creator.say_stats(False)


def test_her_pace_comes_from_her_daily_notes():
    assert creator.pace("UC1", "subscribers") is None
    note("UC1", 4, subscribers=1000, views=5000)
    assert creator.pace("UC1", "subscribers") is None  # one day says nothing
    note("UC1", 0, subscribers=1400, views=9000)
    note("UC1", 0, subscribers=1400, views=9000)  # the same note twice is one
    assert (
        creator.pace("UC1", "subscribers") == 100
        and creator.pace("UC1", "views") == 1000
    )
    note("UC1", 60, subscribers=1)  # older than four weeks: not counted
    assert creator.pace("UC1", "subscribers") == 100
    assert len(creator._notes().read_text(encoding="utf-8").splitlines()) == 3


def test_a_goal_says_what_is_left_what_it_needs_and_whether_the_pace_is_enough():
    creator.add("Fire Lab")
    by = (TODAY + timedelta(days=100)).isoformat()
    goal = creator.add_goal("", "subscribers", 100_000, by)
    assert goal["channel_name"] == "Fire Lab"
    g = creator.overview(fresh=True)["goals"][0]
    assert (
        g["now"],
        g["left"],
        g["percent"],
        g["days_left"],
        g["need"],
        g["on_track"],
    ) == (12300, 87700, 12, 100, 877.0, None)
    assert creator.goal_line(g, False) == (
        "Fire Lab: 12.3K of 100K subscribers, 12%. 100 days left: that needs 877 a day. "
        "I need a few days of numbers to tell your pace."
    )
    note("UC1", 10, subscribers=11300)
    g = creator.overview(fresh=True)["goals"][0]
    assert g["pace"] == 100 and g["on_track"] is False
    assert creator.goal_line(g, False).endswith(
        "that needs 877 a day, and you gain about 100 a day: you are behind."
    )
    assert "आप पीछे चल रहे हैं" in creator.goal_line(g, True)
    creator.add_goal("fire lab", "subscribers", 12_000)  # a new one replaces the old
    g = creator.overview(fresh=True)["goals"]
    assert (
        len(g) == 1
        and g[0]["reached"]
        and "is reached" in creator.goal_line(g[0], False)
    )


def test_a_weekly_upload_goal():
    creator.add("Fire Lab")
    creator.add_goal("Fire Lab", "videos_week", 5, "2030-01-01")
    g = creator.overview(fresh=True)["goals"][0]
    assert (g["now"], g["left"], g["by"], g["reached"]) == (2, 3, "", False)
    assert (
        creator.goal_line(g, False)
        == "Fire Lab: 2 of 5 uploads this week, 3 more by Sunday."
    )
    assert creator.say_goals(False) == creator.goal_line(g, False)
    assert creator.remove_goal(g["id"]) and not creator.remove_goal(g["id"])
    assert creator.say_goals(False).startswith("No goal is set yet")


@pytest.mark.parametrize(
    ("args", "why"),
    [
        (("", "likes", 5), "subscribers, views, or videos a week"),
        (("", "views", "many"), "as a number"),
        (("", "views", 0), "as a number"),
        (("", "views", 5, "2020-01-01"), "has passed"),
        (("", "views", 5, "next June"), "I need a date"),
        (("", "views", 5), "Which channel is the goal for"),
        (("Nobody", "views", 5), "Which channel is the goal for"),
    ],
)
def test_a_goal_that_cannot_be_set_says_why(args, why):
    creator.add("Fire Lab")
    creator.add("Dharma Lab")
    with pytest.raises(ValueError, match=why):
        creator.add_goal(*args)


def test_a_goal_needs_a_channel_first():
    with pytest.raises(ValueError, match="Add your channel first"):
        creator.add_goal("", "views", 5)


def finish(report):
    end = time.monotonic() + 5
    while report["id"] in r._RUNNING and time.monotonic() < end:
        time.sleep(0.01)
    return r.read(report["id"])


def test_the_report_has_the_numbers_the_weeks_uploads_and_a_plan(monkeypatch):
    creator.add("Fire Lab")
    creator.add_goal("", "videos_week", 5)
    asked = []
    monkeypatch.setattr(
        r,
        "_ask_ai",
        lambda p, long=False: (
            asked.append(p) or ("- Make 3 more videos.\n- Post a Short daily.", "ai")
        ),
    )
    done = finish(r.start("creator", said="send me the report"))
    assert done["status"] == "done" and done["title"].startswith(
        "Your channels: report and plan"
    )
    text = done["text"]
    assert (
        "## Fire Lab" in text
        and "12.3K subscribers, 1,234,567 views, 240 videos" in text
    )
    assert (
        "Uploaded this week (since Monday): 2, 1 of them Shorts. Last 7 days:" in text
    )
    assert "## Goals\n- Fire Lab: 2 of 5 uploads this week, 3 more by Sunday." in text
    assert text.endswith(
        "## Plan for this week\n- Make 3 more videos.\n- Post a Short daily."
    )
    assert [v["title"] for v in done["videos"]] == ["Video 2", "Video 1"] and done[
        "videos"
    ][0]["channel"] == "Fire Lab"
    assert "12.3K subscribers" in asked[0] and "never invent one" in asked[0]


def test_the_report_keeps_its_numbers_when_no_ai_answers(monkeypatch):
    creator.add("Fire Lab")

    def down(p, long=False):
        raise RuntimeError("no AI")

    monkeypatch.setattr(r, "_ask_ai", down)
    done = finish(r.start("creator"))
    assert (
        done["status"] == "done"
        and "## Plan" not in done["text"]
        and "## Fire Lab" in done["text"]
    )
    assert any("plan could not be written" in n for n in done["notes"])


def test_the_report_without_a_channel_says_to_add_one():
    done = finish(r.start("creator"))
    assert done["status"] == "failed" and "not tracking a channel" in done["error"]


def test_her_tool_answers_are_final_and_errors_are_plain():
    assert "ask" in creator.run("creator_desk", {"do": "stats"}, "check my stats")
    added = creator.run(
        "creator_desk", {"do": "add", "channel": "Fire Lab"}, "add my channel Fire Lab"
    )["final"]
    assert (
        added
        == "Added Fire Lab: 12.3K subscribers, 240 videos. I'll check it every day from now."
    )
    assert (
        creator.run("creator_desk", {"do": "add", "channel": "Fire Lab"}, "x")
        == "Not done: I'm already tracking Fire Lab."
    )
    assert (
        creator.run("creator_desk", {"do": "list"}, "my channels")["final"]
        == "Your channels: Fire Lab."
    )
    assert creator.run("creator_desk", {"do": "week"}, "इस हफ्ते कितने वीडियो")[
        "final"
    ].startswith("इस हफ़्ते")
    set_ = creator.run(
        "creator_desk", {"do": "goal", "metric": "views", "target": 2_000_000}, "x"
    )["final"]
    assert set_.startswith("Goal set. Fire Lab: 1.2M of 2M views, 62%.")
    assert creator.run(
        "creator_desk", {"do": "goal", "metric": "views"}, "x"
    ).startswith("Not done: How many?")
    assert (
        creator.run("creator_desk", {"do": "remove", "channel": "Fire Lab"}, "x")[
            "final"
        ]
        == "I've stopped tracking Fire Lab."
    )


def test_the_dashboard_can_ask_for_all_of_it():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from trinity.server.dashboard_routes import router

    app = FastAPI()
    app.include_router(router)
    web = TestClient(app, base_url="http://127.0.0.1:8000")
    assert (
        web.get(
            "/v1/trinity/creator", headers={"origin": "https://evil.example"}
        ).status_code
        == 403
    )
    assert web.get("/v1/trinity/creator").json()["channels"] == []
    assert (
        web.post("/v1/trinity/creator/report", json={}).json()["detail"]
        == "Add your channel first."
    )
    assert web.post(
        "/v1/trinity/creator/channels", json={"who": "Fire Lab"}
    ).json() == {"ok": True, "name": "Fire Lab"}
    assert (
        web.post("/v1/trinity/creator/channels", json={"who": "Fire Lab"}).json()[
            "detail"
        ]
        == "I'm already tracking Fire Lab."
    )
    goal = web.post(
        "/v1/trinity/creator/goals",
        json={"channel": "UC1", "metric": "videos_week", "target": 4},
    ).json()
    view = web.get("/v1/trinity/creator").json()
    assert view["channels"][0]["week"] == 2 and view["goals"][0]["id"] == goal["id"]
    assert web.post(
        f"/v1/trinity/creator/goals/{goal['id']}/remove", json={}
    ).json() == {"ok": True}
    assert web.post("/v1/trinity/creator/channels/UC1/remove", json={}).json() == {
        "ok": True
    }


# -- said aloud ----------------------------------------------------------------------------


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(quick, "handle", HANDLE)
    monkeypatch.setattr(steps, "_in_front", lambda app: False)

    def tool(name, args):
        return f"{name} { ({k: v for k, v in args.items() if v not in (None, '')}) }"

    return lambda said: HANDLE(said, is_hindi(said), tool)


@pytest.mark.parametrize(
    ("said", "does"),
    [
        (
            "check my YouTube stats",
            "creator_desk {'do': 'stats', 'channel': 'youtube'}",
        ),
        ("check my stats", "creator_desk {'do': 'stats'}"),
        (
            "check the YouTube starts",
            "creator_desk {'do': 'stats', 'channel': 'youtube'}",
        ),  # how the ear wrote "stats"
        ("मेरे यूट्यूब स्टैट्स चेक करो", "creator_desk {'do': 'stats', 'channel': 'youtube'}"),
        ("how many videos have I uploaded this week", "creator_desk {'do': 'week'}"),
        ("इस हफ्ते मैंने कितने वीडियो अपलोड किए", "creator_desk {'do': 'week'}"),
        ("is hafte kitne videos upload hue", "creator_desk {'do': 'week'}"),
        ("send me the weekly report", "creator_desk {'do': 'report'}"),
        ("prepare me a plan", "creator_desk {'do': 'report'}"),
        ("where are we lagging", "creator_desk {'do': 'report'}"),
        ("how close am I to my goal", "creator_desk {'do': 'goals'}"),
        ("mera goal kitna door hai", "creator_desk {'do': 'goals'}"),
        (
            "add my channel Fire Spitter",
            "creator_desk {'do': 'add', 'kind': 'youtube', 'channel': 'Fire Spitter'}",
        ),
        (
            "मेरा चैनल जोड़ो फायर स्पिटर",
            "creator_desk {'do': 'add', 'kind': 'youtube', 'channel': 'फायर स्पिटर'}",
        ),
        ("my channels", "creator_desk {'do': 'list'}"),
        ("check my Instagram", "creator_desk {'do': 'stats', 'channel': 'instagram'}"),
        (
            "how is my instagram page doing",
            "creator_desk {'do': 'stats', 'channel': 'instagram'}",
        ),
        (
            "how many followers do I have",
            "creator_desk {'do': 'stats', 'channel': 'instagram'}",
        ),
        (
            "how many subscribers do I have",
            "creator_desk {'do': 'stats', 'channel': 'youtube'}",
        ),
        (
            "मेरे इंस्टाग्राम पर कितने फॉलोअर्स हैं",
            "creator_desk {'do': 'stats', 'channel': 'instagram'}",
        ),
        (
            "mere kitne subscribers hain",
            "creator_desk {'do': 'stats', 'channel': 'youtube'}",
        ),
        (
            "how many reels did I post this week",
            "creator_desk {'do': 'week', 'channel': 'instagram'}",
        ),
        (
            "इस हफ्ते मैंने कितनी रील्स पोस्ट की",
            "creator_desk {'do': 'week', 'channel': 'instagram'}",
        ),
        ("send me the instagram report", "creator_desk {'do': 'report'}"),
        ("my instagram pages", "creator_desk {'do': 'list', 'channel': 'instagram'}"),
        (
            "add my Instagram page fire lab",
            "creator_desk {'do': 'add', 'kind': 'instagram', 'channel': 'fire lab'}",
        ),
        (
            "add firelab on instagram",
            "creator_desk {'do': 'add', 'kind': 'instagram', 'channel': 'firelab'}",
        ),
        ("add my instagram", "creator_desk {'do': 'add', 'kind': 'instagram'}"),
        ("मेरा इंस्टाग्राम पेज जोड़ो", "creator_desk {'do': 'add', 'kind': 'instagram'}"),
        (
            "I want to generate video on black holes",
            "claude_video {'topic': 'black holes'}",
        ),
        (
            "make a video on black holes using the arya explores skill",
            "claude_video {'topic': 'black holes', 'skill': 'arya explores'}",
        ),
        (
            "make a video about why trucks have chains with raiden",
            "claude_video {'topic': 'why trucks have chains', 'skill': 'raiden'}",
        ),
        (
            "use the devotee skill to make a video on Jagannath temple",
            "claude_video {'topic': 'Jagannath temple', 'skill': 'devotee'}",
        ),
        (
            "ब्लैक होल पर आर्या एक्सप्लोर्स स्किल से वीडियो बनाओ",
            "claude_video {'topic': 'ब्लैक होल', 'skill': 'आर्या एक्सप्लोर्स'}",
        ),
        (
            "UPI par video banao raiden skill se",
            "claude_video {'topic': 'UPI', 'skill': 'raiden'}",
        ),
        ("is Claude done?", "claude_status {}"),
        ("Claude ka kaam ho gaya kya", "claude_status {}"),
    ],
)
def test_creator_requests_need_no_ai(ask, said, does):
    assert ask(said) == does


def test_a_named_channel_narrows_the_answer(ask):
    creator.add("Fire Lab")
    assert (
        ask("how many videos did I upload this week on Fire Lab")
        == "creator_desk {'do': 'week', 'channel': 'Fire Lab'}"
    )


@pytest.mark.parametrize(
    "said",
    [
        "make a plan for my birthday",
        "make a video on this topic",
        "play a video on youtube",
        "what is my channel name",
        "check my email",
        "how many videos does MrBeast upload",
        "make a folder for videos",
        "open instagram",
        "thank my followers for me",
        "what should I post for my followers",
        "how many followers does Virat Kohli have",
        "post this on instagram",
        "follow natgeo on instagram",
    ],
)
def test_other_requests_are_left_alone(ask, said):
    assert ask(said) is None


def test_research_lists_still_work_beside_it(ask):
    assert ask("find 10 trending videos on artificial intelligence").startswith(
        "background_research"
    )
    assert ask("write a 60 second script on black holes in hindi").startswith(
        "background_research"
    )


# -- Claude --------------------------------------------------------------------------------

HAVE = {
    n: ""
    for n in (
        "aryaxplores",
        "raiden",
        "toon2d",
        "devotee",
        "verse",
        "dharmaspitter",
        "master",
        "spidboy",
    )
}


@pytest.mark.parametrize(
    ("said", "skill"),
    [
        ("arya explores", "aryaxplores"),
        ("the aryaxplores skill", "aryaxplores"),
        ("toon 2d", "toon2d"),
        ("tune 2d", "toon2d"),
        ("dharma spitter", "dharmaspitter"),
        ("spid boy", "spidboy"),
        ("virus", ""),
        ("banana", ""),
        ("cartoon", ""),
    ],
)
def test_a_skill_named_aloud_is_found(said, skill):
    assert claude_desk.pick(said, HAVE) == skill


def test_what_is_typed_into_claude_is_one_line():
    assert claude_desk.prompt("black holes.\n", "raiden", "60 seconds,\nHindi") == (
        "Use the raiden skill. Make a video on: black holes. 60 seconds, Hindi"
    )
    assert claude_desk.prompt("UPI", "") == "Make a video on: UPI."


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
class TestHandingOver:
    @pytest.fixture
    def desk(self, monkeypatch):
        pytest.importorskip("uiautomation")
        from trinity.server import desktop_control as d

        did = []
        front = {"claude": True}
        monkeypatch.setattr(claude_desk, "skills", lambda: dict(HAVE))
        monkeypatch.setattr(claude_desk, "window", lambda: 4242)
        monkeypatch.setattr(claude_desk, "_is_claude", lambda hwnd: front["claude"])
        monkeypatch.setattr(claude_desk, "sessions", lambda: None)
        monkeypatch.setattr(
            claude_desk, "_in_prompt", lambda: front.get("prompt", True)
        )
        monkeypatch.setattr(
            claude_desk, "_to_prompt", lambda hwnd: front.get("reach", False)
        )
        monkeypatch.setattr(
            claude_desk,
            "_watch",
            lambda ident, topic, hi: did.append(("watch", ident, topic)),
        )
        monkeypatch.setattr(claude_desk.time, "sleep", lambda s: None)
        monkeypatch.setattr(
            d, "focus", lambda hwnd: did.append(("focus", hwnd)) or True
        )
        monkeypatch.setattr(d, "press", lambda keys: did.append(("press", keys)))
        monkeypatch.setattr(
            d, "type_text", lambda text, newline="enter": did.append(("type", text))
        )
        return did, front

    def test_a_new_session_gets_the_skill_and_the_topic(self, desk):
        did, _ = desk
        said = claude_desk.start("black holes", "arya explores")
        assert did == [
            ("focus", 4242),
            ("press", "ctrl+n"),
            ("type", "Use the aryaxplores skill. Make a video on: black holes."),
            ("press", "enter"),
        ]
        assert (
            said
            == "Started a new Claude session (aryaxplores skill): black holes. Claude will ask you its questions there."
        )

    def test_no_skill_named_goes_to_master_and_an_unknown_one_is_said(self, desk):
        did, _ = desk
        assert "(master skill)" in claude_desk.start("UPI")
        assert did[2] == ("type", "Use the master skill. Make a video on: UPI.")
        said = claude_desk.start("UPI", "banana")
        assert "I found no skill called “banana”, so master will pick one." in said

    def test_nothing_is_typed_when_claude_is_not_in_front(self, desk):
        did, front = desk
        front["claude"] = False
        assert (
            claude_desk.start("UPI")
            == "Claude didn't come to the front, so I typed nothing."
        )
        assert [step for step, _ in did] == ["focus"]

    def test_no_topic_is_asked_and_a_missing_session_is_told(self, desk, monkeypatch):
        did, _ = desk
        assert (
            claude_desk.start("  ") == "What should the video be about?" and did == []
        )
        monkeypatch.setattr(
            claude_desk,
            "sessions",
            lambda: [{"sessionId": "old", "kind": "interactive"}],
        )
        monkeypatch.setattr(claude_desk, "_began", lambda before, wait=9.0: False)
        assert "didn't see a new Code session appear" in claude_desk.start("UPI")

    def test_nothing_is_typed_when_the_cursor_is_not_in_the_message_box(self, desk):
        did, front = desk
        front["prompt"] = False
        assert (
            "cursor isn't in its message box, so I typed nothing"
            in claude_desk.start("UPI")
        )
        assert [step for step, *_ in did] == ["focus", "press"]

    def test_the_new_session_is_watched(self, desk, monkeypatch):
        did, _ = desk
        monkeypatch.setattr(claude_desk, "sessions", lambda: [])
        monkeypatch.setattr(
            claude_desk,
            "_began",
            lambda before, wait=9.0: {"sessionId": "abc", "kind": "interactive"},
        )
        assert "didn't see" not in claude_desk.start("UPI", "raiden")
        assert did[-1] == ("watch", "abc", "UPI")

    def test_the_cursor_is_put_in_the_message_box_when_it_can_be(self, desk):
        did, front = desk
        front.update(prompt=False, reach=True)
        assert claude_desk.start("UPI", "raiden").startswith(
            "Started a new Claude session (raiden skill)"
        )
        assert did[-2:] == [
            ("type", "Use the raiden skill. Make a video on: UPI."),
            ("press", "enter"),
        ]


def test_she_tells_each_time_claude_stops_and_only_then(monkeypatch):
    looks = iter(["busy", "busy", "idle", "idle", "idle", "busy", "idle", "idle", None])
    monkeypatch.setattr(claude_desk.time, "sleep", lambda s: None)

    def sessions():
        state = next(looks)
        return [] if state is None else [{"sessionId": "abc", "status": state}]

    monkeypatch.setattr(claude_desk, "sessions", sessions)
    told = []
    assert (
        claude_desk._watch_loop("abc", "stopped", 50, told.append) == 2
    )  # once per stop
    assert told == ["stopped", "stopped"]


def test_which_sessions_work_and_which_stopped(monkeypatch):
    rows = [
        {"kind": "interactive", "name": "Arya explores", "status": "idle"},
        {"kind": "interactive", "name": "Black holes video", "status": "busy"},
    ]
    monkeypatch.setattr(claude_desk, "sessions", lambda: rows)
    assert (
        claude_desk.status()
        == "Claude is working on: Black holes video. Stopped, finished or waiting for you: Arya explores."
    )
    assert claude_desk.status(True).startswith(
        "Claude अभी काम कर रहा है: Black holes video।"
    )
    monkeypatch.setattr(claude_desk, "sessions", lambda: [])
    assert claude_desk.status() == "No Claude session is open right now."
    monkeypatch.setattr(claude_desk, "sessions", lambda: None)
    assert claude_desk.status() == "I can't see Claude's sessions on this PC."


def test_with_no_channel_she_asks_for_it_and_takes_the_answer(monkeypatch):
    asked = creator.run("creator_desk", {"do": "stats"}, "check my stats")
    assert (
        asked["ask"]
        == "I'm not tracking a channel of yours yet. Which channel is yours? Tell me its name."
    )
    state = asked["state"]
    assert creator.answer(state, "open YouTube") is None  # a new request, not a name
    assert creator.answer(state, "what is the time") is None
    assert creator.answer(state, "not now") == {"final": "Okay, later then."}
    assert creator.channels() == []
    assert creator.answer(state, "It is Fire Lab.")["final"].startswith(
        "Added Fire Lab: 12.3K subscribers"
    )
    assert [c["name"] for c in creator.channels()] == ["Fire Lab"]


def test_a_name_youtube_does_not_know_is_asked_once_more_then_left(monkeypatch):
    def none(who):
        raise y.NotFound(f"I couldn't find a channel called {who}")

    monkeypatch.setattr(y, "find_channel", none)
    state = creator.run("creator_desk", {"do": "week"}, "इस हफ्ते कितने वीडियो")["state"]
    again = creator.answer(state, "Nobody")
    assert (
        again["ask"] == "I couldn't find a channel called Nobody नाम एक बार फिर बताइए।"
        and again["state"]["tries"] == 1
    )
    last = creator.answer(again["state"], "Nobody Two")
    assert last["final"].endswith("डैशबोर्ड के My channels में उसका लिंक डाल दीजिए।")


def test_her_hints_are_never_a_sentence_the_user_would_repeat():
    # Her echo guard drops what repeats her own words: "Say: add my channel ..." made
    # the user's "add my channel X" vanish. No hint may spell out the command.
    from trinity.server import assistant_tools as a

    hints = [
        creator._NONE[0],
        creator._which(False)["ask"],
        creator.say_goals.__doc__ or "",
    ]
    hints.append(
        "No goal is set yet. Tell me the number you are aiming for and by when, or set it on the dashboard."
    )
    hints.append("I don't know your name yet. Ask me to remember it, and I will.")
    for hint, reply in zip(
        hints * 2,
        ["add my channel Veritasium", "add my channel Fire Lab", "", "my goal is 50 thousand subscribers by March",
         "remember that my name is Arya", "Fire Lab", "it is Fire Lab", "", "100 thousand subscribers by June", "remember my name is Arya"],
        strict=True,
    ):  # fmt: skip
        if not reply:
            continue
        a._SAID.clear()
        a._SAID.append((time.time(), hint))
        assert not a.is_own_echo(reply), (hint, reply)
    a._SAID.clear()


# -- Instagram pages --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("who", "name"),
    [
        ("https://www.instagram.com/fire.lab/", "fire.lab"),
        ("instagram.com/Fire_Lab?igsh=abc", "fire_lab"),
        ("instagram @firelab", "firelab"),
        ("my Instagram page is fire lab", "firelab"),
        ("insta firelab", "firelab"),
        ("Fire Lab on Instagram", "firelab"),
        ("firelab instagram page", "firelab"),
        ("https://www.instagram.com/p/DhTF1cXBg-z/", ""),  # a post, not a page
        ("instagram", ""),
        ("Fire Lab", ""),
        ("https://www.youtube.com/@firelab", ""),
    ],
)
def test_which_instagram_page_the_words_name(who, name):
    assert instagram.handle(who) == name


def test_a_posts_address_tells_when_it_went_up():
    # the page's own grid gave this link on 24 Dec 2026, as its newest post
    at = datetime.fromtimestamp(instagram.when("DhTF1cXBg-z"))
    assert (at.year, at.month) == (2026, 12) and at.day in (22, 23, 24)
    assert instagram.when("short") == 0 and instagram.when("has space  x") == 0


PAGE = {
    "url": "https://www.instagram.com/firelab/",
    "title": "Fire Lab (@firelab) • Instagram photos and videos",
    "body": "firelab\n5,432 followers",
    "meta": [
        "5,432 Followers, 12 Following, 88 Posts - See Instagram photos and videos from Fire Lab (@firelab)"
    ],
    "header": [{"text": "5,432 followers", "title": "5,432"}],
    "signed": {"out": 2, "in_": 0},
    "grid": [
        "/firelab/reel/DhTF1cXBg-z/",
        "/firelab/p/DhQ29Qit7Zu/",
        "/someoneelse/p/DhQj9plu5-B/",
        "/explore/",
    ],
    "json": [
        '{"data": {"user": {"username": "firelab", "full_name": "Fire Lab", "follower_count": 5432}}}'
    ],
}


def test_a_page_seen_without_sign_in_gives_followers_posts_and_their_days():
    got = instagram.figures("firelab", PAGE)
    assert (got["id"], got["name"], got["subscribers"], got["videos"], got["following"]) == (
        "ig:firelab", "Fire Lab", 5432, 88, 12)  # fmt: skip
    assert got["subscribers_text"] == "" and got["signed_in"] is False
    assert [(v["id"], v["short"]) for v in got["posts"]] == [
        ("DhTF1cXBg-z", True),
        ("DhQ29Qit7Zu", False),
    ]
    assert got["posts"][0]["url"] == "https://www.instagram.com/reel/DhTF1cXBg-z/"


def test_a_signed_in_page_gives_each_posts_numbers_too():
    now = int(time.time())
    feed = {"data": {"xdt": {"edges": [
        {"node": {"code": "DhTF1cXBg-z", "taken_at": now - 100, "product_type": "clips", "play_count": 9000,
                  "like_count": 310, "comment_count": 12, "caption": {"text": "Why  trucks\nhave chains"},
                  "user": {"username": "firelab"}}},
        {"node": {"code": "DhQ29Qit7Zu", "taken_at": now - 5000, "product_type": "feed", "like_count": 44,
                  "user": {"username": "firelab"}}},
        {"node": {"code": "ZZZZZZZZZZZ", "taken_at": now - 50, "user": {"username": "stranger"}}},
        {"node": {"code": "YYYYYYYYYYY", "taken_at": now - 60, "user": {"username": "friend"},
                  "coauthor_producers": [{"username": "FireLab"}]}},
    ]}}}  # fmt: skip
    old = {"graphql": {"user": {"username": "firelab", "full_name": "Fire Lab", "edge_followed_by": {"count": 5432},
                                "edge_follow": {"count": 12}, "edge_owner_to_timeline_media": {"count": 88}}}}  # fmt: skip
    import json

    page = {**PAGE, "meta": [], "header": [], "grid": [], "signed": {"out": 0, "in_": 3},
            "json": [json.dumps(old), json.dumps(feed), "not json"]}  # fmt: skip
    got = instagram.figures("firelab", page)
    assert (got["subscribers"], got["following"], got["videos"], got["signed_in"]) == (
        5432,
        12,
        88,
        True,
    )
    assert [v["id"] for v in got["posts"]] == [
        "YYYYYYYYYYY",
        "DhTF1cXBg-z",
        "DhQ29Qit7Zu",
    ]  # not the stranger's
    reel = got["posts"][1]
    assert (reel["short"], reel["views"], reel["likes"], reel["comments"], reel["title"]) == (
        True, 9000, 310, 12, "Why trucks have chains")  # fmt: skip


def test_the_pages_own_words_are_enough_when_it_keeps_its_data():
    page = {**PAGE, "json": [], "meta": ["1.2M Followers, 3 Following, 1,204 Posts - See Instagram photos and videos from Big (@firelab)"]}  # fmt: skip
    got = instagram.figures("firelab", page)
    assert (
        got["subscribers"],
        got["subscribers_text"],
        got["videos"],
        got["name"],
    ) == (1_200_000, "1.2M", 1204, "Big")
    exact = instagram.figures("firelab", {**PAGE, "json": [], "meta": [],
                                          "header": [{"text": "88 posts", "title": ""},
                                                     {"text": "1.2M followers", "title": "1,204,567"},
                                                     {"text": "3 following", "title": ""}]})  # fmt: skip
    assert (
        exact["subscribers"],
        exact["subscribers_text"],
        exact["videos"],
        exact["following"],
    ) == (1_204_567, "", 88, 3)


@pytest.mark.parametrize(
    ("page", "error", "says"),
    [
        (
            {"url": "https://www.instagram.com/accounts/login/?next=%2Ffirelab%2F"},
            instagram.NeedsUser,
            "sign in once",
        ),
        (
            {"url": "https://www.instagram.com/challenge/?next=/firelab/"},
            instagram.NeedsUser,
            "check that it's you",
        ),
        (
            {"body": "Sorry, this page isn't available."},
            instagram.NotFound,
            "no page called @firelab",
        ),
        (
            {"body": "Please wait a few minutes before you try again."},
            RuntimeError,
            "asked me to wait",
        ),
        (
            {"body": "Log in\nSign up", "signed": {"out": 3, "in_": 0}},
            instagram.NeedsUser,
            "sign in once",
        ),
        (
            {"body": "", "signed": {"out": 0, "in_": 4}},
            RuntimeError,
            "didn't show this page's numbers",
        ),
    ],
)
def test_what_only_the_user_can_fix_is_said_plainly(page, error, says):
    blank = {"url": "https://www.instagram.com/firelab/", "title": "Instagram", "body": "", "meta": [], "header": [],
             "signed": {}, "grid": [], "json": []}  # fmt: skip
    with pytest.raises(error, match=says):
        instagram.figures("firelab", {**blank, **page})


def test_a_page_is_opened_at_most_every_half_hour(monkeypatch):
    opened = []

    class Tab:
        def __init__(self, url):
            opened.append(url)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def do(self, fn, timeout=0):
            return PAGE

    monkeypatch.undo()  # the real read(), with only the browser faked
    monkeypatch.setattr(instagram.own_browser, "Tab", Tab)
    instagram.forget()
    try:
        assert instagram.read("FireLab")["subscribers"] == 5432
        assert instagram.read("firelab")["subscribers"] == 5432 and len(opened) == 1
        assert (
            instagram.read("firelab", fresh=True) and len(opened) == 1
        )  # "update now" twice in a row
        instagram._SEEN["firelab"] = (time.time() - 400, instagram._SEEN["firelab"][1])
        assert instagram.read("firelab") and len(opened) == 1
        assert instagram.read("firelab", fresh=True) and len(opened) == 2
        instagram.forget("firelab")
        assert instagram.read("firelab") and len(opened) == 3
    finally:
        instagram.forget()


def test_an_instagram_page_is_added_beside_a_channel_of_the_same_name():
    creator.add("Fire Lab")
    assert creator.add("https://www.instagram.com/firelab/")["id"] == "ig:firelab"
    with pytest.raises(ValueError, match="already tracking @firelab on Instagram"):
        creator.add("fire lab", "instagram")
    with pytest.raises(ValueError, match="no page called @nobody"):
        creator.add("nobody on instagram")
    with pytest.raises(ValueError, match="Which Instagram page"):
        creator.add("फायर लैब", "instagram")  # a name she can't spell as an address
    assert [(c["id"], creator.kind_of(c)) for c in creator.channels()] == [
        ("UC1", "youtube"),
        ("ig:firelab", "instagram"),
    ]
    assert creator._mine("Fire Lab")["id"] == "UC1"
    assert creator._mine("Fire Lab on Instagram")["id"] == "ig:firelab"
    assert creator._mine("my instagram page")["id"] == "ig:firelab"
    assert creator._mine("ig:firelab")["id"] == "ig:firelab"
    assert creator._mine("इंस्टाग्राम")["id"] == "ig:firelab"
    assert creator.remove("instagram fire lab") == "Fire Lab" and [
        c["id"] for c in creator.channels()
    ] == ["UC1"]


def test_a_link_to_instagram_is_never_looked_up_on_youtube(monkeypatch):
    monkeypatch.setattr(y, "find_channel", lambda who: pytest.fail("asked YouTube"))
    assert (
        creator.add("https://www.instagram.com/firelab/", "youtube")["kind"]
        == "instagram"
    )


def test_her_sentences_about_an_instagram_page():
    creator.add("instagram firelab")
    row = creator.overview()["channels"][0]
    assert (row["kind"], row["subscribers"], row["videos"], row["week"], row["week_shorts"], row["last7"]) == (
        "instagram", 5400, 88, 2, 1, 3)  # fmt: skip
    assert (
        creator.say_stats(False)
        == "Fire Lab on Instagram: 5.4K followers, 88 posts, 2 posted this week."
    )
    assert (
        creator.say_stats(True)
        == "Instagram पर Fire Lab: 5.4 हज़ार फॉलोअर, 88 पोस्ट, इस हफ़्ते 2 पोस्ट।"
    )
    assert (
        creator.say_week(False)
        == "On Instagram you posted 2 times this week on Fire Lab, 1 of them Reels."
    )
    assert (
        creator.say_week(True)
        == "Instagram पर इस हफ़्ते, सोमवार से अब तक, आपने Fire Lab पर 2 पोस्ट डालीं, जिनमें 1 रील हैं।"
    )
    assert creator.say_stats(False, "youtube").startswith(
        "I'm not tracking a YouTube channel of yours yet."
    )
    assert creator._added(instagram.read("firelab"), False) == (
        "Added Fire Lab on Instagram: 5.4K followers, 88 posts. I'll check it every day from now."
    )


def test_channels_and_pages_are_said_apart_and_narrowed_by_kind():
    creator.add("Fire Lab")
    creator.add("firelab", "instagram")
    both = creator.say_week(False)
    assert both == (
        "This week, since Monday, you uploaded 2 videos on Fire Lab, 1 of them Shorts. "
        "On Instagram you posted 2 times this week on Fire Lab, 1 of them Reels."
    )
    assert creator.say_week(False, "instagram") == both.split(". ", 1)[1]
    assert creator.say_week(False, "youtube") == both.split(". ", 1)[0] + "."
    assert creator.say_stats(False, "instagram").startswith(
        "Fire Lab on Instagram: 5.4K followers"
    )
    assert creator.say_stats(False, "youtube").startswith("Fire Lab: 12.3K subscribers")
    assert creator.say_stats(False, "instagram Fire Lab") == creator.say_stats(
        False, "instagram"
    )
    listed = creator.run("creator_desk", {"do": "list"}, "my channels")["final"]
    assert listed == "Your channels: Fire Lab, Fire Lab on Instagram."


def test_goals_for_a_page_are_in_followers_and_posts(home):
    creator.add("firelab", "instagram")
    with pytest.raises(ValueError, match="Instagram shows no total views"):
        creator.add_goal("", "views", 1000)
    creator.add_goal(
        "instagram", "subscribers", 10_000, (TODAY + timedelta(days=100)).isoformat()
    )
    creator.add_goal("ig:firelab", "videos_week", 5)
    note("ig:firelab", 10, subscribers=4900, videos=80)
    note("ig:firelab", 0, subscribers=5400, videos=88)
    lines = creator.say_goals(False)
    assert (
        "Fire Lab on Instagram: 5.4K of 10K followers, 54%. 100 days left: that needs 46 a day"
        in lines
    )
    assert "you gain about 50 a day: you are on track." in lines
    assert "Fire Lab on Instagram: 2 of 5 posts this week, 3 more by Sunday." in lines
    assert "Instagram पर Fire Lab: 10 हज़ार में से 5.4 हज़ार फॉलोअर" in creator.say_goals(
        True
    )
    assert "इस हफ़्ते 5 में से 2 पोस्ट हुए" in creator.say_goals(True)


def test_when_instagram_wants_a_sign_in_she_says_where_to_do_it(home):
    creator.add("firelab", "instagram")
    home["pages"]["firelab"] = instagram.NeedsUser(instagram.SIGN_IN)
    creator._CACHE["at"] = 0.0
    row = creator.overview()["channels"][0]
    assert row["needs_user"] and row["subscribers"] == 0
    assert creator.say_stats(False) == f"Fire Lab on Instagram: {instagram.SIGN_IN}"
    assert creator.say_stats(True).startswith(
        "Instagram पर Fire Lab: Instagram साइन-इन माँग रहा है।"
    )
    said = creator.say_week(False)
    assert (
        said.startswith("Instagram didn't show the posts of Fire Lab just now.")
        and "Connections" in said
    )
    assert "haven't posted" not in said  # unknown is not zero


def test_a_page_whose_posts_did_not_show_is_not_counted_as_zero(home):
    creator.add("firelab", "instagram")
    home["pages"]["firelab"] = ig("firelab", "Fire Lab", 5400, 88, [], signed_in=False)
    creator._CACHE["at"] = 0.0
    row = creator.overview()["channels"][0]
    assert (
        row["error"]
        == "Instagram didn't show this page's posts. Signing in under Connections usually fixes that."
    )
    assert (
        creator.say_stats(False) == "Fire Lab on Instagram: 5.4K followers, 88 posts."
    )
    assert (
        creator.say_week(False)
        == "Instagram didn't show the posts of Fire Lab just now."
    )


def test_asked_about_instagram_with_no_page_she_asks_which_and_adds_it(home):
    creator.add("Fire Lab")
    asked = creator.run(
        "creator_desk", {"do": "stats", "channel": "instagram"}, "check my instagram"
    )
    assert (
        asked["ask"]
        == "I'm not tracking an Instagram page of yours yet. Which Instagram page is yours? Tell me its name."
    )
    assert asked["state"]["kind"] == "instagram"
    done = creator.answer(asked["state"], "it is fire lab")
    assert done["final"].startswith(
        "Added Fire Lab on Instagram: 5.4K followers, 88 posts."
    )
    bare = creator.run(
        "creator_desk",
        {"do": "add", "kind": "instagram", "channel": ""},
        "add my instagram",
    )
    assert bare["ask"] == "Which Instagram page is yours? Tell me its name."
    hindi = creator.run(
        "creator_desk",
        {"do": "add", "kind": "instagram", "channel": "फायर लैब"},
        "मेरा इंस्टाग्राम पेज जोड़ो",
    )
    assert hindi["ask"] == "आपका Instagram पेज कौन सा है? उसका नाम बताइए।"
    only_pages = creator.remove("youtube fire lab") and creator.run(
        "creator_desk", {"do": "stats", "channel": "youtube"}, "x"
    )
    assert only_pages["final"].startswith(
        "I'm not tracking a YouTube channel of yours yet."
    )


def test_the_report_has_the_page_its_posts_and_says_where_the_numbers_are_from(
    home, monkeypatch
):
    creator.add("Fire Lab")
    creator.add("firelab", "instagram")
    seen = {}

    def ai(prompt, long=False):
        seen["prompt"] = prompt
        return "- Post three Reels.", "test"

    monkeypatch.setattr(r, "_ask_ai", ai)

    class Job:
        ask = {"said": "send me the report"}

        def __init__(self):
            self.r = {}

        def step(self, text):
            pass

        def note(self, text):
            self.r.setdefault("notes", []).append(text)

    job = Job()
    creator.write_report(job)
    text = job.r["text"]
    assert (
        "## Fire Lab (Instagram)\n- 5,400 followers, 88 posts, following 12\n" in text
    )
    assert (
        "- Posted this week (since Monday): 2, 1 of them Reels. Last 7 days: 3." in text
    )
    assert (
        "- Best of the latest 3 posts: “https://www.instagram.com/reel/AAA/” with 9,000 plays."
        in text
    )
    assert "read from YouTube and Instagram today" in seen["prompt"]
    assert job.r["notes"] == [
        "Subscriber counts are the rounded ones YouTube shows publicly.",
        "Instagram numbers are read from your pages in my own browser, as a visitor sees them.",
    ]
    mine = [v for v in job.r["videos"] if v["channel"] == "Fire Lab (Instagram)"]
    assert [(v["length"], v["views_text"], v["url"]) for v in mine] == [
        ("Post", "120 likes", "https://www.instagram.com/p/BBB/"),
        ("Reel", "9,000 plays", "https://www.instagram.com/reel/AAA/"),
    ]


def test_instagram_is_a_connection_the_user_signs_in_to(monkeypatch, tmp_path):
    from trinity.server import connections, own_browser

    monkeypatch.setattr(connections, "get_config_dir", lambda: tmp_path)
    app = connections.get("instagram")
    assert (app["how"], app["url"], app["connected"]) == (
        "own",
        "https://www.instagram.com/",
        False,
    )
    state = {"url": "https://www.instagram.com/", "signed": {"out": 2, "in_": 0}}

    class Tab:
        def __init__(self, url):
            assert url == "https://www.instagram.com/"

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def settle(self, seconds=0):
            pass

        def do(self, fn, timeout=0):
            return state["url"], "Instagram", "", state["signed"]

    monkeypatch.setattr(own_browser, "Tab", Tab)
    monkeypatch.setattr(own_browser, "finish_sign_in", lambda: None)
    monkeypatch.setattr(own_browser, "rest", lambda: None)
    with pytest.raises(
        own_browser.NeedsUser,
        match="I'm not signed in to Instagram. Press Connect and sign in once.",
    ):
        connections.check("instagram")
    assert connections.get("instagram")["connected"] is False
    state["signed"] = {"out": 0, "in_": 3}
    instagram._SEEN["firelab"] = (time.time(), {})
    assert connections.check("instagram") == "Instagram is connected."
    assert (
        connections.get("instagram")["connected"] is True and instagram._SEEN == {}
    )  # read anew, signed in
    state.update(
        url="https://www.instagram.com/challenge/", signed={"out": 0, "in_": 0}
    )
    with pytest.raises(own_browser.NeedsUser, match="check that it's you"):
        connections.check("instagram")


def test_the_dashboard_adds_a_page_by_kind():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from trinity.server.dashboard_routes import router

    app = FastAPI()
    app.include_router(router)
    web = TestClient(app, base_url="http://127.0.0.1:8000")
    assert web.post("/v1/trinity/creator/channels", json={"who": "fire lab", "kind": "instagram"}).json() == {
        "ok": True, "name": "Fire Lab"}  # fmt: skip
    assert (
        web.post(
            "/v1/trinity/creator/channels", json={"who": "x", "kind": "tiktok"}
        ).status_code
        == 422
    )
    view = web.get("/v1/trinity/creator").json()
    assert [(c["id"], c["kind"], c["following"]) for c in view["channels"]] == [
        ("ig:firelab", "instagram", 12)
    ]
    assert web.post(
        "/v1/trinity/creator/channels/ig:firelab/remove", json={}
    ).json() == {"ok": True}
    assert web.get("/v1/trinity/creator").json()["channels"] == []


# -- the daily brief, milestone alerts and the Sunday report -------------------------------


@pytest.fixture
def said(monkeypatch):
    """What she says unasked, with her awake and speaking English."""
    from trinity import nap
    from trinity.server import assistant_tools

    out = []
    monkeypatch.setattr(
        assistant_tools, "push_event", lambda kind, text: out.append((kind, text))
    )
    monkeypatch.setattr(nap, "asleep", lambda: False)
    monkeypatch.setattr(cb, "_hindi", lambda: False)
    cb._TRIES.update(day="", n=0, next=0.0)
    return out


@pytest.mark.parametrize(
    ("text", "at"),
    [("8", "08:00"), ("8 am", "08:00"), ("8:30pm", "20:30"), ("20:15", "20:15"), ("12 am", "00:00"),
     ("12 pm", "12:00"), ("8 baje", "08:00"), ("7.45 p.m.", "19:45"), ("7:45pm", "19:45"), ("25", None), ("8:75", None),
     ("soon", None), ("", None)],
)  # fmt: skip
def test_a_time_is_read_however_it_is_said(text, at):
    assert cb.clock(text) == at


def test_the_brief_settings_are_kept_next_to_the_channels():
    assert cb.settings() == {"on": True, "at": "09:00", "alerts": True, "sunday": True, "sunday_at": "18:00",
                             "hindi": False}  # fmt: skip
    creator.add("Fire Lab")
    assert cb.change(at="7:30 am", alerts=False)["at"] == "07:30"
    assert cb.settings()["alerts"] is False and cb.settings()["on"] is True
    assert [c["name"] for c in creator.channels()] == [
        "Fire Lab"
    ]  # nothing else was lost
    with pytest.raises(ValueError, match="What time"):
        cb.change(at="whenever")
    assert cb.settings()["at"] == "07:30"
    creator.add_goal(
        "", "videos_week", 5
    )  # and a later change of the channels keeps the settings
    assert cb.settings()["at"] == "07:30"


def test_no_brief_without_a_channel():
    assert cb.brief(False) == "" and cb.brief(True, greet=True) == ""


def test_the_first_brief_has_the_numbers_and_the_week():
    creator.add("Fire Lab")
    assert (
        cb.brief(False)
        == "Fire Lab: 12.3K subscribers. This week so far: 2 uploads on YouTube."
    )
    assert (
        cb.status()["last_text"].startswith("Fire Lab: 12.3K")
        and cb.status()["last_at"] > 0
    )


def test_the_brief_says_what_changed_since_her_last_note(home):
    creator.add("Fire Lab")
    note("UC1", 1, subscribers=12000, views=1_200_000)
    assert cb.brief(False).startswith(
        "Fire Lab: 12.3K subscribers, up 300 and 34.6K new views since yesterday. This week so far:"
    )
    assert cb.brief(True).startswith(
        "Fire Lab: 12.3 हज़ार सब्सक्राइबर, कल से 300 बढ़े और 34.6 हज़ार नए व्यूज़।"
    )


def test_the_brief_names_the_days_when_her_last_note_is_older(home):
    creator.add("Fire Lab")
    note("UC1", 3, subscribers=12400, views=1_234_567)
    assert cb.brief(False).startswith(
        "Fire Lab: 12.3K subscribers, down 100 in the last 3 days."
    )
    home["figs"]["/channel/UC1"]["subscribers"] = 12400
    creator._CACHE["at"] = 0.0
    assert cb.brief(False).startswith(
        "Fire Lab: 12.4K subscribers, no change in the last 3 days."
    )


def test_a_note_older_than_two_weeks_is_not_compared(home):
    creator.add("Fire Lab")
    note("UC1", 20, subscribers=9000, views=900_000)
    assert cb.brief(False).startswith("Fire Lab: 12.3K subscribers. This week")


def test_the_brief_covers_instagram_pages_too():
    creator.add("Fire Lab")
    creator.add("firelab", "instagram")
    note("ig:firelab", 1, subscribers=5000)
    text = cb.brief(False)
    assert "Fire Lab on Instagram: 5.4K followers, up 400 since yesterday." in text
    assert "This week so far: 2 uploads on YouTube and 2 posts on Instagram." in text
    assert "Instagram पर 2 पोस्ट" in cb.brief(True)


def test_the_brief_names_three_and_points_to_the_dashboard_for_the_rest(
    home, monkeypatch
):
    for n in (3, 4, 5):
        home["figs"][f"/channel/UC{n}"] = fig(f"UC{n}", f"Lab {n}", 500, 9000, 12)
        home["ups"][f"UC{n}"] = []
    monkeypatch.setattr(
        y, "find_channel", lambda who: {"name": who, "path": f"/channel/UC{who[-1]}"}
    )
    for n in (1, 2, 3, 4):
        creator.add(f"lab {n}")
    text = cb.brief(False)
    assert "Lab 3: 500 subscribers." in text and "Lab 4" not in text
    assert "One more is on the dashboard." in text
    creator.add("lab 5")
    assert "The other 2 are on the dashboard." in cb.brief(False)


def test_the_brief_says_what_a_goal_still_needs(home):
    creator.add("Fire Lab")
    creator.add_goal("", "videos_week", 5)
    assert cb.brief(False).endswith(
        "Fire Lab needs 3 more to make this week's 5 uploads."
    )
    assert cb.brief(True).endswith("Fire Lab: इस हफ़्ते के 5 अपलोड के लिए 3 और चाहिए।")


def test_the_brief_says_when_a_goal_is_behind_or_on_track(home):
    creator.add("Fire Lab")
    note("UC1", 10, subscribers=11300, views=1_000_000)
    soon = (TODAY + timedelta(days=10)).isoformat()
    creator.add_goal("", "subscribers", 100_000, soon)
    assert cb.brief(False).endswith(
        "Fire Lab is behind its goal of 100K subscribers: it needs 8.8K a day and gains 100."
    )
    creator.remove_goal(creator.overview()["goals"][0]["id"])
    creator.add_goal("", "subscribers", 12_500, soon)
    assert cb.brief(False).endswith("Your goals are on track.")


def test_an_unread_channel_is_said_so_and_never_guessed(home, monkeypatch):
    creator.add("Fire Lab")
    creator.add("Dharma Lab")

    def some(path):
        if path.endswith("UC1"):
            raise RuntimeError("offline")
        return dict(home["figs"][path])

    monkeypatch.setattr(creator, "figures", some)
    monkeypatch.setattr(
        creator,
        "uploads",
        lambda ident: home["ups"][ident] if ident == "UC2" else 1 / 0,
    )
    creator._CACHE["at"] = 0.0
    text = cb.brief(False, greet=True)
    assert (
        "I couldn't read Fire Lab just now." in text
        and "Dharma Lab: 800 subscribers." in text
    )
    monkeypatch.setattr(creator, "figures", lambda path: 1 / 0)
    monkeypatch.setattr(creator, "uploads", lambda ident: 1 / 0)
    creator._CACHE["at"] = 0.0
    assert (
        cb.brief(False, greet=True) == ""
    )  # nothing could be read: she tries again later
    assert cb.brief(True).startswith(
        "Fire Lab अभी नहीं पढ़ पाई।"
    )  # asked for: she says so


@pytest.mark.parametrize(
    ("n", "steps", "floor", "top"),
    [(99, (1, 2.5, 5), 100, 0), (100, (1, 2.5, 5), 100, 100), (249, (1, 2.5, 5), 100, 100),
     (250, (1, 2.5, 5), 100, 250), (999, (1, 2.5, 5), 100, 500), (12_300, (1, 2.5, 5), 100, 10_000),
     (25_000, (1, 2.5, 5), 100, 25_000), (21_500_000, (1, 2.5, 5), 100, 10_000_000),
     (1_234_567, (1, 5), 1000, 1_000_000), (999, (1, 5), 1000, 0), (999, (1,), 1000, 0),
     (5000, (1,), 1000, 1000), (10_000, (1,), 1000, 10_000)],
)  # fmt: skip
def test_the_milestone_ladder(n, steps, floor, top):
    assert cb._ladder(n, steps, floor) == top


def look(home):
    creator._CACHE["at"] = 0.0
    return creator.overview()


def test_a_milestone_is_told_once_and_nothing_old_is_announced(home, said):
    creator.add("Fire Lab")
    look(home)
    assert said == []  # the first look only sets the starting line
    home["figs"]["/channel/UC1"]["subscribers"] = 25_100
    look(home)
    assert said == [("milestone", "Milestone: Fire Lab just passed 25K subscribers.")]
    look(home)
    home["figs"]["/channel/UC1"]["subscribers"] = (
        24_000  # a dip and back is not a second milestone
    )
    look(home)
    home["figs"]["/channel/UC1"]["subscribers"] = 25_300
    look(home)
    assert len(said) == 1
    home["figs"]["/channel/UC1"]["views"] = 5_000_100
    look(home)
    assert said[-1] == ("milestone", "Fire Lab passed 5M total views.")
    assert [a["text"] for a in cb.status()["told"]] == [
        "Fire Lab passed 5M total views.",
        "Milestone: Fire Lab just passed 25K subscribers.",
    ]


def test_a_video_that_does_better_than_usual_is_told(home, said):
    creator.add("Fire Lab")
    look(home)
    home["ups"]["UC1"][0] = up(1, MONDAY + 3600, views=12_000)
    look(home)
    assert said == [("milestone", "Your video “Video 1” passed 10K views.")]
    home["ups"]["UC1"][0] = up(1, MONDAY + 3600, views=40_000)  # still the 10K step
    look(home)
    assert len(said) == 1


def test_a_video_at_the_channels_usual_views_is_not_news(home, said):
    home["ups"]["UC1"] = [up(1, MONDAY + 60, views=50_000), up(2, MONDAY + 120, views=60_000),
                          up(3, MONDAY + 180, views=900)]  # fmt: skip
    creator.add("Fire Lab")
    look(home)
    home["ups"]["UC1"][2] = up(3, MONDAY + 180, views=12_000)  # 10K, where 50K is usual
    look(home)
    assert said == []
    home["ups"]["UC1"][2] = up(3, MONDAY + 180, views=120_000)
    look(home)
    assert said == [("milestone", "Your video “Video 3” passed 100K views.")]


def test_a_reached_goal_is_told_once(home, said):
    creator.add("Fire Lab")
    creator.add_goal("", "subscribers", 12_500)
    creator.add_goal("", "videos_week", 3)
    look(home)
    assert said == []
    home["figs"]["/channel/UC1"]["subscribers"] = 12_600
    home["ups"]["UC1"].append(up(9, MONDAY + 9000))
    look(home)
    assert said == [
        (
            "milestone",
            "Goal reached: Fire Lab now has 12.6K subscribers. This week's goal is met: 3 uploads on Fire Lab.",
        )
    ]
    look(home)
    assert len(said) == 1


def test_a_goal_already_reached_when_it_is_set_is_not_announced(home, said):
    creator.add("Fire Lab")
    creator.add_goal("", "subscribers", 10_000)
    creator.add_goal("", "videos_week", 2)
    look(home)
    look(home)
    assert said == []


def test_a_failed_read_never_makes_an_alert(home, said, monkeypatch):
    creator.add("Fire Lab")
    creator.add_goal("", "subscribers", 12_000)
    real = creator.figures
    monkeypatch.setattr(creator, "figures", lambda path: 1 / 0)
    look(home)  # her first look fails: no starting line from a number she doesn't have
    monkeypatch.setattr(creator, "figures", real)
    look(home)
    look(home)
    assert said == []


def test_alerts_switched_off_are_not_spoken_but_stay_on_the_dashboard(home, said):
    creator.add("Fire Lab")
    look(home)
    cb.change(alerts=False)
    home["figs"]["/channel/UC1"]["subscribers"] = 50_000
    look(home)
    assert said == []
    assert (
        cb.status()["told"][0]["text"]
        == "Milestone: Fire Lab just passed 50K subscribers."
    )
    cb.change(alerts=True)
    look(home)
    assert said == []  # and it is not told late


def test_alerts_are_in_the_language_she_last_spoke(home, said, monkeypatch):
    monkeypatch.setattr(cb, "_hindi", lambda: True)
    creator.add("Fire Lab")
    creator.add("firelab", "instagram")
    look(home)
    home["figs"]["/channel/UC1"]["subscribers"] = 100_000
    home["pages"]["firelab"]["subscribers"] = 10_050
    look(home)
    assert said == [
        (
            "milestone",
            "बधाई हो: Fire Lab ने 1 लाख सब्सक्राइबर पार कर लिए। बधाई हो: Instagram पर Fire Lab ने 10 हज़ार फॉलोअर पार कर लिए।",
        )
    ]


def test_a_removed_channel_takes_its_marks_along(home):
    creator.add("Fire Lab")
    creator.add("Dharma Lab")
    creator.add_goal("Dharma Lab", "videos_week", 4)
    look(home)
    assert any(k.startswith("UC2:") for k in creator._load()["marks"])
    creator.remove("Dharma Lab")
    look(home)
    marks = creator._load()["marks"]
    assert marks and all(k.startswith(("UC1:", "v:UC1:")) for k in marks)


def test_the_brief_comes_once_a_day_when_its_time_has_come(home, said):
    creator.add("Fire Lab")
    day = datetime.combine(TODAY, datetime.min.time())
    assert cb.tick(day.replace(hour=8, minute=59)) == [] and said == []
    assert cb.tick(day.replace(hour=9, minute=0)) == ["brief"]
    assert said == [
        (
            "brief",
            "Good morning. Here's your brief. Fire Lab: 12.3K subscribers. This week so far: 2 uploads on YouTube.",
        )
    ]
    assert (
        cb.tick(day.replace(hour=9, minute=1)) == []
        and cb.tick(day.replace(hour=21)) == []
    )
    assert len(said) == 1
    tomorrow = day + timedelta(days=1)
    cb.tick(tomorrow.replace(hour=14))
    assert said[-1][1].startswith("Good afternoon. Here's your brief.")


def test_the_brief_waits_while_she_sleeps_and_is_skipped_when_off(
    home, said, monkeypatch
):
    from trinity import nap

    creator.add("Fire Lab")
    noon = datetime.combine(TODAY, datetime.min.time()).replace(hour=12)
    monkeypatch.setattr(nap, "asleep", lambda: True)
    assert cb.tick(noon) == [] and said == []
    monkeypatch.setattr(nap, "asleep", lambda: False)
    cb.change(on=False)
    assert cb.tick(noon) == []
    cb.change(on=True, at="6 pm")
    assert cb.tick(noon) == []
    assert cb.tick(noon.replace(hour=18)) == ["brief"]
    assert said[0][1].startswith("Good evening.")


def test_no_brief_and_no_report_without_a_channel(said, monkeypatch):
    monkeypatch.setattr(r, "start", lambda *a, **k: 1 / 0)
    sunday = datetime(2026, 12, 27, 19, 0)
    assert cb.tick(sunday) == [] and said == []


def test_an_offline_morning_is_tried_again_later_not_every_minute(
    home, said, monkeypatch
):
    creator.add("Fire Lab")
    tries = []
    monkeypatch.setattr(creator, "figures", lambda path: tries.append(path) or 1 / 0)
    monkeypatch.setattr(creator, "uploads", lambda ident: 1 / 0)
    ten = datetime.combine(TODAY, datetime.min.time()).replace(hour=10)
    assert cb.tick(ten) == [] and cb.tick(ten) == [] and len(tries) == 1
    cb._TRIES["next"] = 0.0  # a quarter of an hour later
    monkeypatch.setattr(creator, "figures", lambda path: dict(home["figs"][path]))
    monkeypatch.setattr(creator, "uploads", lambda ident: list(home["ups"][ident]))
    assert cb.tick(ten) == ["brief"] and said[0][0] == "brief"


def test_the_sunday_report_starts_once_on_sunday_evening(home, said, monkeypatch):
    creator.add("Fire Lab")
    cb.change(on=False)
    started = []
    monkeypatch.setattr(r, "start", lambda kind, **ask: started.append((kind, ask)))
    assert cb.tick(datetime(2026, 12, 26, 19, 0)) == []  # a Saturday
    assert cb.tick(datetime(2026, 12, 27, 17, 59)) == []
    assert cb.tick(datetime(2026, 12, 27, 18, 0)) == ["sunday"]
    assert started == [("creator", {"said": "weekly report", "weekly": True})]
    assert cb.tick(datetime(2026, 12, 27, 23, 0)) == [] and len(started) == 1
    cb.change(sunday=False)
    assert cb.tick(datetime(2027, 1, 3, 19, 0)) == []
    cb.change(sunday=True, sunday_at="8 pm")
    assert cb.tick(datetime(2027, 1, 3, 19, 0)) == []
    assert cb.tick(datetime(2027, 1, 3, 20, 0)) == ["sunday"]


def test_the_sunday_report_sums_up_the_week_and_plans_the_next(monkeypatch):
    creator.add("Fire Lab")
    note("UC1", 1, subscribers=12000, views=1_200_000)
    asked = []
    monkeypatch.setattr(
        r,
        "_ask_ai",
        lambda p, long=False: asked.append(p) or ("- Make 4 videos.", "ai"),
    )
    done = finish(r.start("creator", said="weekly report", weekly=True))
    assert done["status"] == "done" and done["title"].startswith(
        "Your week: report and plan"
    )
    since = (TODAY - timedelta(days=1)).strftime("%a %d %b")
    assert (
        f"- This week so far: +300 subscribers, +34,567 views (against my note of {since})."
        in done["text"]
    )
    assert done["text"].endswith("## Plan for next week\n- Make 4 videos.")
    assert "plan for next week, Monday to Sunday" in asked[0]


@pytest.mark.parametrize(
    ("heard", "does"),
    [
        ("give me my brief", "creator_desk {'do': 'brief'}"),
        ("morning brief", "creator_desk {'do': 'brief'}"),
        ("what's my daily briefing", "creator_desk {'do': 'brief'}"),
        ("brief me", "creator_desk {'do': 'brief'}"),
        ("aaj ka brief do", "creator_desk {'do': 'brief'}"),
        ("आज का ब्रीफ़ सुनाओ", "creator_desk {'do': 'brief'}"),
        ("what's new on my channels", "creator_desk {'do': 'brief'}"),
        ("turn off the daily brief", "creator_desk {'do': 'brief_set', 'on': False}"),
        ("turn the morning brief on", "creator_desk {'do': 'brief_set', 'on': True}"),
        ("brief band karo", "creator_desk {'do': 'brief_set', 'on': False}"),
        ("stop milestone alerts", "creator_desk {'do': 'brief_set', 'alerts': False}"),
        ("माइलस्टोन अलर्ट चालू करो", "creator_desk {'do': 'brief_set', 'alerts': True}"),
        (
            "turn off the sunday report",
            "creator_desk {'do': 'brief_set', 'sunday': False}",
        ),
        ("give me my brief at 8 am", "creator_desk {'do': 'brief_set', 'at': '8 am'}"),
        (
            "set the daily brief to 7:30",
            "creator_desk {'do': 'brief_set', 'at': '7:30'}",
        ),
        ("mera brief subah 8 baje do", "creator_desk {'do': 'brief_set', 'at': '8'}"),
        (
            "send the weekly report at 6 pm",
            "creator_desk {'do': 'brief_set', 'sunday_at': '6 pm'}",
        ),
        (
            "Give me my brief at 7.45 p.m.",
            "creator_desk {'do': 'brief_set', 'at': '7:45 pm'}",
        ),
        ("रोज़ का ब्रीफ़ सुबह 8 बजे दो", "creator_desk {'do': 'brief_set', 'at': '8'}"),
        ("संडे रिपोर्ट बंद करो", "creator_desk {'do': 'brief_set', 'sunday': False}"),
    ],
)
def test_brief_phrases(ask, heard, does):
    assert ask(heard) == does


@pytest.mark.parametrize(
    "heard",
    ["a brief history of rome", "be brief", "write a brief about my channel for a sponsor",
     "turn off the lights", "open my briefcase folder", "set an alarm at 8 am"],
)  # fmt: skip
def test_other_requests_are_not_taken_for_the_brief(ask, heard):
    assert "brief" not in str(ask(heard))


def test_she_says_and_sets_the_brief_by_voice():
    assert "ask" in creator.run(
        "creator_desk", {"do": "brief"}, "give me my brief"
    )  # which channel is yours?
    creator.add("Fire Lab")
    assert creator.run("creator_desk", {"do": "brief"}, "give me my brief")[
        "final"
    ] == ("Fire Lab: 12.3K subscribers. This week so far: 2 uploads on YouTube.")
    assert creator.run("creator_desk", {"do": "brief_set", "at": "8 am"}, "x")[
        "final"
    ] == ("The daily brief is on, at 8 AM.")
    assert (
        creator.run("creator_desk", {"do": "brief_set", "on": False}, "x")["final"]
        == "The daily brief is off."
    )
    assert creator.run("creator_desk", {"do": "brief_set", "alerts": False}, "x")[
        "final"
    ] == ("Milestone alerts are off.")
    assert creator.run("creator_desk", {"do": "brief_set", "sunday_at": "19:30"}, "x")[
        "final"
    ] == ("The Sunday report is on, at 7:30 PM.")
    assert creator.run("creator_desk", {"do": "brief_set", "at": "noonish"}, "x") == (
        "Not done: What time? Say it like 8 am, or 20:30."
    )
    hindi = creator.run(
        "creator_desk", {"do": "brief_set", "on": True}, "ब्रीफ़ चालू करो"
    )["final"]
    assert hindi == "रोज़ का ब्रीफ़ चालू है, 8 AM पर।" and cb.settings()["hindi"] is True


def test_the_dashboard_shows_and_sets_the_brief(said):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from trinity.server.dashboard_routes import router

    app = FastAPI()
    app.include_router(router)
    web = TestClient(app, base_url="http://127.0.0.1:8000")
    assert (
        web.post("/v1/trinity/creator/brief/now", json={}).status_code == 400
    )  # no channel yet
    creator.add("Fire Lab")
    assert web.get("/v1/trinity/creator").json()["brief"]["at"] == "09:00"
    set_ = web.post(
        "/v1/trinity/creator/brief", json={"at": "07:15", "sunday": False}
    ).json()
    assert (set_["at"], set_["sunday"], set_["on"], set_["alerts"], set_["told"]) == (
        "07:15",
        False,
        True,
        True,
        [],
    )
    assert (
        web.post("/v1/trinity/creator/brief", json={"at": "lunch"}).status_code == 400
    )
    now = web.post("/v1/trinity/creator/brief/now", json={}).json()
    assert now["text"].startswith("Fire Lab: 12.3K subscribers.") and said == [
        ("brief", now["text"])
    ]
    assert web.get("/v1/trinity/creator").json()["brief"]["last_text"] == now["text"]
