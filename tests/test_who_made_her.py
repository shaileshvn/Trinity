"""Who made her: the creator's name, the same every time, and nothing untrue."""

import pytest

from trinity.server import trinity_brain as b


@pytest.fixture(autouse=True)
def creator(monkeypatch):
    monkeypatch.setenv("TRINITY_CREATOR", "Spidhunt Studios")
    monkeypatch.setenv("TRINITY_PROVIDER", "gemini")


@pytest.mark.parametrize(
    "said",
    [
        "Who made you?",
        "Trinity, who created you",
        "who is your creator?",
        "तुम कौन हो और तुम्हें किसने बनाया?",
        "ट्रिनिटी, आपको किसने बनाया है",
        "tumhe kisne banaya",
        "tumhara malik kaun hai",
    ],
)
def test_the_creator_is_named_without_the_ai(monkeypatch, said):
    monkeypatch.setattr(b, "_chat_stream", lambda *a, **k: pytest.fail("asked the AI"))
    out = b.reply("t", [{"role": "user", "content": said}])[0]
    assert "Spidhunt Studios" in out
    assert ("बनाया" in out) == (not said.isascii() or said.startswith("tum"))


@pytest.mark.parametrize(
    "said",
    [
        "Are you based on another project?",
        "are you Gemini?",
        "were you made by Google",
        "which model do you use",
        "तुम किस मॉडल पर चलती हो",
    ],
)
def test_what_is_under_her_is_not_denied(said):
    out = b._about_me(said)
    assert "Spidhunt Studios" in out and "Google" in out
    assert "open-source" in out or "ओपन सोर्स" in out


@pytest.mark.parametrize(
    "said",
    [
        "who made YouTube",
        "who made you tube",
        "who built the Taj Mahal",
        "are you busy?",
        "are you there",
    ],
)
def test_other_questions_are_not_taken(said):
    assert b._about_me(said) is None


def test_without_a_name_the_ai_answers(monkeypatch):
    monkeypatch.delenv("TRINITY_CREATOR")
    assert b._about_me("who made you") is None
