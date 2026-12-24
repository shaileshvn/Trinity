"""Tests for speech configuration."""

from trinity.core.config import SpeechConfig, TrinityConfig


def test_speech_config_defaults():
    cfg = SpeechConfig()
    assert cfg.backend == "auto"
    assert cfg.model == "base"
    assert cfg.language == ""
    assert cfg.device == "auto"
    assert cfg.compute_type == "float16"


def test_trinity_config_has_speech():
    cfg = TrinityConfig()
    assert hasattr(cfg, "speech")
    assert isinstance(cfg.speech, SpeechConfig)
    assert cfg.speech.backend == "auto"


def test_trinity_system_has_speech_backend():
    """TrinitySystem has a speech_backend attribute."""
    from trinity.system import TrinitySystem

    assert "speech_backend" in TrinitySystem.__dataclass_fields__
