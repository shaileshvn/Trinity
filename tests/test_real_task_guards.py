"""Found running real tasks: old notes, keys on screen, and the wrong browser."""

import sys
import time
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
pytest.importorskip("uiautomation")

from trinity.server import browser_control
from trinity.server import desktop_control as d


@pytest.fixture
def note(monkeypatch):
    win = SimpleNamespace(
        Name="shopping - Notepad", ClassName="Notepad", ProcessId=1, NativeWindowHandle=7
    )
    text = ["milk"]
    monkeypatch.setattr(d, "_WROTE", {})
    monkeypatch.setattr(d, "_document_text", lambda w: text)
    monkeypatch.setattr(
        d.psutil, "Process", lambda pid: SimpleNamespace(name=lambda: "Notepad.exe")
    )
    return win, text


def test_something_new_never_goes_into_an_old_note(note):
    win, text = note
    assert d._is_someones_note(win, "write a poem in notepad")
    assert d._is_someones_note(win, "नोटपैड में कविता लिखो")
    text[:] = ["  \r"]
    assert not d._is_someones_note(win, "write a poem in notepad")  # an empty one


@pytest.mark.parametrize("said", ["add eggs to it", "इसमें अंडे जोड़ दो", "isme likho"])
def test_adding_to_a_note_stays_in_it(note, said):
    assert not d._is_someones_note(note[0], said)


def test_her_own_note_is_continued(note):
    d._WROTE[7] = time.time()
    assert not d._is_someones_note(note[0], "write one more line")


def test_no_picture_while_a_key_is_showing(note, monkeypatch):
    win, text = note
    text[:] = ["sk-fish-aB3dE5fG7hJ9kL2mN4pQ6rS8"]
    monkeypatch.setattr(d, "_window", lambda app: win)
    monkeypatch.setattr(d, "_snapshot", lambda *a, **k: [])
    monkeypatch.setattr(d, "_texts", lambda w: [])
    monkeypatch.setattr(d, "_picture", lambda w: pytest.fail("took a picture"))
    assert d.see("notepad") is None


@pytest.mark.parametrize(
    ("said", "looks_in"),
    [("play the first video", "chrome"), ("play it in Edge", "Edge"), ("", "chrome")],
)
def test_the_browser_is_the_one_links_open_in(monkeypatch, said, looks_in):
    looked = []
    monkeypatch.setattr(browser_control, "default_browser", lambda: "chrome")
    monkeypatch.setattr(d, "_window", lambda app: looked.append(app))
    d.run("desktop_elements", {"app": "Edge"}, said)
    assert looked == [looks_in]


def test_play_on_youtube_starts_the_first_result(monkeypatch):
    import httpx

    from trinity.server import pc_control as p

    page = (
        '{"adSlot":{"videoId":"AAAAAAAAAAA"}},{"videoRenderer":{"videoId":"O5gwxm3NxFU",'
        '"thumbnail":{},"title":{"runs":[{"text":"Best \\"Arijit\\" \\u0026 more"}]}}'
    )
    opened = []
    monkeypatch.setattr(p.webbrowser, "open", opened.append)
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: httpx.Response(
            200, text=page, request=httpx.Request("GET", "https://x")
        ),
    )
    out = p.run("play_on_youtube", {"query": "arijit"}, "")
    assert opened == ["https://www.youtube.com/watch?v=O5gwxm3NxFU"]
    assert out["data"]["playing"] == 'Best "Arijit" & more'
    monkeypatch.setattr(p, "_first_video", lambda q: None)
    assert "results" in p.run("play_on_youtube", {"query": "a b"}, "")
    assert opened[-1].endswith("search_query=a+b")


def test_a_page_of_an_open_site_is_opened_not_refused(monkeypatch):
    from trinity.server import pc_control as p

    opened = []
    monkeypatch.setattr(p.webbrowser, "open", opened.append)
    monkeypatch.setattr(p, "_showing", lambda site: True)
    monkeypatch.setattr(p, "_switch_to_tab", lambda site: False)
    monkeypatch.setattr(p, "_OPENED", {})
    url = "https://www.youtube.com/results?search_query=lofi"
    p.run("open_website", {"url_or_search": url}, "search lofi on youtube")
    assert opened == [url]
    assert "already open" in p.run(
        "open_website", {"url_or_search": "youtube.com"}, "open youtube"
    )


@pytest.mark.parametrize(
    ("said", "app"),
    [
        ("open windows settings, go to the display page", True),
        ("open calculator and add 2 and 3", True),
        ("open the issues tab", False),
        ("open chrome and click history", False),
    ],
)
def test_an_app_of_this_pc_is_not_the_browser_page(monkeypatch, said, app):
    from trinity.server import pc_control as p

    monkeypatch.setattr(p, "_start_menu_shortcuts", dict)
    assert p.names_an_app(said) == app


def test_a_changed_display_counts_as_a_change(monkeypatch):
    shown = iter([["Display is 0"], ["Display is 8"]])
    monkeypatch.setattr(d, "_snapshot", lambda w, fresh=False: [])
    monkeypatch.setattr(d, "_texts", lambda w: next(shown))
    assert d._shown_now(None) != d._shown_now(None, fresh=True)


def test_a_ghost_window_is_not_reused(monkeypatch):
    monkeypatch.setattr(d, "_HWNDS", {"no such app": 1})
    fake = SimpleNamespace(
        IsWindow=lambda h: 1,
        IsWindowVisible=lambda h: 1,
        GetForegroundWindow=lambda: 0,
        EnumWindows=lambda *a: 1,
    )
    monkeypatch.setattr(d, "_user32", fake)
    monkeypatch.setattr(d, "_cloaked", lambda h: False)
    assert d._find_hwnd("no such app", "nosuchapp") == 1
    monkeypatch.setattr(d, "_cloaked", lambda h: True)
    assert d._find_hwnd("no such app", "nosuchapp") is None
