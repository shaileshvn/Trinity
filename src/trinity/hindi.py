"""Hindi and Hinglish: one spelling for speech-to-text output, and instant commands.

Speech-to-text writes the same spoken sentence in different ways: "chrome kholo",
"क्रोम खोलो", "क्रोम खोल दो". `latin()` turns all of them into one simple Latin
spelling, and `command()` matches the simple one-step requests against it, so
"आवाज़ बढ़ाओ" works in about 0.1 s without asking the AI, exactly like "volume up".

Like the English instant commands, a pattern must match the whole sentence. Anything
longer, compound or risky goes to the AI (which asks before risky actions).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Any

DEVANAGARI = re.compile(r"[\u0900-\u097f]")

# Her name as speech-to-text writes it, in both scripts. Add what desktop.log shows.
WAKE = (
    r"(?:trinity'?s?|trinit(?:i|ie|ee|y)+|trinidy|trinty|trini ?t(?:y|ee|i)|tr[ea]nity"
    r"|treenity|thinity|tri ?nity|(?:ट्|त्|थ्)र[िीे][नण][िीे]?(?:ट्)?ट[िीे]|ट्रिनटी)"
)
WAKE_END = r"(?![\w\u0900-\u097f])"  # \b fails after a Hindi vowel sign
WAKE_RE = re.compile(WAKE + WAKE_END, re.I)

# English words as Hindi speech-to-text writes them -> English. Names of apps and
# things a command can act on. Add what desktop.log shows it heard.
_LOANWORDS = {
    "क्रोम": "chrome",
    "गूगल": "google",
    "एज": "edge",
    "यूट्यूब": "youtube",
    "युट्यूब": "youtube",
    "यूटयूब": "youtube",
    "युटुब": "youtube",
    "यूटूब": "youtube",
    "जीमेल": "gmail",
    "जिमेल": "gmail",
    "व्हाट्सएप": "whatsapp",
    "व्हाट्सऐप": "whatsapp",
    "व्हाट्सप": "whatsapp",
    "वाट्सएप": "whatsapp",
    "वॉट्सऐप": "whatsapp",
    "वॉट्सएप": "whatsapp",
    "इंस्टाग्राम": "instagram",
    "फेसबुक": "facebook",
    "टेलीग्राम": "telegram",
    "स्पॉटिफाई": "spotify",
    "नोटपैड": "notepad",
    "नोटपेड": "notepad",
    "नोटपॅड": "notepad",
    "कैलकुलेटर": "calculator",
    "कैलक्युलेटर": "calculator",
    "केलकुलेटर": "calculator",
    "कैल्कुलेटर": "calculator",
    "पेंट": "paint",
    "सेटिंग": "settings",
    "सेटिंग्स": "settings",
    "सेटिंग्ज": "settings",
    "टर्मिनल": "terminal",
    "फाइल": "file",
    "फ़ाइल": "file",
    "एक्सप्लोरर": "explorer",
    "वर्ड": "word",
    "एक्सेल": "excel",
    "ब्लेंडर": "blender",
    "वॉल्यूम": "volume",
    "वॉल्युम": "volume",
    "वोल्यूम": "volume",
    "वॉलूम": "volume",
    "वॉलुम": "volume",
    "वाल्यूम": "volume",
    "वॉलियम": "volume",
    "ब्राइटनेस": "brightness",
    "ब्राइटनस": "brightness",
    "स्क्रीन": "screen",
    "म्यूट": "mute",
    "अनम्यूट": "unmute",
    "म्यूजिक": "music",
    "म्यूज़िक": "music",
    "सॉन्ग": "song",
    "सोंग": "song",
    "वीडियो": "video",
    "विडियो": "video",
    "प्ले": "play",
    "पॉज": "pause",
    "पॉज़": "pause",
    "नेक्स्ट": "next",
    "पीसी": "pc",
    "कंप्यूटर": "computer",
    "कम्प्यूटर": "computer",
    "लैपटॉप": "laptop",
    "लॉक": "lock",
    "लोक": "lock",
    "पेज": "page",
    "टैब": "tab",
    "टाइप": "type",
    "ताइप": "type",
    "ताईप": "type",
    "टाईप": "type",
    "टाइपिंग": "typing",
    "मोड": "mode",
    "पायलट": "pilot",
    "ऑन": "on",
    "ऑफ": "off",
    "ऑफ़": "off",
    "स्टार्ट": "start",
    "स्टॉप": "stop",
    "ओपन": "open",
    "टाइम": "time",
    "डेट": "date",
    "स्क्रॉल": "scroll",
    "अप": "up",
    "डाउन": "down",
    "सर": "sir",
    "प्लीज": "please",
    "प्लीज़": "please",
    "ऐप": "app",
    "लाइन": "line",
    "पैराग्राफ": "paragraph",
    "डिलीट": "delete",
    "डिलिट": "delete",
    "अंडू": "undo",
    "ब्लूटूथ": "bluetooth",
    "ब्लूटुथ": "bluetooth",
    "वाईफाई": "wifi",
    "वाइफाइ": "wifi",
    "वाई-फाई": "wifi",
    "डिस्प्ले": "display",
    "साउंड": "sound",
    "वॉलपेपर": "wallpaper",
    "विंडोज": "windows",
    "अपडेट": "update",
    "कॉपी": "copy",
    "पेस्ट": "paste",
    "क्लिपबोर्ड": "clipboard",
    "रिमाइंड": "remind",
    "रिमाइंडर": "reminder",
    "अलार्म": "alarm",
    "एप": "app",
}

# Everyday words, all spoken forms -> one spelling the patterns below use.
_WORDS = {
    "खोलो": "kholo", "खोल": "khol", "खोलिए": "kholo", "खोलना": "kholo", "खोले": "kholo",
    "चालू": "chalu", "चलाओ": "chalao", "चला": "chala", "चलाइए": "chalao", "चलाना": "chalao",
    "बंद": "band", "बन्द": "band", "बजाओ": "bajao", "बजा": "baja", "रोको": "roko",
    "रोक": "rok", "रुको": "ruko", "करो": "karo", "कर": "kar", "करें": "karo",
    "करिए": "karo", "कीजिए": "karo", "करना": "karo", "दो": "do", "दीजिए": "do",
    "दे": "do", "बढ़ाओ": "badhao", "बढ़ा": "badha", "बढ़ाइए": "badhao", "घटाओ": "ghatao",
    "घटा": "ghata", "कम": "kam", "ज्यादा": "zyada", "तेज": "tez", "धीमा": "dheema",
    "धीमी": "dheemi", "धीरे": "dheere", "आवाज": "awaaz", "आवास": "awaaz", "रोशनी": "roshni",
    "गाना": "gaana", "गाने": "gaana", "अगला": "agla", "अगली": "agla", "पिछला": "pichla",
    "पिछली": "pichla", "समय": "samay", "वक्त": "waqt", "क्या": "kya", "कितने": "kitne",
    "कितना": "kitna", "बजे": "baje", "बज": "baj", "रहे": "rahe", "रहा": "raha",
    "है": "hai", "हैं": "hai", "हुआ": "hua", "हुए": "hue", "अभी": "abhi", "आज": "aaj",
    "तारीख": "tareekh", "दिन": "din", "कौन": "kaun", "सा": "sa", "सी": "si", "की": "ki",
    "का": "ka", "के": "ke", "को": "ko", "पर": "par", "पे": "par", "मेरा": "mera",
    "मेरी": "meri", "मेरे": "mere", "नीचे": "neeche", "ऊपर": "upar", "पीछे": "peeche",
    "जाओ": "jao", "मुझे": "mujhe", "बताओ": "batao", "बताइए": "batao", "बता": "bata",
    "जरा": "zara", "थोड़ा": "thoda", "थोड़ी": "thoda", "और": "aur", "लिखो": "likho",
    "लिख": "likh", "लिखना": "likhna", "लिखिए": "likho", "शुरू": "shuru", "शुरु": "shuru",
    "हां": "haan", "जी": "ji", "नहीं": "nahi", "नही": "nahi", "ना": "nahi", "मत": "mat",
    "रहने": "rehne", "भेज": "bhej", "भेजो": "bhejo", "याद": "yaad", "रख": "rakh",
    "रखो": "rakho", "रखना": "rakhna", "लो": "lo", "दिला": "dila", "दिलाओ": "dilao",
    "दिलाना": "dilana", "देना": "dena", "भूल": "bhool", "भूलो": "bhoolo", "देख": "dekh",
    "देखो": "dekho", "दिख": "dikh", "हटाओ": "hatao", "हटा": "hata", "मिटाओ": "mitao",
    "मिटा": "mita", "नई": "nai", "नयी": "nai", "नया": "naya", "लगाओ": "lagao", "लगा": "laga",
    "जो": "jo", "मैं": "main", "बोलूं": "bolu", "वो": "wo", "वही": "wahi", "वह": "wo",
    "सुनो": "suno", "गया": "gaya", "हो": "ho", "ये": "ye", "यह": "ye", "कि": "ki", "बस": "bas", "वापस": "wapas",
}  # fmt: skip

# The same words typed or heard in Latin letters.
_LATIN = {
    "kholiye": "kholo", "kholna": "kholo", "khole": "kholo", "chaalu": "chalu",
    "chaloo": "chalu", "bandh": "band", "karein": "karo", "kariye": "karo",
    "kijiye": "karo", "karna": "karo", "kardo": "kar do", "kro": "karo", "kholdo": "khol do", "krdo": "kar do",
    "de": "do", "dijiye": "do", "badao": "badhao", "badhaao": "badhao", "bada": "badha",
    "badhado": "badha do", "ghatado": "ghata do", "avaaz": "awaaz", "awaz": "awaaz",
    "aawaz": "awaaz", "aawaaz": "awaaz", "avaz": "awaaz", 
    "gana": "gaana", "gaane": "gaana", "gane": "gaana", "aglaa": "agla", "agli": "agla",
    "pichhla": "pichla", "pichli": "pichla", "pichhli": "pichla", "vakt": "waqt",
    "wakt": "waqt", "tarikh": "tareekh", "taarikh": "tareekh", "hain": "hai", "h": "hai",
    "niche": "neeche", "neche": "neeche", "oopar": "upar", "uper": "upar", "pe": "par",
    "piche": "peeche", "pichhe": "peeche", "jara": "zara", "thodi": "thoda",
    "likhiye": "likho", "suru": "shuru", "shuroo": "shuru", "yeh": "ye", "yah": "ye",
    "tej": "tez", "jyada": "zyada", "setting": "settings", "bataiye": "batao",
}  # fmt: skip

# Round numbers said as words ("volume chaalis karo").
_NUMBERS = {
    "शून्य": "0", "पांच": "5", "दस": "10", "पंद्रह": "15", "बीस": "20", "पच्चीस": "25",
    "तीस": "30", "पैंतीस": "35", "चालीस": "40", "पैंतालीस": "45", "पचास": "50",
    "साठ": "60", "सत्तर": "70", "पचहत्तर": "75", "अस्सी": "80", "नब्बे": "90", "सौ": "100",
    "das": "10", "bees": "20", "tees": "30", "chalis": "40", "chaalis": "40",
    "chalees": "40", "pachas": "50", "pachaas": "50", "saath": "60", "sattar": "70",
    "assi": "80", "nabbe": "90", "sau": "100",
}  # fmt: skip

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _plain(text: str) -> str:
    """No nukta (ज़ -> ज, ढ़ -> ढ), one chandrabindu: recognizers use either."""
    text = unicodedata.normalize("NFD", text).replace("\u093c", "")
    return unicodedata.normalize("NFC", text).replace("\u0901", "\u0902")


_FROM_DEVANAGARI = {
    _plain(k): v for k, v in {**_WORDS, **_LOANWORDS, **_NUMBERS}.items()
}

# Speech-to-text slips on vowels and on ट/त, ड/द ("ताइपिंग", "वलुम", "अफिस"), so a word it
# doesn't know is also looked up by its consonants alone. Only for words with 3 or more,
# and only when that points to one word: a command must still match as a whole sentence.
_ALIKE = str.maketrans("टठथडढधणशषभघझखछफ", "तततदददनससबगजकचप")


def _bones(word: str) -> str:
    bones = re.sub(r"[^क-ह]", "", word.replace("ं", "न")).translate(_ALIKE)
    return re.sub(r"(.)\1+", r"\1", bones.replace("य", ""))


def _by_bones() -> dict[str, str]:
    found: dict[str, set[str]] = {}
    # Names and numbers only: everyday words are too alike ("लेकिन" is not "लिखना").
    for word, to in {**_LOANWORDS, **_NUMBERS}.items():
        if DEVANAGARI.search(word) and len(bones := _bones(_plain(word))) >= 3:
            found.setdefault(bones, set()).add(to)
    return {b: next(iter(to)) for b, to in found.items() if len(to) == 1}


_BY_BONES = _by_bones()


def _word(word: str, guess: bool) -> str:
    if word in _FROM_DEVANAGARI:
        return _FROM_DEVANAGARI[word]
    if guess and DEVANAGARI.search(word):
        return _BY_BONES.get(_bones(word), word)
    return _NUMBERS.get(word, _LATIN.get(word, word))


def latin(text: str, guess: bool = True) -> str:
    """The sentence in one simple spelling: lower case, no punctuation, known Hindi
    words and app names in Latin letters. Words it doesn't know stay as they are.
    guess=False: no misheard spellings either, for a yes that approves something."""
    text = _plain(text.lower()).translate(_DIGITS)
    text = re.sub(r"[।॥.,!?…:;\"'“”‘’%\-]+", " ", text)
    words = [_word(w, guess) for w in text.split()]
    return " ".join(_LATIN.get(w, w) for w in words)


_POLITE = re.compile(
    r"^((please|sir|zara|mujhe|abhi) )+|( (please|sir|na|zara|abhi))+$"
)
_DO = r"( karo| kar do| do)?"
_V = r"(volume|awaaz|sound)( ko)?"

_SITES = {
    "youtube": "youtube.com",
    "gmail": "mail.google.com",
    "google": "google.com",
    "whatsapp": "web.whatsapp.com",
    "instagram": "instagram.com",
    "facebook": "facebook.com",
}


def _media(action: str) -> tuple[str, dict[str, Any]]:
    return ("media_control", {"action": action})


def _keys(keys: str) -> tuple[str, dict[str, Any]]:
    return ("desktop_keys", {"keys": keys, "app": "Edge"})


_DAYS = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()
_MONTHS = (
    "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
)


def _time(_m: re.Match[str]) -> str:
    now = datetime.now()
    hour = now.hour % 12 or 12
    if now.minute == 0:
        return f"अभी {hour} बजे हैं।"
    return f"अभी {hour} बजकर {now.minute} मिनट हुए हैं।"


def _date(_m: re.Match[str]) -> str:
    now = datetime.now()
    return f"आज {_DAYS[now.weekday()]}, {now.day} {_MONTHS[now.month - 1]} {now.year} है।"


def _open(m: re.Match[str]) -> tuple[str, dict[str, Any]]:
    name = m["app"].strip()
    if name in _SITES:
        return ("open_website", {"url_or_search": _SITES[name]})
    return ("open_app", {"name": name})


_COMMANDS: list[tuple[re.Pattern[str], Any]] = [
    (re.compile(p), act)
    for p, act in [
        (
            r"youtube (par|se|mein|me|में|से|kholkar|खोलकर|kholo aur) (?P<q>.+?)"
            r"( (play|chalao|chala do|chala|bajao|baja do|baja|lagao|laga do|suna do|sunao|सुनाओ)( karo| kar do| do)?)",
            lambda m: ("play_on_youtube", {"query": m["q"]}),
        ),
        (r"pilot mode (on|chalu|shuru|start)" + _DO, lambda m: ("pilot", {"on": True})),
        (r"pilot mode (off|band|stop)" + _DO, lambda m: ("pilot", {"on": False})),
        (
            r"((abhi )?(kya )?(time|samay|waqt) (kya )?(hai|hua|ho raha)( hai)?( batao)?"
            r"|(abhi )?kitne baje( hai| rahe hai)?|(abhi )?kitna (baj raha hai|baja hai|time hua( hai)?)"
            r"|(time|samay) batao|kitne baj rahe hai)",
            _time,
        ),
        (
            r"(aaj (ki|ka) )?(tareekh|date|din) (kya|kaun sa) hai|aaj (ki )?(kya )?(tareekh|date)( kya)?( hai)?"
            r"|aaj (kaun sa|kya) din hai|aaj kaun si (tareekh|date) hai",
            _date,
        ),
        (
            rf"{_V} (?P<n>\d{{1,3}})( par)?( percent| pratishat)?" + _DO,
            lambda m: (
                "media_control",
                {"action": "set_volume", "level": min(int(m["n"]), 100)},
            ),
        ),
        (
            rf"{_V} (thoda (aur )?|aur )?(badhao|badha do|badha|tez|zyada|up)" + _DO,
            lambda m: _media("volume_up"),
        ),
        (
            rf"{_V} (thoda (aur )?|aur )?(ghatao|ghata do|ghata|kam|dheemi|dheema|dheere|down)"
            + _DO,
            lambda m: _media("volume_down"),
        ),
        (
            rf"({_V} (band|mute)|mute|unmute|{_V} (chalu|unmute))" + _DO,
            lambda m: _media("mute"),
        ),
        (
            r"(agla|next) (gaana|song|music|video|track)( chalao| bajao| laga do| lagao| play)?"
            + _DO,
            lambda m: _media("next"),
        ),
        (
            r"(pichla|previous) (gaana|song|music|video|track)( chalao| bajao| laga do| lagao| play)?"
            + _DO,
            lambda m: _media("previous"),
        ),
        (
            r"(?:(?:is|ye|yeh|this|us|इस|ये|यह|उस) )?(gaana|gaana ko|music|music ko|video|video ko|song) "
            r"(roko|rok do|band|pause|chalao|chala do|bajao|baja do|play|chalu|shuru)"
            + _DO,
            lambda m: _media("play_pause"),
        ),
        (
            r"(screen (ki )?)?(brightness|roshni)( ko)? (?P<n>\d{1,3})( par)?( percent| pratishat)?"
            + _DO,
            lambda m: ("set_brightness", {"level": min(int(m["n"]), 100)}),
        ),
        (
            r"(mera |mere )?(pc|computer|laptop|screen)( ko)? lock" + _DO,
            lambda m: ("lock_pc", {}),
        ),
        (
            r"(page |thoda |page thoda )?(neeche|down)( scroll| jao)?" + _DO
            + r"|scroll (neeche|down)" + _DO,
            lambda m: _keys("pagedown"),
        ),
        (
            r"(page |thoda |page thoda )?(upar|up)( scroll| jao)?" + _DO
            + r"|scroll (upar|up)" + _DO,
            lambda m: _keys("pageup"),
        ),
        (r"(agla|next) tab( kholo| par jao)?", lambda m: _keys("ctrl+tab")),
        (r"(pichla|previous) tab( kholo| par jao)?", lambda m: _keys("ctrl+shift+tab")),
        (r"(peeche|wapas) (jao|chalo)", lambda m: _keys("alt+left")),
        (
            r"(meri |mere )?screen par kya (hai|dikh raha hai|likha hai)( batao)?",
            lambda m: ("read_screen", {"question": "What is on this screen?"}),
        ),
        (
            r"(?P<app>[a-z][a-z ]{1,30}?)( app)?( ko)? "
            r"(kholo|khol do|open|open karo|open kar do|chalu karo|chalu kar do|start karo|start kar do)",
            _open,
        ),
    ]
]  # fmt: skip


def command(said: str) -> Any:
    """What a simple Hindi/Hinglish sentence asks for: a (tool, args) pair, a spoken
    answer (str), or None when it isn't one of the instant commands."""
    text = _POLITE.sub("", latin(said)).strip()
    if not text:
        return None
    for pat, act in _COMMANDS:
        if m := pat.fullmatch(text):
            return act(m)
    return None


# What the tools answer is English; the instant path never reaches the AI, so say the
# usual ones in Hindi here. Anything not listed is spoken as it is.
_SPOKEN: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r'UNTRUSTED DATA from YouTube.*"playing":.*', re.S), "चला दिया।"),
    (re.compile(r"I couldn't pick a video.*", re.S), "यूट्यूब पर नतीजे खोल दिए हैं।"),
    (re.compile(r"Opened (www\.)?(?P<x>.{1,60}?)(\.com)?\."), "{x} खोल दिया।"),
    (
        re.compile(r"(www\.)?(?P<x>.{1,60}?)(\.com)? (was|is) already open.*", re.S),
        "{x} पहले से खुला है।",
    ),
    (
        re.compile(r"I couldn't find an app called (?P<x>.{1,60}?) on this PC\."),
        "इस पीसी पर {x} नहीं मिला।",
    ),
    (re.compile(r"Pressed .*", re.S), "हो गया।"),
    (re.compile(r"Volume set to about (?P<x>\d+)%\."), "आवाज़ {x} प्रतिशत कर दी।"),
    (re.compile(r"Volume up .*"), "आवाज़ बढ़ा दी।"),
    (re.compile(r"Volume down .*"), "आवाज़ कम कर दी।"),
    (re.compile(r"Brightness set to (?P<x>\d+)%\."), "ब्राइटनेस {x} प्रतिशत कर दी।"),
    (
        re.compile(r"This screen doesn't allow brightness control\."),
        "इस स्क्रीन की ब्राइटनेस यहाँ से नहीं बदलती।",
    ),
    (re.compile(r"Done: .*"), "हो गया।"),
    (re.compile(r"Okay, (cancelled|I've discarded that draft)\."), "ठीक है, रद्द कर दिया।"),
    (re.compile(r"That didn't work: .*", re.S), "यह नहीं हो पाया। एक बार फिर से बोलिए।"),
    (re.compile(r"PC locked\."), "पीसी लॉक कर दिया।"),
]


def spoken(result: str) -> str:
    for pat, to in _SPOKEN:
        if m := pat.fullmatch(result.strip()):
            return to.format(**m.groupdict())
    return result
