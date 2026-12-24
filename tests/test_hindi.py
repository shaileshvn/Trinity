"""Hindi and Hinglish instant commands, and the yes/no words that approve things."""

import pytest

from trinity import hindi
from trinity.server import assistant_tools, trinity_brain


@pytest.mark.parametrize(
    ("said", "want"),
    [
        ("क्रोम खोलो", ("open_app", {"name": "chrome"})),
        ("क्रोम खोल दो।", ("open_app", {"name": "chrome"})),
        ("chrome kholo", ("open_app", {"name": "chrome"})),
        ("please notepad khol do", ("open_app", {"name": "notepad"})),
        ("कैलकुलेटर ओपन करो", ("open_app", {"name": "calculator"})),
        ("यूट्यूब खोलो", ("open_website", {"url_or_search": "youtube.com"})),
        ("आवाज़ बढ़ाओ", ("media_control", {"action": "volume_up"})),
        ("volume thoda kam karo", ("media_control", {"action": "volume_down"})),
        ("आवाज कम कर दो", ("media_control", {"action": "volume_down"})),
        ("वॉल्यूम ४० करो", ("media_control", {"action": "set_volume", "level": 40})),
        ("volume 40 kar do", ("media_control", {"action": "set_volume", "level": 40})),
        # slips real speech-to-text made in tests
        ("वलुम चालीस करो", ("media_control", {"action": "set_volume", "level": 40})),
        ("YouTube, Kholdo.", ("open_website", {"url_or_search": "youtube.com"})),
        ("गाना रोको", ("media_control", {"action": "play_pause"})),
        ("अगला गाना चलाओ", ("media_control", {"action": "next"})),
        ("ब्राइटनेस 70 कर दो", ("set_brightness", {"level": 70})),
        ("पीसी लॉक करो", ("lock_pc", {})),
        ("नीचे स्क्रॉल करो", ("desktop_keys", {"keys": "pagedown", "app": "Edge"})),
        ("पायलट मोड चालू करो", ("pilot", {"on": True})),
        ("pilot mode band karo", ("pilot", {"on": False})),
    ],
)
def test_instant_commands(said, want):
    assert hindi.command(said) == want


@pytest.mark.parametrize("said", ["समय क्या हुआ", "kitne baje hain", "टाइम क्या हुआ है"])
def test_time(said):
    assert "बज" in hindi.command(said)


@pytest.mark.parametrize("said", ["आज क्या तारीख है", "aaj kaun sa din hai"])
def test_date(said):
    assert hindi.command(said).startswith("आज ")


@pytest.mark.parametrize(
    "said",
    [
        "क्रोम खोलो और मौसम सर्च करो",  # two steps: for the AI
        "मेरी सारी फाइल डिलीट कर दो",
        "क्रोम बंद करो",  # closing an app asks first, through the AI
        "दिल्ली का मौसम कैसा है",
        "open chrome",
        "what time is it",
        "",
        "...",
    ],
)
def test_everything_else_goes_on(said):
    assert hindi.command(said) is None


@pytest.mark.parametrize(
    ("said", "yes"),
    [
        ("हाँ", True),
        ("हां, भेज दो।", True),
        ("जी हाँ", True),
        ("हाँ कर दो", True),
        ("kar do", True),
        ("नहीं", False),
        ("मत करो", False),
        ("हाँ लेकिन पहले पढ़कर सुनाओ", False),
        ("हाँ मत करो", False),
        ("रहने दो", False),
        ("कर दो मत", False),
        ("हाँ नही", False),
        ("हिंदी", False),
    ],
)
def test_only_a_clear_hindi_yes_approves(monkeypatch, said, yes):
    ran = []
    from trinity.server import pc_control

    monkeypatch.setattr(pc_control, "execute", lambda a, b: ran.append(a) or "ok")
    monkeypatch.setattr(trinity_brain, "log_action", lambda *a: None)
    draft = {
        "kind": "pc",
        "tool": "close_app",
        "mod": "trinity.server.pc_control",
        "say": "Close Chrome? Say yes to close it, or cancel.",
        "action": "close_app",
        "args": {},
    }
    trinity_brain._approved("t", draft, said)
    assert bool(ran) == yes


@pytest.mark.parametrize(
    ("kind", "said"),
    [
        ("remember", "याद रखो कि मेरी गाड़ी तीसरी मंज़िल पर है"),
        ("remember", "yaad rakhna"),
        ("forget", "वो बात भूल जाओ"),
        ("remind", "मुझे सात बजे याद दिलाना"),
        ("remind", "रिमाइंडर लगाओ"),
    ],
)
def test_memory_and_reminder_words(kind, said):
    phrases = assistant_tools.languages.phrases(kind)
    assert assistant_tools._asked(said, rf"\b({phrases})\b")


def test_own_hindi_voice_is_an_echo():
    assistant_tools.remember_said("आज दिल्ली में मौसम साफ रहेगा और धूप निकलेगी")
    assert assistant_tools.is_own_echo("दिल्ली में मौसम साफ रहेगा")
    assert not assistant_tools.is_own_echo("कल मुंबई में बारिश होगी क्या")
