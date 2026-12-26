"""Research journal: append-only, hash-chained, searchable.

Entries are never edited or deleted. A correction is a new entry pointing at the one it
corrects. A thesis cannot be saved without saying what would prove it wrong.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from datetime import date

from .provenance import iso, parse_iso, utcnow

KINDS = ("thesis", "note", "decision", "review", "correction")
REVIEW_REASONS = ("stated", "luck", "missed", "too-early")

SCHEMA = """
CREATE TABLE IF NOT EXISTS journal (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, created_at TEXT, kind TEXT, book TEXT,
  subject TEXT, title TEXT, body TEXT, corrects TEXT, prev_hash TEXT, hash TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS journal_fts USING fts5(id UNINDEXED, title, text);
CREATE TRIGGER IF NOT EXISTS journal_no_update BEFORE UPDATE ON journal
BEGIN SELECT RAISE(ABORT, 'journal entries cannot be edited; add a correction'); END;
CREATE TRIGGER IF NOT EXISTS journal_no_delete BEFORE DELETE ON journal
BEGIN SELECT RAISE(ABORT, 'journal entries cannot be deleted'); END;
"""


class JournalError(ValueError):
    pass


def _canon(d: dict) -> str:
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _text_of(body: dict) -> str:
    parts = []
    for v in body.values():
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, list):
            parts.extend(str(x) for x in v)
    return " ".join(parts)


class Journal:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        conn.executescript(SCHEMA)
        conn.commit()

    def _validate(self, kind: str, body: dict, corrects: str | None) -> None:
        if kind not in KINDS:
            raise JournalError(f"kind must be one of {KINDS}")
        if kind == "thesis":
            claim = (body.get("claim") or "").strip()
            if not claim:
                raise JournalError("A thesis needs a one-sentence claim.")
            if not (body.get("falsifier") or "").strip():
                raise JournalError("Say what would prove this thesis wrong before saving it.")
            horizon = body.get("horizon")
            if horizon:
                try:
                    date.fromisoformat(horizon)
                except ValueError as e:
                    raise JournalError("Horizon must be a date (YYYY-MM-DD).") from e
        if kind == "review":
            tid = body.get("thesis_id")
            if not tid or not self.get(tid) or self.get(tid)["kind"] != "thesis":
                raise JournalError("A review must point at an existing thesis.")
            if body.get("reason") not in REVIEW_REASONS:
                raise JournalError(f"Review reason must be one of {REVIEW_REASONS}.")
        if kind == "correction":
            if not corrects or not self.get(corrects):
                raise JournalError("A correction must point at the entry it corrects.")
            if not (body.get("text") or "").strip():
                raise JournalError("Say what the correction changes.")
        if kind in ("note", "decision") and not (body.get("text") or "").strip():
            raise JournalError("The entry is empty.")

    def add(self, kind: str, body: dict, *, book: str = "personal", subject: str | None = None,
            title: str | None = None, corrects: str | None = None, created_at: str | None = None) -> dict:
        body = {k: v for k, v in (body or {}).items() if v not in (None, "")}
        self._validate(kind, body, corrects)
        created = created_at or iso(utcnow())
        row = self.conn.execute("SELECT hash FROM journal ORDER BY seq DESC LIMIT 1").fetchone()
        prev = row[0] if row else "genesis"
        eid = "j_" + uuid.uuid4().hex[:12]
        title = title or body.get("claim") or (body.get("text") or "")[:80] or kind
        entry = {"id": eid, "created_at": created, "kind": kind, "book": book, "subject": (subject or "").upper() or None,
                 "title": title, "body": body, "corrects": corrects}
        h = hashlib.sha256((prev + _canon(entry)).encode()).hexdigest()
        self.conn.execute(
            "INSERT INTO journal (id, created_at, kind, book, subject, title, body, corrects, prev_hash, hash) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (eid, created, kind, book, entry["subject"], title, _canon(body), corrects, prev, h),
        )
        self.conn.execute("INSERT INTO journal_fts (id, title, text) VALUES (?,?,?)", (eid, title, _text_of(body)))
        self.conn.commit()
        return self.get(eid)

    @staticmethod
    def _row(r) -> dict:
        return {
            "id": r["id"], "created_at": r["created_at"], "kind": r["kind"], "book": r["book"], "subject": r["subject"],
            "title": r["title"], "body": json.loads(r["body"]), "corrects": r["corrects"], "hash": r["hash"],
        }

    def get(self, eid: str) -> dict | None:
        r = self.conn.execute("SELECT * FROM journal WHERE id=?", (eid,)).fetchone()
        return self._row(r) if r else None

    def list(self, *, book: str | None = None, kind: str | None = None, subject: str | None = None,
             as_of: str | None = None, limit: int = 200) -> list[dict]:
        q, args = "SELECT * FROM journal WHERE 1=1", []
        for col, val in (("book", book), ("kind", kind), ("subject", subject.upper() if subject else None)):
            if val:
                q += f" AND {col}=?"  # noqa: S608 (fixed column names)
                args.append(val)
        if as_of:
            q += " AND created_at<=?"
            args.append(as_of if len(as_of) > 10 else as_of + "T23:59:59Z")
        q += " ORDER BY seq DESC LIMIT ?"
        args.append(limit)
        rows = [self._row(r) for r in self.conn.execute(q, args)]
        corrected = {r["corrects"] for r in self.list_all_corrections()}
        for r in rows:
            r["corrected"] = r["id"] in corrected
        return rows

    def list_all_corrections(self) -> list[dict]:
        return [self._row(r) for r in self.conn.execute("SELECT * FROM journal WHERE kind='correction'")]

    def search(self, query: str, limit: int = 50) -> list[dict]:
        terms = [t for t in re.findall(r"[\w\-]+", query, flags=re.UNICODE) if t]
        if not terms:
            return []
        fts = " ".join(f'"{t}"*' for t in terms)
        ids = [r[0] for r in self.conn.execute("SELECT id FROM journal_fts WHERE journal_fts MATCH ? LIMIT ?", (fts, limit))]
        return [e for e in (self.get(i) for i in ids) if e]

    def verify_chain(self) -> dict:
        prev = "genesis"
        n = 0
        for r in self.conn.execute("SELECT * FROM journal ORDER BY seq"):
            e = self._row(r)
            entry = {k: e[k] for k in ("id", "created_at", "kind", "book", "subject", "title", "body", "corrects")}
            if r["prev_hash"] != prev or hashlib.sha256((prev + _canon(entry)).encode()).hexdigest() != r["hash"]:
                return {"ok": False, "broken_at": e["id"], "checked": n}
            prev = r["hash"]
            n += 1
        return {"ok": True, "checked": n}

    def reviews_for(self, thesis_id: str) -> list[dict]:
        return [e for e in self.list(kind="review", limit=10000) if e["body"].get("thesis_id") == thesis_id]

    def due_reviews(self, today: str | None = None, book: str | None = None) -> list[dict]:
        today = today or date.today().isoformat()
        out = []
        for t in self.list(kind="thesis", book=book, limit=10000):
            h = t["body"].get("horizon")
            if h and h <= today and not self.reviews_for(t["id"]):
                out.append(t)
        return out

    def patterns(self, book: str | None = None) -> dict:
        """Recurring weaknesses, counted from the owner's own reviews."""
        reasons: dict[str, int] = {}
        tags: dict[str, int] = {}
        reviews = self.list(kind="review", book=book, limit=10000)
        for r in reviews:
            reasons[r["body"].get("reason", "?")] = reasons.get(r["body"].get("reason", "?"), 0) + 1
            for t in r["body"].get("tags") or []:
                tags[t] = tags.get(t, 0) + 1
        return {"reviews": len(reviews), "reasons": reasons, "tags": dict(sorted(tags.items(), key=lambda kv: -kv[1]))}

    def age_hours(self, eid: str) -> float | None:
        e = self.get(eid)
        if not e:
            return None
        return (utcnow() - parse_iso(e["created_at"])).total_seconds() / 3600
