from __future__ import annotations

import pytest

trinity_desktop = pytest.importorskip("trinity.trinity_desktop")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "auto"),
        ("", "auto"),
        ("   ", "auto"),
        ("pt", "pt"),
        (" PT ", "pt"),
        ("es", "es"),
    ],
)
def test_stt_language(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("TRINITY_STT_LANGUAGE", raising=False)
    else:
        monkeypatch.setenv("TRINITY_STT_LANGUAGE", value)
    assert trinity_desktop._stt_language() == expected


@pytest.mark.parametrize(
    ("probs", "lang"),
    [
        ([("hi", 0.6), ("en", 0.3)], "hi"),
        ([("ur", 0.5), ("en", 0.4), ("hi", 0.05)], "hi"),  # spoken Hindi heard as Urdu
        ([("en", 0.9), ("hi", 0.05)], "en"),
        ([("cy", 0.6), ("en", 0.3)], "en"),
    ],
)
def test_only_hindi_or_english_is_picked(probs, lang):
    assert trinity_desktop.hindi_or_english(probs) == lang


@pytest.mark.parametrize(
    "heard",
    ["Trinity", "Hey Trinity, open Chrome", "trinidy", "ट्रिनिटी, समय क्या हुआ", "त्रिनिटी"],
)
def test_the_wake_word_is_heard_in_both_scripts(heard):
    assert trinity_desktop._WAKE_ANY.search(heard)
    assert "rinit" not in trinity_desktop._WAKE_PREFIX.sub("", heard)
    assert "ट्रिनिटी" not in trinity_desktop._WAKE_PREFIX.sub("", heard)


@pytest.mark.parametrize("heard", ["the train is late", "train ticket", "ट्रेन कब आएगी"])
def test_other_words_do_not_wake_it(heard):
    assert not trinity_desktop._WAKE_ANY.search(heard)


def test_system_prompt_without_reply_language(monkeypatch):
    monkeypatch.delenv("TRINITY_REPLY_LANGUAGE", raising=False)
    assert trinity_desktop.Brain.system_prompt() == trinity_desktop.Brain.SYSTEM


def test_system_prompt_with_reply_language(monkeypatch):
    monkeypatch.setenv("TRINITY_REPLY_LANGUAGE", "Brazilian Portuguese")
    prompt = trinity_desktop.Brain.system_prompt()
    assert prompt.startswith(trinity_desktop.Brain.SYSTEM)
    expected_suffix = (
        "Always reply in Brazilian Portuguese, whatever language the request is in."
    )
    assert prompt.endswith(expected_suffix)


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("Hello, sir.", True),
        ("Привет, сэр.", True),  # Russian
        ("नमस्ते सर।", True),  # Hindi, Devanagari
        ("42.", True),
        ("...", False),  # punctuation only: nothing to say
        ("___ ", False),
    ],
)
def test_mouth_speaks_sentences_in_any_script(text, spoken):
    mouth = trinity_desktop.Mouth.__new__(trinity_desktop.Mouth)  # no voice threads
    mouth.q, mouth.gen = trinity_desktop.queue.Queue(), 0
    mouth.say(text)
    assert (not mouth.q.empty()) == spoken


@pytest.mark.parametrize(
    ("env", "used"),
    [
        ({}, {"base", "collabora/faster-whisper-small-hindi"}),
        ({"TRINITY_STT_LANGUAGE": "hi"}, {"collabora/faster-whisper-small-hindi"}),
        ({"TRINITY_STT_LANGUAGE": "pt"}, {"small"}),
        ({"TRINITY_DESKTOP_STT": "medium"}, {"medium"}),
    ],
)
def test_only_the_speech_models_needed_are_loaded(monkeypatch, env, used):
    faster_whisper = pytest.importorskip("faster_whisper")
    for name in ("TRINITY_STT_LANGUAGE", "TRINITY_DESKTOP_STT", "TRINITY_HINDI_STT"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(faster_whisper, "WhisperModel", lambda name, **_k: name)
    assert set(trinity_desktop.Hearing().models) == used


def _w(word, start, end, p=1.0):
    from types import SimpleNamespace

    return SimpleNamespace(word=word, start=start, end=end, probability=p)


def test_words_written_after_the_speaker_stopped_are_cut():
    said = [_w("क्रोम", 0.6, 1.1), _w("खोलो", 1.1, 1.5)]
    lead = _w("ट्रेनेटी", 1.5, 2.4, 0.84)  # the hint again, stretched over the silence
    invented = [_w("क्रोम", 2.4, 2.4), _w("\ufffd", 2.4, 2.4)]
    cut = trinity_desktop.spoken_words([*said, lead, *invented])
    assert [w.word for w in cut] == ["क्रोम", "खोलो"]
    # one quick word in the middle is no reason to lose the rest
    quick = [_w("वॉल्यूम", 0, 0.5), _w("चालीस", 0.5, 0.5), _w("करो", 0.5, 0.9)]
    assert trinity_desktop.spoken_words(quick) == quick
