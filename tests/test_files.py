"""Files and folders: only the user's own, nothing overwritten, a yes before changes."""

import sys

import pytest

from trinity.server import assistant_tools as at
from trinity.server import file_commands as fc
from trinity.server import files as f


@pytest.fixture
def home(monkeypatch, tmp_path):
    base = tmp_path / "home"
    for name in at._FOLDERS:
        (base / name).mkdir(parents=True)
    monkeypatch.setattr(at, "_HOME", base)
    monkeypatch.setattr(at, "_LAST_FILES", [])
    monkeypatch.setattr(f, "_UNDO", [])
    monkeypatch.setattr(f, "_RECENT", [])
    return base


def do(tool, /, **args):
    return f.run(tool, args, "make a new folder")


def yes(held):
    return f.execute(held["action"], held["args"])


def test_make_write_find_move_undo(home):
    assert "Made the folder" in do("make_folder", name="Bills")
    assert "already exists" in do("make_folder", name="Bills")
    for n in ("a", "b"):
        assert "Made" in do("write_file", name=n, text="नमस्ते", inside="Downloads")
    at._LAST_FILES[:] = [home / "Downloads/b.txt"]  # an old list must not matter
    held = do("move_files", from_folder="Downloads", to_folder="Bills")
    assert held["confirm"].startswith("Move 2 items to Desktop")
    assert (home / "Downloads/a.txt").exists()  # not before the yes
    assert yes(held).startswith("Moved 2 items")
    assert (home / "Desktop/Bills/a.txt").read_text("utf-8-sig") == "नमस्ते"
    assert do("undo_files") == "Put back 2."
    assert (home / "Downloads/b.txt").exists() and "no move" in do("undo_files")


def test_nothing_is_overwritten(home):
    (home / "Desktop/a.txt").write_text("mine")
    (home / "Downloads/a.txt").write_text("other")
    assert "File exists" in do("write_file", name="a.txt", text="x")
    at._LAST_FILES[:] = [home / "Downloads/a.txt"]
    assert "Left alone" in yes(do("move_files", numbers=[1], to_folder="Desktop"))
    assert "Left alone" in do("copy_files", numbers=[1], to_folder="Desktop")
    assert (home / "Desktop/a.txt").read_text() == "mine"
    (home / "Downloads/b.txt").write_text("b")
    at._LAST_FILES[:] = [home / "Downloads/b.txt"]
    assert "already something" in do("rename_file", number=1, new_name="a")


def test_rename_keeps_the_kind(home):
    (home / "Desktop/a.txt").write_text("x")
    at._LAST_FILES[:] = [home / "Desktop/a.txt"]
    assert "change what kind" in do("rename_file", number=1, new_name="a.exe")
    assert yes(do("rename_file", number=1, new_name="बिल")) == "Renamed it to बिल.txt."
    do("undo_files")
    assert (home / "Desktop/a.txt").exists()


@pytest.mark.parametrize(
    "where", ["C:/Windows", "../..", "Desktop/../../x", "C:/", "Nowhere", "AppData"]
)
def test_other_places_are_refused(home, where):
    out = do("make_folder", name="x", inside=where)
    assert not out.startswith("Made")


@pytest.mark.parametrize("name", ["a/b", "..", "con", "nul.txt", 'a"b', " . ", ".hidden"])
def test_bad_names(home, name):
    assert not do("make_folder", name=name).startswith("Made")
    assert not list((home / "Desktop").iterdir())


def test_two_folders_with_one_name_are_asked_about(home):
    (home / "Desktop/Bills").mkdir()
    (home / "Documents/Bills").mkdir()
    assert "Which one?" in do("list_folder", folder="Bills")
    assert "is empty" in do("list_folder", folder="Documents/Bills")


def test_what_is_left_alone(home):
    (home / "Documents/my password.txt").write_text("x")
    at._LAST_FILES[:] = [home / "Documents/my password.txt"]
    assert "leave" in do("recycle_files", numbers=[1])
    at._LAST_FILES[:] = [home / "Desktop"]
    assert "leave" in do("recycle_files", numbers=[1])
    outside = home.parent / "outside.txt"
    outside.write_text("x")
    at._LAST_FILES[:] = [outside]
    if sys.platform == "win32" and outside.drive.lower() == "c:":
        assert "leave" in do("move_files", numbers=[1], to_folder="Desktop")
    assert "Say which" in do("recycle_files")
    assert "Say which" in do("move_files", to_folder="Desktop")


def test_the_bin_or_nothing(home, monkeypatch):
    p = home / "Desktop/a.txt"
    p.write_text("x")
    at._LAST_FILES[:] = [p]
    held = do("recycle_files", numbers=[1])
    assert "Recycle Bin: a.txt" in held["confirm"] and p.exists()
    monkeypatch.setattr(f, "_recycle", lambda paths: False)
    assert "left them" in yes(held) and p.exists()


def test_a_folder_never_goes_into_itself(home):
    (home / "Desktop/A/B").mkdir(parents=True)
    at._LAST_FILES[:] = [home / "Desktop/A"]
    assert "into itself" in do("move_files", numbers=[1], to_folder="Desktop/A/B")


def test_more_than_ten_are_found(home):
    for i in range(30):
        (home / f"Downloads/{i}.pdf").write_text("x")
    assert len(at.find_files(kind="pdf")) == 30
    assert at.find_files(kind="folder", name="desk") == []


def test_files_by_name(home):
    for n in ("a.txt", "b.pdf", "c.pdf", "c.txt"):
        (home / "Desktop" / n).write_text("x")
    (home / "Desktop/Sub").mkdir()

    def named(*names):
        held = do("recycle_files", from_folder="Desktop", names=list(names))
        return held if isinstance(held, str) else held["confirm"]

    assert "bin: a.txt." in named("a").lower()
    assert "2 items in the Recycle Bin: b.pdf, c.pdf" in named("*.pdf")
    assert "Which one?" in named("c")
    assert "couldn't find z" in named("z")
    everything = do("recycle_files", from_folder="Desktop")["confirm"]
    assert everything.startswith("Put 4 items") and "Sub" not in everything
    held = do("rename_file", name="a", from_folder="Desktop", new_name="z")
    assert held["confirm"].startswith("Rename a.txt to z.txt")


def test_a_folder_name_means_the_one_beside_the_files(home):
    # Really happened: "into Lists" met another Lists in Documents, and a third was made.
    (home / "Desktop/Trip/Lists").mkdir(parents=True)
    (home / "Documents/App/Lists").mkdir(parents=True)
    (home / "Desktop/Trip/a.txt").write_text("x")
    held = do("move_files", from_folder="Trip", to_folder="Lists")
    assert "to " + str(at.Path("Desktop/Trip/Lists")) in held["confirm"]
    f._RECENT.clear()
    assert "Which one?" in do("list_folder", folder="Lists")  # nothing to go by: asks
    do("list_folder", folder="Trip")
    assert "use that one" in do("make_folder", name="Lists") or not (
        home / "Desktop/Lists"
    ).exists()


def test_a_whole_folder_by_its_name(home):
    (home / "Desktop/Old Trip").mkdir()
    (home / "Desktop/Old Trip/a.txt").write_text("x")
    held = do("recycle_files", names=["Old Trip"])
    assert held["confirm"].startswith("Put 1 item (with 1 files inside)")
    assert held["args"]["paths"] == [str(home / "Desktop/Old Trip")]
    assert "couldn't find" in do("recycle_files", names=["Nothing Such"])
    (home / "Documents/Old Trip").mkdir()
    f._RECENT.clear()
    assert "Which one?" in do("recycle_files", names=["Old Trip"])


def test_searching_a_folders_name_finds_the_folder(home):
    (home / "Desktop/Old Trip").mkdir()
    out = at.run("find_files", {"name": "Old Trip"}, "")
    assert "folder" in out["data"][0]


def test_no_folder_is_made_unasked(home):
    out = f.run("make_folder", {"name": "Lists"}, "move the files into Lists")
    assert "didn't ask" in out and not (home / "Desktop/Lists").exists()


@pytest.mark.parametrize(
    ("said", "tool", "args"),
    [
        ("Make a folder called Lists inside Trinity Test", "make_folder", {"name": "Lists", "inside": "Trinity Test"}),
        ("डेस्कटॉप पर Trinity Test नाम का फोल्डर बनाओ", "make_folder", {"name": "Trinity Test", "inside": "Desktop"}),
        ("Move the two text files in Trinity Test into Lists", "move_files", {"from_folder": "Trinity Test", "to_folder": "Lists", "names": ["*.txt"]}),
        ("move all files from Downloads to Documents/Old", "move_files", {"from_folder": "Downloads", "to_folder": "Documents/Old"}),
        ("copy shopping from Lists to the Trinity Test folder", "copy_files", {"from_folder": "Lists", "to_folder": "Trinity Test", "names": ["shopping"]}),
        ("Find my file called shopping", "find_files", {"name": "shopping"}),
        ("What is in the Trinity Test folder?", "list_folder", {"folder": "Trinity Test"}),
        ("Trinity Test के Lists फोल्डर में क्या-क्या है?", "list_folder", {"folder": "Trinity Test/Lists"}),
        ("Lists फोल्डर से notes फाइल डिलीट कर दो", "recycle_files", {"from_folder": "Lists", "names": ["notes"]}),
        ("Delete the whole Trinity Test folder from my desktop", "recycle_files", {"names": ["Desktop/Trinity Test"]}),
        ("Trinity Test फोल्डर डिलीट कर दो", "recycle_files", {"names": ["Trinity Test"]}),
        ("Downloads की सारी फाइलें Old फोल्डर में डाल दो", "move_files", {"from_folder": "Downloads", "to_folder": "Old"}),
    ],
)  # fmt: skip
def test_plain_requests_need_no_ai(said, tool, args):
    assert fc.command(said) == (tool, args)


@pytest.mark.parametrize(
    "said",
    [
        "move my old work files from Downloads to Documents",  # which are "old work"?
        "delete everything",
        "delete it",
        "undo that",  # nothing to undo
        "what is in the news",
        "find my phone",
        "move on to the next song",
        "make a folder",
        "copy that",
    ],
)
def test_unclear_requests_go_to_the_ai(home, said):
    assert fc.command(said) is None
