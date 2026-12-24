"""SQLite/FTS5 memory backend — zero-dependency default."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from trinity.core.events import EventType, get_event_bus
from trinity.core.registry import MemoryRegistry
from trinity.tools.storage._stubs import (
    MemoryBackend,
    MemoryBackendUnavailable,
    RetrievalResult,
)


def _check_fts5(conn: sqlite3.Connection) -> bool:
    """Return True if the SQLite build includes FTS5."""
    try:
        opts = conn.execute("PRAGMA compile_options").fetchall()
        return any("FTS5" in o[0].upper() for o in opts)
    except sqlite3.Error:
        return False


class _PlainSQLite:
    """The store the compiled extension provides, with Python's sqlite3: the same calls
    and the same answers. Used when that extension isn't installed."""

    def __init__(self, path: str) -> None:
        import threading

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        if not _check_fts5(self._conn):
            raise sqlite3.OperationalError("this SQLite has no full-text search")
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS plain_documents (
                id TEXT PRIMARY KEY, content TEXT NOT NULL, source TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS plain_documents_fts
            USING fts5(content, source, doc_id UNINDEXED, tokenize='unicode61');
        """)
        self._conn.commit()

    def _add(self, content: str, source: str, meta: Optional[str]) -> str:
        import time
        import uuid

        doc_id = str(uuid.uuid4())
        self._conn.execute(
            "INSERT INTO plain_documents VALUES (?, ?, ?, ?, ?)",
            (doc_id, content, source, meta or "{}", time.time()),
        )
        self._conn.execute(
            "INSERT INTO plain_documents_fts (content, source, doc_id) VALUES (?, ?, ?)",
            (content, source, doc_id),
        )
        return doc_id

    def store(self, content: str, source: str, meta: Optional[str]) -> str:
        with self._lock, self._conn:
            return self._add(content, source, meta)

    def replace_source(self, source: str, documents: list) -> List[str]:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM plain_documents WHERE source = ?", (source,))
            self._conn.execute("DELETE FROM plain_documents_fts WHERE source = ?", (source,))
            return [self._add(content, source, meta) for content, meta in documents]

    def retrieve(self, query: str, top_k: int) -> str:
        import re

        words = re.findall(r"\w+", query, re.UNICODE)[:24]
        if not words:
            return "[]"
        match = " OR ".join(f'"{w}"' for w in words)
        with self._lock:
            rows = self._conn.execute(
                "SELECT d.content, -bm25(plain_documents_fts), d.source, d.metadata "
                "FROM plain_documents_fts JOIN plain_documents d ON d.id = plain_documents_fts.doc_id "
                "WHERE plain_documents_fts MATCH ? ORDER BY bm25(plain_documents_fts) LIMIT ?",
                (match, max(1, int(top_k))),
            ).fetchall()
        return json.dumps(
            [{"content": c, "score": float(s), "source": src, "metadata": m} for c, s, src, m in rows]
        )

    def delete(self, doc_id: str) -> bool:
        with self._lock, self._conn:
            gone = self._conn.execute("DELETE FROM plain_documents WHERE id = ?", (doc_id,)).rowcount
            self._conn.execute("DELETE FROM plain_documents_fts WHERE doc_id = ?", (doc_id,))
        return bool(gone)

    def clear(self) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM plain_documents")
            self._conn.execute("DELETE FROM plain_documents_fts")

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM plain_documents").fetchone()[0])


@MemoryRegistry.register("sqlite")
class SQLiteMemory(MemoryBackend):
    """Full-text search memory backend using SQLite FTS5.

    Uses the built-in ``sqlite3`` module — no extra dependencies.
    """

    backend_id: str = "sqlite"

    def __init__(self, db_path: str | Path = "") -> None:
        if not db_path:
            from trinity.core.config import DEFAULT_CONFIG_DIR

            db_path = str(DEFAULT_CONFIG_DIR / "memory.db")

        self._db_path = str(db_path)

        from trinity._rust_bridge import get_rust_module

        # The Rust backend is mandatory and there is no Python fallback. When
        # the extension is missing from *this* venv, ``get_rust_module`` raises
        # ImportError; translate it into a clear, actionable error so callers
        # never degrade to a misleading "Failed to index path" or a silent
        # no-op (see #502).
        try:
            self._rust_impl = get_rust_module().SQLiteMemory(self._db_path)
        except ImportError:
            # The compiled part isn't on this PC. Python's own SQLite does the same
            # job, a little slower: memory that works beats one that asks for a compiler.
            try:
                self._rust_impl = _PlainSQLite(self._db_path)
            except sqlite3.Error as exc:
                raise MemoryBackendUnavailable(f"Memory couldn't be opened: {exc}") from exc
        self._conn = None  # type: ignore[assignment]

    def _create_tables(self) -> None:
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS documents (
                id       TEXT PRIMARY KEY,
                content  TEXT NOT NULL,
                source   TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts
            USING fts5(
                content,
                source,
                tokenize='porter unicode61'
            );
        """)

    def store(
        self,
        content: str,
        *,
        source: str = "",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Persist *content* and return a unique document id."""
        meta_json = json.dumps(metadata) if metadata else None
        doc_id = self._rust_impl.store(content, source, meta_json)
        bus = get_event_bus()
        bus.publish(
            EventType.MEMORY_STORE,
            {
                "backend": self.backend_id,
                "doc_id": doc_id,
                "source": source,
            },
        )
        return doc_id

    def replace_source(
        self,
        source: str,
        documents: List[tuple[str, Optional[Dict[str, Any]]]],
    ) -> List[str]:
        """Atomically replace all documents associated with *source*."""
        payload = [
            (content, json.dumps(metadata) if metadata else None)
            for content, metadata in documents
        ]
        doc_ids = self._rust_impl.replace_source(source, payload)
        bus = get_event_bus()
        for doc_id in doc_ids:
            bus.publish(
                EventType.MEMORY_STORE,
                {
                    "backend": self.backend_id,
                    "doc_id": doc_id,
                    "source": source,
                },
            )
        return doc_ids

    def retrieve(
        self,
        query: str,
        *,
        top_k: int = 5,
        **kwargs: Any,
    ) -> List[RetrievalResult]:
        """Search via FTS5 MATCH with BM25 ranking — always via Rust backend."""
        if not query.strip():
            return []

        from trinity._rust_bridge import retrieval_results_from_json

        results = retrieval_results_from_json(
            self._rust_impl.retrieve(query, top_k),
        )
        bus = get_event_bus()
        bus.publish(
            EventType.MEMORY_RETRIEVE,
            {
                "backend": self.backend_id,
                "query": query,
                "num_results": len(results),
            },
        )
        return results

    def delete(self, doc_id: str) -> bool:
        """Delete a document by id — always via Rust backend."""
        return self._rust_impl.delete(doc_id)

    def clear(self) -> None:
        """Remove all stored documents — always via Rust backend."""
        self._rust_impl.clear()

    def count(self) -> int:
        """Return the number of stored documents — always via Rust backend."""
        return self._rust_impl.count()

    def close(self) -> None:
        """Close the database connection."""
        pass


__all__ = ["SQLiteMemory"]
