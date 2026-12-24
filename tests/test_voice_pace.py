"""She talks at a conversation's pace: no dead air, and the speed slider counts."""

import numpy as np
import pytest

from trinity import trinity_voice as v

SR = 24000


def test_silence_around_the_words_goes():
    words = np.sin(np.arange(SR) / 10).astype(np.float32) * 0.5
    quiet = np.zeros(SR, np.float32)
    out = v.tight(np.concatenate([quiet[: SR // 4], words, quiet]), SR)
    assert SR <= len(out) <= SR * 1.2
    assert len(v.tight(quiet, SR)) == SR  # nothing said: left alone


def test_a_pause_inside_a_sentence_stays():
    w = np.ones(SR // 2, np.float32) * 0.4
    out = v.tight(np.concatenate([w, np.zeros(SR // 2, np.float32), w]), SR)
    assert len(out) >= SR * 1.5


@pytest.mark.parametrize(
    ("hindi", "speed", "want"),
    [(True, 1, "+22%"), (False, 1, "+10%"), (True, 1.2, "+46%"), (False, 0.7, "-23%")],
)
def test_the_slider_changes_the_rate(monkeypatch, hindi, speed, want):
    monkeypatch.setattr(v, "RATE", "")
    assert v.rate(hindi, speed) == want


def test_a_rate_of_the_users_own_is_kept(monkeypatch):
    monkeypatch.setattr(v, "RATE", "+0%")
    assert v.rate(True) == "+0%"


def test_a_kept_line_is_not_reused_at_another_speed(monkeypatch):
    made = []
    monkeypatch.setattr(v, "_KEPT", {})
    monkeypatch.setattr(v, "_SPEED", [1.0])
    monkeypatch.setattr(v, "keep_ready", lambda: None)
    monkeypatch.setattr(
        v, "_synth", lambda t, voice, speed: made.append(speed) or (np.ones(3), SR)
    )
    v.synth("Done."), v.synth("Done."), v.synth("Done.", speed=1.3)
    assert made == [1.0, 1.3]
