"""Files and folders: make, write, list, copy, move, rename, recycle, and take back.

Same interface as the other tool modules (TOOLS, NAMES, run, execute). Finding and opening
files stays in assistant_tools; what it found last is what the numbers here mean.

The limits, all in _place and _allowed, so no action can step around them:
- Only the user's own folders (Desktop, Documents, Downloads, Pictures, Videos, Music, also
  in OneDrive) and other drives they name. Never Windows, programs, hidden or key files.
- Nothing is ever overwritten: a name that is taken is refused.
- Moving, renaming and recycling are read out first and wait for a yes. Making something
  new, and copying, don't: they change nothing that exists.
- "Delete" is the Recycle Bin. There is no other way to delete here.
- The last move or rename can be taken back.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from trinity.server import assistant_tools as at

_S = {"type": "string"}
_WHERE = {
    "type": "string",
    "description": "A folder: Desktop, Documents/Bills, the name of a folder of theirs, or D:/Videos",
}

# Which files: by name in a folder, or by number in the last list.
_WHICH = {
    "from_folder": {
        "type": "string",
        "description": "The folder they are in. Alone it means every file in it, not the folder itself",
    },
    "names": {
        "type": "array",
        "items": _S,
        "description": "By name, or a kind like *.pdf. For a whole folder: its own name here, and no from_folder",
    },
    "numbers": {
        "type": "array",
        "items": {"type": "integer"},
        "description": "Or: numbers from the last find_files or list_folder result",
    },
}

TOOLS = [
    at._fn(
        "make_folder",
        "Make a new folder. inside = where (Desktop if they didn't say).",
        {"name": _S, "inside": _WHERE},
        ["name"],
    ),
    at._fn(
        "write_file",
        "Make a new text file with some text in it (.txt, .md or .csv). For a quick note on screen use "
        "Notepad instead. Never replaces a file.",
        {"name": _S, "text": _S, "inside": _WHERE},
        ["name", "text"],
    ),
    at._fn(
        "list_folder",
        "What is in a folder. Its files can then be used by number, like a find_files result.",
        {"folder": _WHERE},
        ["folder"],
    ),
    at._fn(
        "copy_files",
        "Copy files into a folder.",
        {**_WHICH, "to_folder": _WHERE},
        ["to_folder"],
    ),
    at._fn(
        "move_files",
        "Move files or folders into a folder (asks the user first). One call for all of them.",
        {**_WHICH, "to_folder": _WHERE},
        ["to_folder"],
    ),
    at._fn(
        "rename_file",
        "Rename one file or folder from the last find_files or list_folder result (asks the user first).",
        {
            "name": _S,
            "from_folder": _WHERE,
            "number": {"type": "integer"},
            "new_name": _S,
        },
        ["new_name"],
    ),
    at._fn(
        "recycle_files",
        "Delete files or a whole folder: they go to the Recycle Bin (asks the user first). To delete a "
        "folder, names=[its name] and nothing else.",
        _WHICH,
    ),
    at._fn(
        "undo_files",
        "Take back the last move or rename done here, when the user asks to undo it.",
        {},
    ),
]
NAMES = {t["function"]["name"] for t in TOOLS}

_TEXT_KINDS = {".txt", ".md", ".csv"}
_RESERVED = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10)),
}
_MOST = 200  # in one go
_UNDO: list[tuple[str, str]] = []  # (where it is now, where it was)


class _No(Exception):
    """Why not, worded for the user."""


# -- where she may work ----------------------------------------------------------------


def _own_roots() -> list[Path]:
    return [r.resolve() for r in at._roots(None)]


def _allowed(p: Path) -> bool:
    """Inside the user's own folders, or on another drive: never the system's places.
    Links are followed first, so one can't lead out."""
    try:
        real = p.resolve()
    except OSError:
        return False
    if any(part.startswith((".", "$")) for part in real.parts[1:]):
        return False
    if any(real == r or r in real.parents for r in _own_roots()):
        return True
    system = Path(os.environ.get("SystemDrive", "C:") + "\\").resolve()
    if sys.platform != "win32" or real.drive.lower() == system.drive.lower():
        return False
    if real.drive.startswith("\\\\"):  # another computer
        return False
    top = real.parts[1].lower() if len(real.parts) > 1 else ""
    return top not in (
        "windows",
        "program files",
        "program files (x86)",
        "programdata",
        "system volume information",
        "recovery",
    )


def _is_top(p: Path) -> bool:
    """Desktop itself, Documents itself, a whole drive: not to be moved or deleted."""
    real = p.resolve()
    return real in _own_roots() or real == Path(real.anchor)


_RECENT: list[Path] = []  # folders used lately, newest first


def _used(folder: Path) -> Path:
    _RECENT[:] = [folder, *(p for p in _RECENT if p != folder)][:5]
    return folder


def _place(where: str, near: Path | None = None) -> Path:
    """The folder someone means: "Desktop", "Documents/Bills", "Bills", "D:/Videos".
    A bare name is first looked for in *near* and in the folders just used: "move them
    into Lists" is the Lists beside them, not another one in Documents."""
    said = (where or "").strip().strip("\"'").replace("\\", "/").rstrip("/")
    said = re.sub(r"^(my|the)\s+|\s+folder$", "", said, flags=re.I) or "Desktop"
    if m := re.fullmatch(r"([a-zA-Z])(:|\s+drive)", said):
        said = f"{m[1]}:/"
    parts = [p for p in said.split("/") if p]
    if ".." in parts:
        raise _No("I can't use that folder.")
    if re.match(r"[a-zA-Z]:", said):
        found = Path(said)
    else:
        first = next((f for f in at._FOLDERS if f.lower() == parts[0].lower()), None)
        if first:
            roots = at._roots(first)
            if not roots:
                raise _No(f"There is no {first} folder here.")
            found = roots[0].joinpath(*parts[1:])
        else:
            beside = [
                b / said
                for b in ([near] if near else [])
                + _RECENT
                + [q.parent for q in _RECENT]
                if (b / said).is_dir()
            ]
            hits = beside[:1] or [
                p for p in folders_named(parts[0]) if p.joinpath(*parts[1:]).is_dir()
            ]
            if not hits:
                raise _No(f"I couldn't find a folder called {where}.")
            if len(hits) > 1:
                names = "; ".join(at._show(p) for p in hits[:5])
                raise _No(
                    f"There are {len(hits)} folders called {parts[0]}: {names}. Which one?"
                )
            found = hits[0].joinpath(*parts[1:])
    if not _allowed(found):
        raise _No("I only work in your own folders, not in Windows' or programs' ones.")
    if not found.is_dir():
        beside = [near, *_RECENT] if near else _RECENT
        twin = next((b / found.name for b in beside if (b / found.name).is_dir()), None)
        if twin and _allowed(twin):  # read out before anything happens
            return _used(twin)
        raise _No(f"There is no folder {at._show(found)}.")
    return _used(found)


def folders_named(name: str) -> list[Path]:
    """The user's folders with exactly this name, top ones first."""
    want, out = name.strip().lower(), []
    for root in at._roots(None):
        depth = len(root.parts)
        for here, dirs, _files in os.walk(root):
            dirs[:] = [
                d for d in dirs
                if d not in at._SKIP_DIRS and not d.startswith((".", "$"))
                and len(Path(here).parts) - depth < 4
            ]  # fmt: skip
            out += [Path(here) / d for d in dirs if d.lower() == want]
    return sorted(set(out), key=lambda p: (len(p.parts), str(p)))


def _name(name: str) -> str:
    """A name Windows accepts, or why not."""
    name = re.sub(r"\s+", " ", str(name or "")).strip().rstrip(". ")
    if not name:
        raise _No("What should it be called?")
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        raise _No("A name can't have any of these: < > : \" / \\ | ? *")
    if (
        len(name) > 120
        or name.startswith((".", "$"))
        or name.split(".")[0].lower() in _RESERVED
    ):
        raise _No("Windows doesn't allow that name.")
    return name


def _picked(args: dict[str, Any]) -> list[Path]:
    """The files meant: named in a folder, or numbered in the last list. Never "whatever
    was listed last": that once would have moved one file of the two asked for."""
    where, names, numbers = (args.get(k) for k in ("from_folder", "names", "numbers"))
    names = [names] if isinstance(names, str) else [str(n) for n in names or []]
    if where:
        inside = [p for p in _place(where).iterdir() if p.name.lower() != "desktop.ini"]
        if names:
            chosen = [p for n in names for p in _called(n, inside)]
        else:
            chosen = [
                p for p in inside if p.is_file() and not p.name.startswith((".", "~"))
            ]
        if not chosen:
            raise _No("There are no files there to use.")
    elif numbers:
        try:
            wanted = [
                int(n) for n in (numbers if isinstance(numbers, list) else [numbers])
            ]
        except (TypeError, ValueError):
            raise _No("Use numbers from the last list.") from None
        if any(not 1 <= n <= len(at._LAST_FILES) for n in wanted):
            raise _No("Use numbers from the last list.")
        chosen = [at._LAST_FILES[n - 1] for n in wanted]
    elif names:
        chosen = [p for n in names for p in _anywhere(n)]
    else:
        raise _No("Say which files: their folder, names or numbers.")
    chosen = sorted(dict.fromkeys(chosen), key=lambda p: p.name.lower())
    if len(chosen) > _MOST:
        raise _No(f"That is {len(chosen)} files. I do at most {_MOST} at a time.")
    for p in chosen:
        if not p.exists():
            raise _No(f"{p.name} isn't there any more. Find the files again.")
        if not _allowed(p) or _is_top(p) or at._SECRET_FILE.search(p.name.lower()):
            raise _No(f"I leave {p.name} alone.")
    return chosen


def _anywhere(name: str) -> list[Path]:
    """One file or folder by its name or path, wherever it is in the user's folders."""
    try:
        return _called(name, at._LAST_FILES)
    except _No:
        pass
    if "/" in name or "\\" in name:
        folder, _, last = name.replace("\\", "/").rstrip("/").rpartition("/")
        return _called(last, list(_place(folder).iterdir()))
    for folder in _RECENT:
        try:
            return _called(name, list(folder.iterdir()))
        except (_No, OSError):
            continue
    want = name.strip().lower()
    hits = folders_named(name) or [
        p
        for p in at.find_files(name=Path(name).stem)
        if want in (p.name.lower(), p.stem.lower())
    ]
    if not hits:
        raise _No(f"I couldn't find {name}.")
    if len(hits) > 1:
        raise _No(
            f"There are {len(hits)} called {name}: "
            + "; ".join(at._show(p) for p in hits[:5])
            + ". Which one?"
        )
    return hits


def _called(name: str, among: list[Path]) -> list[Path]:
    """The ones with a name: whole, without its ending, or a kind (*.pdf)."""
    want = name.strip().strip("\"'").lower()
    if want.startswith("*."):
        return [p for p in among if p.name.lower().endswith(want[1:])]
    found = [p for p in among if p.name.lower() == want] or [
        p for p in among if p.stem.lower() == want
    ]
    if not found:
        raise _No(f"I couldn't find {name} there.")
    if len(found) > 1:
        raise _No(f"There are several: {_names(found)}. Which one?")
    return found


def _names(paths: list[Path]) -> str:
    shown = ", ".join(p.name for p in paths[:5])
    return shown + (f" and {len(paths) - 5} more" if len(paths) > 5 else "")


def _count(paths: list[Path]) -> str:
    return "1 item" if len(paths) == 1 else f"{len(paths)} items"


# -- the tools -------------------------------------------------------------------------


def run(name: str, args: dict[str, Any], said: str) -> Any:
    try:
        if name == "make_folder" and not re.search(
            r"\b(make|create|new|add|bana\w*|naya)\b|बना|नया|नई", said, re.I
        ):
            return "The user didn't ask for a new folder. Use the one they mean, or ask them."
        return _run(name, args)
    except _No as why:
        return str(why)
    except OSError as exc:
        return f"Windows wouldn't let me: {exc.strerror or type(exc).__name__}."


def _run(name: str, args: dict[str, Any]) -> Any:
    if name == "make_folder":
        new = _place(args.get("inside") or "Desktop") / _name(args.get("name"))
        if new.exists():
            return f"{at._show(new)} already exists."
        # The same name just beside where they are working is nearly always that one.
        twin = next(
            (b / new.name for b in _RECENT[1:] if (b / new.name).is_dir()), None
        )
        if twin and not args.get("inside"):
            return f"There is already a folder {at._show(twin)}: use that one."
        new.mkdir()
        _used(new)
        return f"Made the folder {at._show(new)}."

    if name == "write_file":
        file = _name(args.get("name"))
        if Path(file).suffix.lower() not in _TEXT_KINDS:
            if re.fullmatch(r"\.\w{1,5}", Path(file).suffix):
                return "I can write .txt, .md and .csv files."
            file += ".txt"
        new = _place(args.get("inside") or "Desktop") / file
        with new.open("x", encoding="utf-8-sig") as f:  # "x": never over another file
            f.write(str(args.get("text", ""))[:100_000])
        at._LAST_FILES[:] = [new]
        return f"Made {at._show(new)}."

    if name == "list_folder":
        folder = _place(args.get("folder", ""))
        inside = [
            p for p in sorted(folder.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
            if not p.name.startswith((".", "$", "~")) and p.name.lower() != "desktop.ini"
            and not at._SECRET_FILE.search(p.name.lower())
        ]  # fmt: skip
        at._LAST_FILES[:] = inside[:_MOST]
        if not inside:
            return f"{at._show(folder)} is empty."
        return at._untrusted(
            "file names on the PC",
            {
                "folder": at._show(folder),
                "items": len(inside),
                "list": [
                    f"{i}. {p.name}{'/' if p.is_dir() else ''}"
                    for i, p in enumerate(inside[:60], 1)
                ],
            },
        )

    if name == "copy_files":
        files = _picked(args)
        to = _place(args.get("to_folder", ""), near=files[0].parent)
        done, skipped = [], []
        for p in files:
            new = to / p.name
            if new.exists() or p.is_dir():
                skipped.append(p.name)
                continue
            shutil.copy2(p, new)
            done.append(p)
        return _told("Copied", done, skipped, to)

    if name == "move_files":
        files = _picked(args)
        to = _place(args.get("to_folder", ""), near=files[0].parent)
        for p in files:
            if p.is_dir() and (
                p.resolve() == to.resolve() or p.resolve() in to.resolve().parents
            ):
                return f"I can't move {p.name} into itself."
        files = [p for p in files if p.parent.resolve() != to.resolve()]
        if not files:
            return f"They are already in {at._show(to)}."
        return {
            "confirm": f"Move {_count(files)} to {at._show(to)}: {_names(files)}. Say yes to move, or cancel.",
            "action": "move",
            "args": {"paths": [str(p) for p in files], "to": str(to)},
        }

    if name == "rename_file":
        which = {
            "from_folder": args.get("from_folder"),
            "names": args.get("name"),
            "numbers": args.get("number"),
        }
        if not which["names"] and not which["numbers"]:
            return "Say which file to rename."
        picked = _picked(which)
        if len(picked) != 1:
            return "I rename one at a time."
        p = picked[0]
        new = _name(args.get("new_name"))
        if p.is_file() and not Path(new).suffix:
            new += p.suffix
        if p.is_file() and Path(new).suffix.lower() != p.suffix.lower():
            return f"That would change what kind of file it is. Keep {p.suffix} at the end."
        if (p.parent / new).exists():
            return f"There is already something called {new} there."
        return {
            "confirm": f"Rename {p.name} to {new}. Say yes to rename it, or cancel.",
            "action": "rename",
            "args": {"path": str(p), "to": new},
        }

    if name == "recycle_files":
        files = _picked(args)
        inside = sum(sum(len(f) for _, _, f in os.walk(p)) for p in files if p.is_dir())
        more = f" (with {inside} files inside)" if inside else ""
        return {
            "confirm": f"Put {_count(files)}{more} in the Recycle Bin: {_names(files)}. Say yes to delete, or cancel.",
            "action": "recycle",
            "args": {"paths": [str(p) for p in files]},
        }

    if name == "undo_files":
        if not _UNDO:
            return "There is no move or rename to take back."
        back, stuck = 0, []
        for now, was in reversed(_UNDO):
            if (
                Path(now).exists()
                and not Path(was).exists()
                and Path(was).parent.is_dir()
            ):
                shutil.move(now, was)
                back += 1
            else:
                stuck.append(Path(was).name)
        _UNDO.clear()
        return f"Put back {back}." + (
            f" Couldn't put back: {', '.join(stuck[:5])}." if stuck else ""
        )

    return f"Unknown file tool {name}"


def _told(verb: str, done: list[Path], skipped: list[str], to: Path) -> str:
    text = f"{verb} {_count(done)} to {at._show(to)}." if done else f"{verb} nothing."
    if skipped:
        text += f" Left alone, because something with that name is there already or it is a folder: {', '.join(skipped[:5])}."
    return text


def execute(action: str, args: dict[str, Any]) -> str:
    """After the yes. Everything is checked again: time has passed."""
    if action == "rename":
        p = Path(args["path"])
        new = p.with_name(args["to"])
        if not p.exists() or new.exists() or not _allowed(p):
            return "That changed since I asked, so I did nothing."
        p.rename(new)
        _UNDO[:] = [(str(new), str(p))]
        at._LAST_FILES[:] = [new]
        return f"Renamed it to {new.name}."
    paths = [Path(p) for p in args.get("paths", [])]
    if any(not _allowed(p) or _is_top(p) for p in paths):
        return "I leave those alone."
    if action == "move":
        to, done, skipped = Path(args["to"]), [], []
        if not to.is_dir() or not _allowed(to):
            return "That folder isn't there any more, so I moved nothing."
        _UNDO.clear()
        for p in paths:
            new = to / p.name
            if new.exists() or not p.exists():
                skipped.append(p.name)
                continue
            shutil.move(str(p), str(new))
            _UNDO.append((str(new), str(p)))
            done.append(new)
        if done:
            at._LAST_FILES[:] = done
        return _told("Moved", done, skipped, to)
    if action == "recycle":
        there = [p for p in paths if p.exists()]
        if not there:
            return "They aren't there any more."
        if not _recycle(there):
            return "Windows didn't put them in the Recycle Bin, so I left them where they are."
        at._LAST_FILES.clear()
        return f"Put {_count(there)} in the Recycle Bin."
    return f"Unknown file action {action}"


def _recycle(paths: list[Path]) -> bool:
    """The Recycle Bin, or not at all: asked to warn instead of deleting for good (a file
    too big for the bin, a drive without one), and that warning answered with no."""
    if sys.platform != "win32":
        return False
    from ctypes import wintypes as w

    class Op(ctypes.Structure):
        _fields_ = [
            ("hwnd", w.HWND), ("func", w.UINT), ("src", w.LPCWSTR), ("dst", w.LPCWSTR),
            ("flags", w.WORD), ("aborted", w.BOOL), ("maps", ctypes.c_void_p),
            ("title", w.LPCWSTR),
        ]  # fmt: skip

    for p in paths:
        if ctypes.windll.kernel32.GetDriveTypeW(p.resolve().anchor) != 3:
            return False  # only a fixed disk has a Recycle Bin
    src = ctypes.create_unicode_buffer(
        "\0".join(str(p.resolve()) for p in paths) + "\0\0"
    )
    # ALLOWUNDO | NOCONFIRMATION, but WANTNUKEWARNING | SILENT | NOERRORUI
    op = Op(
        None,
        3,
        ctypes.cast(src, w.LPCWSTR),
        None,
        0x40 | 0x10 | 0x4000 | 0x4 | 0x400,
        False,
        None,
        None,
    )
    failed = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return not failed and not op.aborted and not any(p.exists() for p in paths)
