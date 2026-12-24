"""Language packs hold the words and voices: moving them out changed no behaviour."""

import re

import pytest

from trinity import languages, trinity_voice
from trinity.server import assistant_tools, trinity_brain


def test_english_loads_first_and_hindi_after_it():
    assert list(languages.packs()) == ["en", "hi"]
    assert all(p["checked_by"] for p in languages.packs().values())


def test_the_confirmation_pattern_is_exactly_this():
    # A new "yes" phrase can approve an action: adding one must be a decision.
    old = (
        # 2026-12-24: "send the message" / "message bhej do" added on purpose (the user
        # said exactly that to a draft and it was not taken as a yes). Still the whole
        # sentence: "send the message to Rahul instead" is not one.
        r"^\s*(yes|yeah|yep|yup|ok(ay)?|sure|send( it| now| this| that)?( the)?( message| msg)?|go ahead|"
        r"confirm(ed)?|do it|"
        r"haan?|ha|ji|haan ji|ji haan|(haan )?kar do|haan karo|"
        r"(message |msg )?bhej( do|o| dijiye)?|haan bhej( do)?|send kar do)\b[\s.!,]*"
        r"((please|sir|trinity)[\s.!,]*){0,2}$"
    )
    assert trinity_brain._YES.pattern == old
    assert (
        trinity_brain._NO.pattern
        == r"^\s*(no|nope|nah|cancel|stop|don'?t|mat|nahin?|rehne do)\b"
    )
    assert (
        trinity_brain._YES_AND.pattern
        == r"^\s*(yes|yeah|yep|ok(ay)?|sure|go ahead|haan?)\b[\s,.!]*(.*)$"
    )


@pytest.mark.parametrize(
    "said", ["yes", "Yes, please, Trinity", "haan bhej do", "ji", "go ahead sir"]
)
def test_yes_phrases_still_approve(said):
    assert trinity_brain._YES.match(said)


@pytest.mark.parametrize("said", ["ok what will that do", "open notepad", "nahi"])
def test_other_phrases_do_not_approve(said):
    assert not trinity_brain._YES.match(said)


def test_remember_forget_remind_words_are_unchanged():
    for kind, said in [
        ("remember", "please remember my plate"),
        ("remember", "yaad rakh lo"),
        ("forget", "forget the code"),
        ("forget", "bhool jao"),
        ("remind", "remind me at five"),
        ("remind", "yaad dila dena"),
    ]:
        assert re.search(rf"\b({languages.phrases(kind)})\b", said, re.I), said
    assert not re.search(rf"\b({languages.phrases('forget')})\b", "open my mail")
    assert assistant_tools.languages is languages


def test_the_hindi_voice_and_detection_come_from_the_pack():
    assert trinity_voice.HINDI_VOICE == "hi-IN-SwaraNeural"
    assert trinity_voice.is_hindi("नमस्ते सर")
    assert trinity_voice.is_hindi("Haan, sir, Vishal sir ne kiya hai. Koi aur baat?")
    assert not trinity_voice.is_hindi("Open my email and read the latest message.")


@pytest.mark.parametrize(
    "tool, args, refusal",
    [
        ("forget", {"fact": "x"}, "Only forget things when the user asks."),
        ("set_reminder", {"text": "x"}, "Only set reminders the user asked for."),
    ],
)
def test_the_tools_check_the_words_from_the_packs(tool, args, refusal):
    assert assistant_tools.run(tool, args, said="open my mail") == refusal
