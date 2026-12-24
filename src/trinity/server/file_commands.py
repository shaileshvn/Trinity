"""Common file requests understood without the AI: quicker, the same every time, and no
file name leaves the PC. Whole sentences only; anything else goes to the AI as before.
What changes a file still waits for a yes, read out with the real names."""

from __future__ import annotations

import re
from typing import Any

_THE = r"(?:the |my |a )?"
_Q = "[\"'“”‘’]?"
_END = r"(?: please| for me)?[.!?]*"
_KINDS = {
    "text": "*.txt", "txt": "*.txt", "pdf": "*.pdf", "word": "*.docx", "excel": "*.xlsx",
    "jpg": "*.jpg", "png": "*.png", "mp3": "*.mp3", "mp4": "*.mp4",
}  # fmt: skip
_COUNT = (
    "all every the my of one two three four five six seven eight nine ten both".split()
)

_FOLDER_HI = r"(?:फोल्डर|फ़ोल्डर|folder)"
_FILE_HI = r"(?:फाइल|फ़ाइल|file)"
_IN_HI = r"(?:में|मे|mein|me|पर|par)"
_DO_HI = r"(?:\s*(?:कर|kar))?(?:\s*(?:दो|do|दीजिए|दीजिये))?(?:\s*(?:करो|karo))?[।.!?]*"
_DEL_HI = r"(?:डिलीट|डिलिट|हटा|मिटा|delete|hata|mita)"


def _usual(where: str) -> str:
    from trinity.server.assistant_tools import _FOLDERS

    return next((f for f in _FOLDERS if f.lower() == where.lower()), where)


def _path(where: str) -> str:
    """ "Lists inside Trinity Test", "Trinity Test के Lists" -> "Trinity Test/Lists"."""
    where = where.strip().strip("\"'“”‘’")
    where = re.sub(r"^(?:the|my)\s+|\s+(?:folder|फोल्डर|फ़ोल्डर)$", "", where, flags=re.I)
    if m := re.fullmatch(
        r"(.+?)(?: folder)? (?:in|inside|on|under) (?:the |my )?(.+)", where, re.I
    ):
        return f"{_path(m[2])}/{_path(m[1])}"
    if m := re.fullmatch(
        r"(.+?)(?:\s+(?:फोल्डर|फ़ोल्डर|folder))?\s+(?:के|ke|वाले)(?:\s+अंदर)?\s+(.+)",
        where,
        re.I,
    ):
        return f"{_path(m[1])}/{_path(m[2])}"
    return {"डेस्कटॉप": "Desktop", "डाउनलोड": "Downloads", "डाउनलोड्स": "Downloads",
            "डॉक्यूमेंट्स": "Documents", "डॉक्यूमेंट": "Documents"}.get(where, _usual(where))  # fmt: skip


def _some(words: str) -> list[str] | None:
    """ "the two text" -> ["*.txt"], "all" -> []; None: words it doesn't know."""
    left = [w for w in words.lower().split() if w not in _COUNT and not w.isdigit()]
    if not left:
        return []
    return [_KINDS[left[0]]] if len(left) == 1 and left[0] in _KINDS else None


def _group(tool: str):  # noqa: ANN202
    def act(m: re.Match[str]) -> tuple[str, dict[str, Any]] | None:
        names = _some(m["some"] or "")
        if names is None:
            return None
        args = {"from_folder": _path(m["y"]), "to_folder": _path(m["z"])}
        return tool, args | ({"names": names} if names else {})

    return act


def _one(tool: str):  # noqa: ANN202
    def act(m: re.Match[str]) -> tuple[str, dict[str, Any]] | None:
        name = m["x"].strip()
        if re.search(r"\bfiles\b", name, re.I):  # "my old work files": which are those?
            return None
        where = {"from_folder": _path(m["y"]), "to_folder": _path(m["z"])}
        return tool, where | {"names": [name]}

    return act


def _whole(m: re.Match[str]) -> tuple[str, dict[str, Any]]:
    where = m.groupdict().get("y")
    name = _path(m["x"])
    return "recycle_files", {"names": [f"{_path(where)}/{name}" if where else name]}


def _from(m: re.Match[str]) -> tuple[str, dict[str, Any]]:
    return "recycle_files", {"from_folder": _path(m["y"]), "names": [m["x"].strip()]}


_RULES: list[tuple[re.Pattern[str], Any]] = [
    (re.compile(p + _END if p[-1] != "$" else p, re.I), act)
    for p, act in [
        (
            rf"(?:make|create|add)(?: me)? (?:a )?(?:new )?folder (?:called|named) {_Q}(?P<x>[^/]+?){_Q}"
            rf"(?: (?:in|inside|on|under) {_THE}(?P<y>.+?))?",
            lambda m: ("make_folder", {"name": m["x"]} | ({"inside": _path(m["y"])} if m["y"] else {})),
        ),
        (
            rf"(?:what(?:'s| is| do i have)|show(?: me)? what(?:'s| is)|list(?: the)? files) (?:there )?(?:in|inside) {_THE}(?P<y>.+? folder)",
            lambda m: ("list_folder", {"folder": _path(m["y"])}),
        ),
        (
            rf"(?:find|search for|look for|where is|where's) {_THE}(?:file|folder|document) (?:called|named) {_Q}(?P<x>.+?){_Q}",
            lambda m: ("find_files", {"name": m["x"]}),
        ),
        (rf"move (?P<some>[\w ]*?)\s?files? (?:in|from|inside) {_THE}(?P<y>.+?) (?:to|into) {_THE}(?P<z>.+?)", _group("move_files")),
        (rf"copy (?P<some>[\w ]*?)\s?files? (?:in|from|inside) {_THE}(?P<y>.+?) (?:to|into) {_THE}(?P<z>.+?)", _group("copy_files")),
        (rf"move {_THE}(?:file )?{_Q}(?P<x>.+?){_Q}(?: file)? from {_THE}(?P<y>.+?) (?:to|into) {_THE}(?P<z>.+?)", _one("move_files")),
        (rf"copy {_THE}(?:file )?{_Q}(?P<x>.+?){_Q}(?: file)? from {_THE}(?P<y>.+?) (?:to|into) {_THE}(?P<z>.+?)", _one("copy_files")),
        (
            rf"(?:delete|remove) {_THE}(?:whole |entire )?(?:folder (?:called |named )?{_Q}(?P<x>.+?){_Q}|{_Q}(?P<x2>.+?){_Q} folder)(?: (?:from|on|in) {_THE}(?P<y>.+?))?",
            None,
        ),
        (rf"(?:delete|remove) {_THE}(?:file )?{_Q}(?P<x>.+?){_Q}(?: file)? (?:from|in) {_THE}(?P<y>.+? folder)", _from),
        (
            rf"(?:(?P<y>.+?) {_IN_HI} )?(?P<x>.+?) (?:नाम का|नाम से|naam ka|naam se) (?:एक |ek )?(?:नया |naya )?{_FOLDER_HI} (?:बनाओ|बना|banao|bana){_DO_HI}$",
            lambda m: ("make_folder", {"name": m["x"].strip()} | ({"inside": _path(m["y"])} if m["y"] else {})),
        ),
        (
            rf"(?P<y>.+?) {_FOLDER_HI} {_IN_HI} (?:क्या[\s-]*क्या|kya[\s-]*kya|क्या|kya)(?: रखा| rakha)? (?:है|hai)[।.!?]*$",
            lambda m: ("list_folder", {"folder": _path(m["y"])}),
        ),
        (rf"(?P<y>.+?) {_FOLDER_HI} (?:से|se) (?P<x>.+?)(?: {_FILE_HI})?(?: को| ko)? {_DEL_HI}{_DO_HI}$", _from),
        (rf"(?:(?P<y>.+?) (?:से|se|पर से) )?(?P<x>.+?)(?: वाला| wala)? {_FOLDER_HI}(?: को| ko)? {_DEL_HI}{_DO_HI}$", _whole),
        (
            rf"(?P<y>.+?)(?: {_FOLDER_HI})? (?:की|के|से|ki|ke|se) (?P<some>)(?:सारी |सभी |सब |saari |sari |sab )(?:फाइलें|फ़ाइलें|फाइल|फ़ाइल|files|file)(?: को| ko)? (?P<z>.+?)(?: {_FOLDER_HI})? {_IN_HI} (?:डाल|डालो|मूव|ले जाओ|रख|रखो|move|daal|dalo|rakh|rakho){_DO_HI}$",
            _group("move_files"),
        ),
    ]
]  # fmt: skip


def command(said: str) -> tuple[str, dict[str, Any]] | None:
    """The tool and its arguments for a plain file request, else None."""
    text = re.sub(r"\s+", " ", said).strip()
    text = re.sub(
        r"^(?:please|also|and|now|then|can you|could you)\s+", "", text, flags=re.I
    )
    text = re.sub(r"^also\s+", "", text, flags=re.I)
    if re.fullmatch(
        r"(?:undo|undo (?:that|it|the (?:last )?(?:move|rename))|(?:इसे |ise )?(?:वापस|wapas) (?:करो|कर दो|karo|kar do))[.!।]*",
        text,
        re.I,
    ):
        from trinity.server import files

        return ("undo_files", {}) if files._UNDO else None
    for pattern, act in _RULES:
        m = pattern.fullmatch(text)
        if not m:
            continue
        if act is None:  # "delete folder X" or "delete X folder"
            name, where = _path(m["x"] or m["x2"]), m["y"]
            return "recycle_files", {
                "names": [f"{_path(where)}/{name}" if where else name]
            }
        if (out := act(m)) is not None:
            return out
    return None


def answer(tool: str, result: str, hindi: bool) -> str | None:
    """What to say. None: it didn't work out this way, so the AI should try."""
    from trinity.server import assistant_tools as at

    if re.match(
        r"I couldn't find|There is no folder|There are no files|Say which|Tool failed|Unknown",
        result,
    ):
        return None
    if tool in ("list_folder", "find_files") and result.startswith("UNTRUSTED"):
        found = at._LAST_FILES
        names = ", ".join(
            p.name if tool == "list_folder" else at._show(p) for p in found[:8]
        )
        more = len(found) - 8
        if hindi:
            return f"{len(found)} मिले: {names}" + (
                f" और {more} और।" if more > 0 else "।"
            )
        return f"{len(found)} {'item' if len(found) == 1 else 'items'}: {names}" + (
            f" and {more} more." if more > 0 else "."
        )
    if hindi:
        for pattern, to in (
            (r"Made the folder (.+)\.", "{} फोल्डर बना दिया।"),
            (r"(.+) already exists\.", "{} पहले से है।"),
            (r"(.+) is empty\.", "{} खाली है।"),
            (r"Put back (\d+)\.", "{} वापस रख दिया।"),
        ):
            if m := re.fullmatch(pattern, result):
                return to.format(m[1])
    return result
