"""Text typed into a terminal is a command: she reads it out and waits for a yes."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
pytest.importorskip("uiautomation")

from trinity.server import desktop_control as d


def _win(monkeypatch, exe, cls="X"):
    win = SimpleNamespace(
        Name="A window", ClassName=cls, ProcessId=1, NativeWindowHandle=1
    )
    monkeypatch.setattr(d, "_window", lambda app: win)
    monkeypatch.setattr(
        d.psutil, "Process", lambda pid: SimpleNamespace(name=lambda: exe)
    )
    monkeypatch.setattr(d, "type_text", lambda *a, **k: pytest.fail("typed"))
    monkeypatch.setattr(d, "press", lambda *a: pytest.fail("pressed"))


@pytest.mark.parametrize(
    ("exe", "cls"),
    [("WindowsTerminal.exe", "X"), ("powershell.exe", "X"), ("explorer.exe", "#32770")],
)
def test_a_command_is_read_out_first(monkeypatch, exe, cls):
    _win(monkeypatch, exe, cls)
    held = d.run("desktop_type", {"text": "del *.*"}, "")
    assert held["action"] == "type" and "del *.*" in held["confirm"]
    held = d.run("desktop_keys", {"keys": "enter"}, "")
    assert held["action"] == "keys" and "run it" in held["confirm"]


def test_a_click_by_sight_still_asks(monkeypatch):
    _win(monkeypatch, "shop.exe")
    monkeypatch.setattr(d, "_inside", lambda win, at: True)
    clicked = []
    monkeypatch.setattr(d, "execute", lambda a, args: clicked.append(args) or "ok")
    monkeypatch.setattr(d, "_under", lambda x, y: ["Buy now"])
    at = {"at": [5, 5]}
    held = d.run("desktop_click", {**at, "name": "blue button"}, "")
    assert "Buy now" in held["confirm"] and not clicked  # its real name counts
    monkeypatch.setattr(d, "_under", lambda x, y: [])
    assert "confirm" in d.run("desktop_click", {**at, "name": "Send"}, "")
    assert "say in quotes" in d.run("desktop_click", at, "")
    assert d.run("desktop_click", {**at, "name": "heart"}, "") == "ok" and clicked
