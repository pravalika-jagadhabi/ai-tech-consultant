"""SQLite store: manifest (checkpoints), chunks (+FTS5 keyword index, +vectors), images cache, escalations, runs.
Why SQLite: zero-ops, transactional (idempotent re-ingest), FTS5 built in. For >100k chunks move vectors to pgvector."""
from __future__ import annotations
import json, sqlite3, time
from contextlib import contextmanager
import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages(
  url TEXT PRIMARY KEY, lastmod TEXT, content_hash TEXT, title TEXT,
  status TEXT NOT NULL DEFAULT 'pending',   -- pending | done | failed | removed
  attempts INTEGER NOT NULL DEFAULT 0, error TEXT, active INTEGER NOT NULL DEFAULT 1,
  updated_at REAL);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL, idx INTEGER NOT NULL,
  kind TEXT NOT NULL,                        -- text | image | expert
  title TEXT, heading TEXT, text TEXT NOT NULL, image_url TEXT, embedding BLOB,
  active INTEGER NOT NULL DEFAULT 1, UNIQUE(url, idx, kind));
CREATE INDEX IF NOT EXISTS chunks_url ON chunks(url);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, title, heading, tokenize='porter unicode61');
CREATE TABLE IF NOT EXISTS images(url TEXT PRIMARY KEY, sha256 TEXT, description TEXT, mode TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS escalations(
  id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT NOT NULL, reason TEXT, evidence TEXT,
  status TEXT NOT NULL DEFAULT 'open',      -- open | answered | approved | rejected
  expert TEXT, answer TEXT, scope TEXT, version INTEGER DEFAULT 0, expires_at TEXT,
  created_at REAL, resolved_at REAL, requester TEXT);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, started REAL, finished REAL, state TEXT, report TEXT);
"""


class Store:
    def __init__(self, path: str):
        self.path = path
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN")
        try:
            yield self.db
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    # ---- manifest -------------------------------------------------
    def page(self, url: str):
        return self.db.execute("SELECT * FROM pages WHERE url=?", (url,)).fetchone()

    def upsert_page(self, url: str, **kw):
        if not self.page(url):
            self.db.execute("INSERT INTO pages(url,updated_at) VALUES(?,?)", (url, time.time()))
        sets = ", ".join(f"{k}=?" for k in kw)
        self.db.execute(f"UPDATE pages SET {sets}, updated_at=? WHERE url=?", (*kw.values(), time.time(), url))

    def active_pages(self):
        return self.db.execute("SELECT * FROM pages WHERE active=1").fetchall()

    # ---- chunks ---------------------------------------------------
    def replace_chunks(self, url: str, chunks: list[dict], vectors: np.ndarray, kinds: tuple[str, ...] = ("text", "image")):
        """Atomic + idempotent: old chunks of this URL vanish and new ones appear in one transaction."""
        with self.tx() as db:
            self._drop(url, kinds)
            for c, v in zip(chunks, vectors):
                cur = db.execute(
                    "INSERT INTO chunks(url,idx,kind,title,heading,text,image_url,embedding) VALUES(?,?,?,?,?,?,?,?)",
                    (url, c["idx"], c["kind"], c["title"], c["heading"], c["text"], c.get("image_url"),
                     v.astype(np.float32).tobytes()))
                db.execute("INSERT INTO chunks_fts(rowid,text,title,heading) VALUES(?,?,?,?)",
                           (cur.lastrowid, c["text"], c["title"] or "", c["heading"] or ""))

    def _drop(self, url: str, kinds=("text", "image", "expert")):
        q = ",".join("?" * len(kinds))
        ids = [r[0] for r in self.db.execute(f"SELECT id FROM chunks WHERE url=? AND kind IN ({q})", (url, *kinds))]
        for i in ids:
            self.db.execute("DELETE FROM chunks_fts WHERE rowid=?", (i,))
        self.db.execute(f"DELETE FROM chunks WHERE url=? AND kind IN ({q})", (url, *kinds))

    def deactivate_url(self, url: str):
        with self.tx():
            self._drop(url)
            self.upsert_page(url, active=0, status="removed")

    def all_active_vectors(self):
        rows = self.db.execute("SELECT id, embedding FROM chunks WHERE active=1").fetchall()
        if not rows:
            return [], np.zeros((0, 1), dtype=np.float32)
        return [r["id"] for r in rows], np.vstack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])

    def chunk(self, cid: int):
        return self.db.execute("SELECT * FROM chunks WHERE id=?", (cid,)).fetchone()

    def fts(self, query: str, limit: int):
        try:
            return self.db.execute(
                "SELECT rowid AS id, bm25(chunks_fts) AS score FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY score LIMIT ?",
                (query, limit)).fetchall()
        except sqlite3.OperationalError:
            return []

    # ---- stats ----------------------------------------------------
    def counts(self) -> dict:
        g = lambda q: self.db.execute(q).fetchone()[0]
        return {"pages_active": g("SELECT COUNT(*) FROM pages WHERE active=1"),
                "pages_done": g("SELECT COUNT(*) FROM pages WHERE status='done' AND active=1"),
                "pages_pending": g("SELECT COUNT(*) FROM pages WHERE status='pending' AND active=1"),
                "pages_failed": g("SELECT COUNT(*) FROM pages WHERE status='failed' AND active=1"),
                "pages_removed": g("SELECT COUNT(*) FROM pages WHERE active=0"),
                "chunks": g("SELECT COUNT(*) FROM chunks WHERE active=1"),
                "image_chunks": g("SELECT COUNT(*) FROM chunks WHERE kind='image'"),
                "expert_chunks": g("SELECT COUNT(*) FROM chunks WHERE kind='expert'"),
                "open_escalations": g("SELECT COUNT(*) FROM escalations WHERE status='open'")}
