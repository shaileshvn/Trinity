"""Memory works on a PC without the compiled extension."""

import pytest

from trinity.tools.storage.sqlite import SQLiteMemory, _PlainSQLite


@pytest.fixture
def memory(tmp_path, monkeypatch):
    from trinity import _rust_bridge

    def missing():
        raise ImportError("not built here")

    monkeypatch.setattr(_rust_bridge, "get_rust_module", missing)
    m = SQLiteMemory(tmp_path / "memory.db")
    assert isinstance(m._rust_impl, _PlainSQLite)
    return m


def test_what_is_stored_is_found_again(memory, tmp_path):
    a = memory.store("My brother Rahul lives in Pune", source="note", metadata={"k": 1})
    memory.store("मेरा पसंदीदा रंग नीला है")
    assert memory.count() == 2
    found = memory.retrieve("where does Rahul live?")
    assert found[0].content.startswith("My brother") and found[0].metadata == {"k": 1}
    assert memory.retrieve("पसंदीदा रंग")[0].content.endswith("नीला है")
    assert memory.retrieve('"; DROP TABLE x; --') == [] and memory.retrieve("  ") == []
    assert memory.delete(a) and not memory.delete(a) and memory.count() == 1
    assert (
        SQLiteMemory(tmp_path / "memory.db").count() == 1
    )  # still there after a restart
    memory.clear()
    assert memory.count() == 0


def test_a_source_is_replaced_whole(memory):
    memory.replace_source("notes.txt", [("old one", None), ("old two", None)])
    memory.replace_source("notes.txt", [("new", '{"page": 1}')])
    assert memory.count() == 1 and memory.retrieve("new")[0].source == "notes.txt"
    assert memory.retrieve("old") == []
