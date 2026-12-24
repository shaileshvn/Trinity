"""Smoke test that the tmp_trinity_home fixture works."""

from __future__ import annotations

from pathlib import Path

from trinity.core import config as config_mod


def test_fixture_redirects_default_config_dir(tmp_trinity_home: Path) -> None:
    assert config_mod.DEFAULT_CONFIG_DIR == tmp_trinity_home
    assert tmp_trinity_home.exists()
    assert (tmp_trinity_home / ".state").exists()
    assert (tmp_trinity_home / ".state" / "models").exists()


def test_fixture_redirects_config_path(tmp_trinity_home: Path) -> None:
    assert config_mod.DEFAULT_CONFIG_PATH == tmp_trinity_home / "config.toml"
