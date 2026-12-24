"""Background research, its reports, and the connected apps."""

import json
import time

import httpx
import pytest

from trinity.server import connections as c
from trinity.server import own_browser as o
from trinity.server import research as r
from trinity.server import youtube as y


def video(n, title="", views=100, age="1 day ago"):
    return y._video(
        f"id{n}", title or f"Video {n}", f"{views} views", age, "Chan", "10:00"
    )


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(r, "get_config_dir", lambda: tmp_path)
    monkeypatch.setattr(c, "get_config_dir", lambda: tmp_path)
    monkeypatch.setattr(o, "rest", lambda: None)
    monkeypatch.setattr(o, "transcript", lambda ident: "what is said in it")
    monkeypatch.setattr(y, "about", lambda ident: {"title": "t", "description": "d"})
    from trinity.server import assistant_tools

    said = []
    monkeypatch.setattr(
        assistant_tools, "push_event", lambda kind, text: said.append(text)
    )
    return said


def finish(report):
    end = time.monotonic() + 5
    while report["id"] in r._RUNNING and time.monotonic() < end:
        time.sleep(0.01)
    return r.read(report["id"])


def test_a_channels_list_and_the_script_of_the_eighth(monkeypatch, home):
    monkeypatch.setattr(
        y, "popular", lambda who, n: ("Chan", [video(i) for i in range(1, n + 1)])
    )
    asked = []
    monkeypatch.setattr(
        r, "_ask_ai", lambda p, long=False: asked.append(p) or ("HOOK...", "ai")
    )
    done = finish(r.start("channel_videos", channel="Chan", count=10, script_of=8))
    assert done["status"] == "done" and len(done["videos"]) == 10
    assert done["script"]["n"] == 8 and done["script"]["source"]["title"] == "Video 8"
    assert "what is said in it" in asked[0] and "original" in asked[0]
    assert "ready" in home[0]


def test_chatgpt_writes_it_when_connected_else_she_does_and_says_so(monkeypatch):
    monkeypatch.setattr(c, "connected", lambda ident: ident == "chatgpt")
    monkeypatch.setattr(r, "_ask_ai", lambda p, long=False: ("mine", "gemini"))
    monkeypatch.setattr(o, "ask_chatgpt", lambda p, stopped=None: "from chatgpt")
    assert finish(r.start("script", topic="black holes"))["script"]["by"] == "ChatGPT"

    def signed_out(p, stopped=None):
        raise o.NeedsUser(
            "I'm not signed in to ChatGPT. Press Connect and sign in once."
        )

    monkeypatch.setattr(o, "ask_chatgpt", signed_out)
    done = finish(r.start("script", topic="black holes"))
    assert (
        done["script"]["text"] == "mine"
        and "not signed in to ChatGPT" in done["notes"][0]
    )


def test_off_topic_videos_are_dropped(monkeypatch):
    monkeypatch.setattr(
        y,
        "trending",
        lambda t, n, w: [
            video(1, "Black hole"),
            video(2, "A game"),
            video(3),
            video(4),
            video(5),
        ],
    )
    answer = 'Sure: {"off_topic": [2], "ideas": [{"title": "Idea", "why": "Because"}]}'
    monkeypatch.setattr(r, "_ask_ai", lambda p, long=False: (answer, "ai"))
    done = finish(r.start("topic_videos", topic="black hole", count=3))
    assert [v["id"] for v in done["videos"]] == ["id1", "id3", "id4"] and done["ideas"][
        0
    ]["title"] == "Idea"


def test_a_failure_is_told_and_can_be_tried_again(monkeypatch, home):
    def none(who, n):
        raise y.NotFound("I couldn't find a channel called Xyz")

    monkeypatch.setattr(y, "popular", none)
    done = finish(r.start("channel_videos", channel="Xyz"))
    assert done["status"] == "failed" and "Xyz" in done["error"] and home
    monkeypatch.setattr(y, "popular", lambda who, n: ("Xyz", [video(1)]))
    new = finish(r.again(done["id"]))
    assert new["status"] == "done" and [x["id"] for x in r.reports()] == [new["id"]]


def test_stopped_or_cut_off_work_never_looks_unfinished(monkeypatch):
    def slow(t, n, w):
        time.sleep(0.2)
        return [video(1)]

    monkeypatch.setattr(y, "trending", slow)
    job = r.start("topic_videos", topic="x")
    r.stop(job["id"])
    assert finish(job)["status"] == "stopped"
    r._save({**r.read(job["id"]), "status": "working"})  # the PC was switched off
    assert r.read(job["id"])["status"] == "failed"


@pytest.mark.parametrize(
    ("kind", "ask", "why"),
    [
        ("topic_videos", {}, "Which topic"),
        ("channel_videos", {}, "Which channel"),
        ("script", {}, "about"),
        ("script", {"script_of": 3}, "Which list"),
        ("nonsense", {"topic": "x"}, "Unknown"),
    ],
)
def test_what_is_missing_is_asked(kind, ask, why):
    with pytest.raises(ValueError, match=why):
        r.start(kind, **ask)


def test_a_report_name_cannot_reach_other_files():
    for bad in ("../keys", "x" * 12, ""):
        assert r.read(bad) is None
        with pytest.raises(ValueError):
            r.remove(bad)


# -- YouTube's numbers -----------------------------------------------------------------------


def test_views_and_ages():
    assert [
        y.count(x) for x in ("3,094,986 views", "113M views", "1.2K", "No views")
    ] == [3094986, 113000000, 1200, 0]
    assert [
        y.days(x)
        for x in ("3w ago", "7 years ago", "5 hours ago", "2mo ago", "1 month ago")
    ] == [21, 2555, 1, 60, 30]


def test_growing_beats_old_and_popular(monkeypatch):
    lists = iter(
        [
            [
                video(1, "Space old", 900, "4 weeks ago"),
                video(2, "Space new", 500, "1 day ago"),
            ],
            [video(3, "A song", 99999)],
        ]
    )
    monkeypatch.setattr(y, "_page", lambda *a, **k: {})
    monkeypatch.setattr(y, "_found", lambda data: next(lists, []))
    assert [v["id"] for v in y.trending("space", 2)] == ["id2", "id1"]


# -- connections -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "file:///c:/x",
        "javascript:alert(1)",
        "localhost",
        "192.168.1.1",
        "https://a:b@x.com",
        "",
    ],
)
def test_only_real_websites_can_be_added(url):
    with pytest.raises(ValueError):
        c.add_site("x", url)


def test_a_site_is_added_once_checked_and_removed(monkeypatch):
    site = c.add_site("Notion", "notion.so")
    assert site["url"] == "https://notion.so" and not site["connected"]
    with pytest.raises(ValueError):
        c.add_site("Again", "https://notion.so/home")
    monkeypatch.setattr(o, "finish_sign_in", lambda: None)

    class Tab:
        ok = False

        def __init__(self, url):
            pass

        __enter__ = lambda self: self
        __exit__ = lambda self, *e: None
        settle = lambda self, s: None

        def refuse_if_blocked(self, name):
            if not Tab.ok:
                raise o.NeedsUser(f"I'm not signed in to {name}.")

    monkeypatch.setattr(o, "Tab", Tab)
    with pytest.raises(o.NeedsUser):
        c.check(site["id"])
    assert "not signed in" in c.get(site["id"])["note"]
    Tab.ok = True
    c.check(site["id"])
    assert c.connected(site["id"]) and c.named("notion")["id"] == site["id"]
    c.disconnect(site["id"])
    assert c.get(site["id"]) is None


def test_a_refused_key_is_not_saved_and_never_shown(monkeypatch):
    from trinity import first_run
    from trinity.server import trinity_brain

    saved = []
    monkeypatch.setattr(first_run, "write_keys", saved.append)
    monkeypatch.setattr(first_run, "read_keys", dict)
    monkeypatch.delenv("GMAIL_ADDRESS", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)

    def refused(n):
        raise RuntimeError("bad password hunter2")

    monkeypatch.setattr(trinity_brain, "check_email", refused)
    keys = {"GMAIL_ADDRESS": "me@example.com", "GMAIL_APP_PASSWORD": "hunter2"}
    with pytest.raises(o.NeedsUser) as why:
        c.set_keys("gmail", keys)
    assert "hunter2" not in str(why.value) and not saved and not c.connected("gmail")
    monkeypatch.setattr(trinity_brain, "check_email", lambda n: {})
    c.set_keys("gmail", keys)
    assert (
        saved and c.connected("gmail") and "hunter2" not in json.dumps(c.everything())
    )
    c.disconnect("gmail")


# -- routes ----------------------------------------------------------------------------------


def test_the_dashboards_routes_are_this_pcs_only():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from trinity.server.dashboard_routes import router

    app = FastAPI()
    app.include_router(router)
    web = TestClient(app, base_url="http://127.0.0.1:8000")
    assert web.get("/v1/trinity/reports").json() == []
    assert (
        web.get(
            "/v1/trinity/reports", headers={"origin": "https://evil.example"}
        ).status_code
        == 403
    )
    assert (
        web.get(
            "/v1/trinity/connections", headers={"origin": "https://evil.example"}
        ).status_code
        == 403
    )
    assert (
        web.post("/v1/trinity/reports", json={"kind": "web"})
        .json()["detail"]
        .startswith("Which topic")
    )


def test_no_internet_is_said_plainly(monkeypatch):
    def down(who, n):
        raise httpx.ConnectError("x")

    monkeypatch.setattr(y, "popular", down)
    assert "internet" in finish(r.start("channel_videos", channel="Chan"))["error"]


def test_local_ai_says_what_this_pc_has(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from trinity.server.dashboard_routes import router

    def nobody(*a, **k):
        raise httpx.ConnectError("x")

    app = FastAPI()
    app.include_router(router)
    web = TestClient(app, base_url="http://127.0.0.1:8000")
    monkeypatch.setattr(httpx, "get", nobody)
    got = web.get("/v1/trinity/local-ai").json()
    assert got["running"] is False and got["ram_gb"] > 0


def test_a_model_that_cannot_chat_is_never_the_default():
    from types import SimpleNamespace as N

    from trinity.cli.serve import _resolve_server_model

    config = N(server=N(model=""), intelligence=N(default_model="", fallback_model=""))

    def pick(*ids):
        engine = N(list_models=lambda: list(ids))
        return _resolve_server_model(
            None, config=config, engine_name="nim", engine=engine, all_models={}
        )

    known = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert pick("bigcode/starcoder2-15b", "a/some-model", known) == known
    assert pick("bigcode/starcoder2-15b", "a/some-model") == "a/some-model"
    assert pick("bigcode/starcoder2-15b") == "bigcode/starcoder2-15b"
