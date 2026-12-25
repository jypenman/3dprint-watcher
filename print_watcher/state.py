"""What has been seen and processed, kept in a small SQLite database (~/.3dprint-watcher/state.db).

Every model file is identified by a SHA-256 fingerprint of its contents, like a barcode printed on
the plastic itself: rename it, move it to another folder, or copy it, and the watcher still knows it
has done that file. Your categories, groups and review answers are stored by fingerprint too, so
they follow a file through renames.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time

from .config import HOME

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (          -- one row per processed file content
  sha TEXT PRIMARY KEY, path TEXT, name TEXT, size INTEGER, mtime REAL,
  status TEXT, needs_review INTEGER DEFAULT 0, missing INTEGER DEFAULT 0,
  record TEXT, processed_at TEXT, first_seen TEXT, renamed_from TEXT);
CREATE INDEX IF NOT EXISTS files_path ON files(path);
CREATE TABLE IF NOT EXISTS seen (           -- every model file currently in the folder
  path TEXT PRIMARY KEY, size INTEGER, mtime REAL, sha TEXT);
CREATE TABLE IF NOT EXISTS pending (        -- files still changing (copying / downloading)
  path TEXT PRIMARY KEY, size INTEGER, mtime REAL, t0 REAL);
CREATE TABLE IF NOT EXISTS assess (         -- cached "does it fit?" answers, by content
  sha TEXT PRIMARY KEY, fits INTEGER, how TEXT);
CREATE TABLE IF NOT EXISTS user_meta (      -- your categories, groups and review answers
  sha TEXT PRIMARY KEY, category TEXT, group_name TEXT, decision TEXT, note TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS ui (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def file_sha(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


class State:
    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(HOME, "state.db")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript(SCHEMA)
            self._db.commit()

    # -- low level ------------------------------------------------------------------------
    def q(self, sql, args=()):
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def x(self, sql, args=()):
        with self._lock:
            self._db.execute(sql, args)
            self._db.commit()

    def save(self):  # kept for callers; every write already commits
        with self._lock:
            self._db.commit()

    # -- meta -------------------------------------------------------------------------------
    def meta(self, key, default=None):
        r = self.q("SELECT value FROM meta WHERE key=?", (key,))
        return json.loads(r[0]["value"]) if r else default

    def set_meta(self, key, value):
        self.x("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value)))

    # -- processed files -----------------------------------------------------------------
    def record_by_sha(self, sha):
        r = self.q("SELECT record FROM files WHERE sha=?", (sha,))
        return json.loads(r[0]["record"]) if r else None

    def put_record(self, rec: dict):
        now = time.strftime("%Y-%m-%d %H:%M")
        old = self.q("SELECT first_seen FROM files WHERE sha=?", (rec["sha"],))
        self.x("INSERT OR REPLACE INTO files (sha,path,name,size,mtime,status,needs_review,missing,record,"
               "processed_at,first_seen,renamed_from) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (rec["sha"], rec["path"], rec["name"], rec.get("size"), rec.get("mtime"), rec.get("status"),
                int(bool(rec.get("needs_review"))), int(bool(rec.get("missing"))), json.dumps(rec, default=str),
                rec.get("processed_at", now), old[0]["first_seen"] if old else now, json.dumps(rec.get("renamed_from") or [])))

    def records(self, include_missing=False) -> list[dict]:
        rows = self.q("SELECT record, missing FROM files" + ("" if include_missing else " WHERE missing=0"))
        return [json.loads(r["record"]) for r in rows]

    def move_record(self, sha, new_path):
        """Same contents, new name or folder: keep everything, just note the move."""
        rec = self.record_by_sha(sha)
        if rec is None:
            return None
        if rec["path"] != new_path:
            rec.setdefault("renamed_from", [])
            if isinstance(rec["renamed_from"], str):
                rec["renamed_from"] = [rec["renamed_from"]]
            rec["renamed_from"].append(rec["path"])
            rec["path"], rec["name"] = new_path, os.path.basename(new_path)
            rec["notes"] = [n for n in rec.get("notes", []) if not n.startswith("renamed from")] + [
                f"renamed from {os.path.basename(rec['renamed_from'][-1])}"]
        rec["missing"] = False
        self.put_record(rec)
        return rec

    def mark_missing(self, sha, missing=True):
        rec = self.record_by_sha(sha)
        if rec is not None:
            rec["missing"] = missing
            self.put_record(rec)

    # -- seen / pending -------------------------------------------------------------------
    def seen(self) -> dict:
        return {r["path"]: (r["size"], r["mtime"], r["sha"]) for r in self.q("SELECT * FROM seen")}

    def set_seen(self, path, size, mtime, sha=None):
        self.x("INSERT OR REPLACE INTO seen VALUES (?,?,?,?)", (path, size, mtime, sha))

    def drop_seen(self, path):
        self.x("DELETE FROM seen WHERE path=?", (path,))

    def pending(self) -> dict:
        return {r["path"]: (r["size"], r["mtime"], r["t0"]) for r in self.q("SELECT * FROM pending")}

    def set_pending(self, path, size, mtime, t0):
        self.x("INSERT OR REPLACE INTO pending VALUES (?,?,?,?)", (path, size, mtime, t0))

    def drop_pending(self, path):
        self.x("DELETE FROM pending WHERE path=?", (path,))

    # -- fit cache --------------------------------------------------------------------------
    def assess_get(self, sha):
        r = self.q("SELECT fits, how FROM assess WHERE sha=?", (sha,))
        return {"fits_printer": bool(r[0]["fits"]), "how": r[0]["how"]} if r else None

    def assess_set(self, sha, a):
        self.x("INSERT OR REPLACE INTO assess VALUES (?,?,?)", (sha, int(bool(a.get("fits_printer"))), a.get("how")))

    # -- your choices --------------------------------------------------------------------
    def user_meta(self) -> dict:
        return {r["sha"]: {k: r[k] for k in ("category", "group_name", "decision", "note", "updated")}
                for r in self.q("SELECT * FROM user_meta")}

    def set_user_meta(self, sha: str, **fields):
        allowed = {"category", "group_name", "decision", "note"}
        cur = self.user_meta().get(sha, {})
        for k, v in fields.items():
            if k in allowed:
                cur[k] = (str(v)[:200] if v not in (None, "") else None)
        self.x("INSERT OR REPLACE INTO user_meta VALUES (?,?,?,?,?,?)",
               (sha, cur.get("category"), cur.get("group_name"), cur.get("decision"), cur.get("note"),
                time.strftime("%Y-%m-%d %H:%M")))

    def ui(self) -> dict:
        return {r["key"]: json.loads(r["value"]) for r in self.q("SELECT * FROM ui")}

    def set_ui(self, key, value):
        self.x("INSERT OR REPLACE INTO ui VALUES (?,?)", (str(key)[:300], json.dumps(value)))
