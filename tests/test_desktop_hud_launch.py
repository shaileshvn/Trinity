"""Tests that ensure_services launches the HUD via python -m trinity.cli (#46)."""

from __future__ import annotations

from pathlib import Path

import pytest

trinity_desktop = pytest.importorskip("trinity.trinity_desktop")


def test_ensure_services_starts_hud_with_python_module_not_trinity_exe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    class _FakeProc:
        pass

    def fake_popen(cmd, **_kwargs):
        calls.append(list(cmd))
        return _FakeProc()

    monkeypatch.setattr(trinity_desktop, "HOME_DIR", tmp_path)
    monkeypatch.setattr(trinity_desktop, "ROOT", tmp_path)
    monkeypatch.setattr(trinity_desktop, "_CHILDREN", [])
    monkeypatch.setattr(trinity_desktop, "_uses_local_omniroute", lambda: False)
    monkeypatch.setattr(trinity_desktop, "_api_port", lambda: 8123)
    monkeypatch.setattr(trinity_desktop, "_pick_port", lambda *_a, **_k: 5273)
    monkeypatch.setattr(trinity_desktop, "_is_hud", lambda _port: False)
    monkeypatch.setattr(trinity_desktop, "_port_open", lambda _port: True)
    monkeypatch.setattr(trinity_desktop.subprocess, "Popen", fake_popen)

    trinity_desktop.ensure_services()

    assert len(calls) == 1
    cmd = calls[0]
    expected_py = str(tmp_path / ".venv" / "Scripts" / "python.exe")
    assert cmd[:4] == [expected_py, "-m", "trinity.cli", "gui"]
    assert cmd[4:] == [
        "--no-browser",
        "--no-server",
        "--api-port",
        "8123",
        "--frontend-port",
        "5273",
    ]
    assert not any("trinity.exe" in part.lower() for part in cmd)


def _join_hud_threads() -> None:
    import threading

    for t in threading.enumerate():
        if t.name == "trinity-open-hud":
            t.join(timeout=5)


def test_open_hud_deduplicates_rapid_clicks(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    gate = threading.Event()
    calls: list[list[str]] = []

    monkeypatch.setattr(trinity_desktop, "_hud_window", lambda: 0)
    monkeypatch.setattr(trinity_desktop, "EDGE", Path("msedge.exe"))
    monkeypatch.setattr(trinity_desktop, "_is_hud", lambda p: gate.wait(2) and p == 5173)
    monkeypatch.setattr(trinity_desktop.time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        trinity_desktop.subprocess, "Popen", lambda cmd, **_k: calls.append(list(cmd))
    )

    for _ in range(5):
        trinity_desktop.open_hud()
    gate.set()
    _join_hud_threads()

    assert len(calls) == 1


def test_open_hud_rechecks_window_before_launching_edge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []
    focus_checks = iter([False, True])
    focus_count = 0

    def fake_focus() -> bool:
        nonlocal focus_count
        focus_count += 1
        return next(focus_checks, True)

    monkeypatch.setattr(trinity_desktop, "_focus_hud", fake_focus)
    monkeypatch.setattr(trinity_desktop, "EDGE", Path("msedge.exe"))
    monkeypatch.setattr(trinity_desktop, "_is_hud", lambda p: p == 5173)
    monkeypatch.setattr(
        trinity_desktop.subprocess, "Popen", lambda cmd, **_k: calls.append(list(cmd))
    )

    trinity_desktop.open_hud()
    _join_hud_threads()

    assert focus_count == 2
    assert calls == []
