"""Local store: raw responses (never edited) and provenance records in SQLite."""

from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
import threading
from collections.abc import Iterable
from pathlib import Path

from .provenance import Record, Status, iso, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw (
  hash TEXT PRIMARY KEY, provider TEXT, request TEXT, retrieved_at TEXT, path TEXT, size INTEGER
);
CREATE TABLE IF NOT EXISTS records (
  id TEXT PRIMARY KEY, subject TEXT, field TEXT, period TEXT, value REAL, unit TEXT,
  provider TEXT, connector TEXT, request TEXT, retrieved_at TEXT, known_at TEXT, status TEXT,
  raw_ref TEXT, note TEXT, formula TEXT, inputs TEXT, confirmed_at TEXT
);
CREATE INDEX IF NOT EXISTS rec_key ON records(subject, field, provider, period);
CREATE TABLE IF NOT EXISTS fetch_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT, subject TEXT, at TEXT, ok INTEGER,
  error TEXT, raw_ref TEXT, n_records INTEGER
);
CREATE INDEX IF NOT EXISTS fetch_key ON fetch_log(provider, at);
CREATE TABLE IF NOT EXISTS health (
  provider TEXT PRIMARY KEY, quarantined INTEGER, reason TEXT, since TEXT
);
CREATE TABLE IF NOT EXISTS errors (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, place TEXT, message TEXT
);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
"""

_COLS = (
    "id subject field period value unit provider connector request retrieved_at known_at status "
    "raw_ref note formula inputs confirmed_at"
).split()


def as_of_bound(as_of: str | None) -> str | None:
    """'2026-12-01' means 'as the terminal knew it at the end of that day (UTC)'."""
    if not as_of:
        return None
    if len(as_of) == 10:
        return as_of + "T23:59:59Z"
    return as_of


class _Rows:
    """Rows fetched while holding the lock, so no cursor is shared between threads."""

    def __init__(self, cur: sqlite3.Cursor):
        self._rows = cur.fetchall() if cur.description else []
        self.lastrowid = cur.lastrowid
        self.rowcount = cur.rowcount

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def __iter__(self):
        return iter(self._rows)


class LockedConn:
    """One SQLite connection shared by the API's worker threads, one statement at a time."""

    def __init__(self, conn: sqlite3.Connection, lock: threading.RLock):
        self._c = conn
        self._lock = lock

    def execute(self, sql: str, params=()) -> _Rows:
        with self._lock:
            return _Rows(self._c.execute(sql, params))

    def executescript(self, sql: str) -> None:
        with self._lock:
            self._c.executescript(sql)

    def commit(self) -> None:
        with self._lock:
            self._c.commit()

    def close(self) -> None:
        with self._lock:
            self._c.close()


class Store:
    def __init__(self, db_path: Path, raw_dir: Path):
        self.db_path = Path(db_path)
        self.raw_dir = Path(raw_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        raw = sqlite3.connect(str(self.db_path), check_same_thread=False)
        raw.row_factory = sqlite3.Row
        self.conn = LockedConn(raw, self._lock)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---- raw responses -------------------------------------------------
    def put_raw(self, provider: str, request: str, body: bytes) -> str:
        h = hashlib.sha256(body).hexdigest()
        with self._lock:
            row = self.conn.execute("SELECT hash FROM raw WHERE hash=?", (h,)).fetchone()
            if row:
                return h
            d = self.raw_dir / provider
            d.mkdir(parents=True, exist_ok=True)
            path = d / f"{h}.gz"
            if not path.exists():  # raw files are written once and never edited
                with gzip.open(path, "wb") as f:
                    f.write(body)
            self.conn.execute(
                "INSERT INTO raw VALUES (?,?,?,?,?,?)",
                (h, provider, request, iso(utcnow()), str(path.relative_to(self.raw_dir)), len(body)),
            )
            self.conn.commit()
        return h

    def get_raw(self, h: str) -> bytes | None:
        row = self.conn.execute("SELECT path FROM raw WHERE hash=?", (h,)).fetchone()
        if not row:
            return None
        with gzip.open(self.raw_dir / row["path"], "rb") as f:
            return f.read()

    def raw_info(self, h: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM raw WHERE hash=?", (h,)).fetchone()
        return dict(row) if row else None

    # ---- records -------------------------------------------------------
    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> Record:
        d = {k: row[k] for k in _COLS}
        d["inputs"] = tuple(json.loads(d["inputs"] or "[]"))
        d["status"] = Status(d["status"])
        return Record(**d)

    def _insert(self, r: Record) -> None:
        d = r.to_dict()
        d["inputs"] = json.dumps(d["inputs"])
        self.conn.execute(
            f"INSERT OR IGNORE INTO records ({','.join(_COLS)}) VALUES ({','.join('?' * len(_COLS))})",  # noqa: S608 (constant column list)
            tuple(d[c] for c in _COLS),
        )

    def add_records(self, records: Iterable[Record]) -> dict:
        """Append records. Same value again: only the confirmation time moves. Different value
        for the same subject, field, period and provider: a new record marked restated."""
        added = confirmed = restated = 0
        with self._lock:
            for r in records:
                prev = self.conn.execute(
                    "SELECT * FROM records WHERE subject=? AND field=? AND provider=? AND period=? "
                    "ORDER BY known_at DESC, retrieved_at DESC LIMIT 1",
                    (r.subject, r.field, r.provider, r.period),
                ).fetchone()
                if prev is None:
                    self._insert(r)
                    added += 1
                    continue
                same = (prev["value"] is None and r.value is None) or (
                    prev["value"] is not None and r.value is not None and abs(prev["value"] - r.value) <= 1e-12 * max(1.0, abs(r.value))
                )
                if same and prev["status"] == str(r.status):
                    self.conn.execute(
                        "UPDATE records SET confirmed_at=? WHERE id=?", (r.retrieved_at, prev["id"])
                    )
                    confirmed += 1
                elif same:
                    # e.g. a value that was suspect is now judged fresh: keep both as records
                    self._insert(r)
                    added += 1
                else:
                    status = r.status if r.status in (Status.SUSPECT, Status.SAMPLE, Status.ESTIMATED) else Status.RESTATED
                    note = f"differs from {prev['id']} ({prev['value']})" + (f"; {r.note}" if r.note else "")
                    self._insert(r.with_status(status, note))
                    restated += 1
            self.conn.commit()
        return {"added": added, "confirmed": confirmed, "restated": restated}

    def get(self, record_id: str) -> Record | None:
        row = self.conn.execute("SELECT * FROM records WHERE id=?", (record_id,)).fetchone()
        return self._row_to_record(row) if row else None

    def series(
        self,
        subject: str,
        field: str = "value",
        provider: str | None = None,
        start: str | None = None,
        end: str | None = None,
        as_of: str | None = None,
    ) -> list[Record]:
        """One record per period: the latest version the terminal knew at ``as_of``."""
        q = "SELECT * FROM records WHERE subject=? AND field=?"
        args: list = [subject, field]
        if provider:
            q += " AND provider=?"
            args.append(provider)
        if start:
            q += " AND period>=?"
            args.append(start)
        if end:
            q += " AND period<=?"
            args.append(end)
        bound = as_of_bound(as_of)
        if bound:
            # known_at is when the fact became public (a filing date) or, for feeds without
            # one, when this machine retrieved it. Either way: what could be known then.
            q += " AND known_at<=?"
            args.append(bound)
        q += " ORDER BY period ASC, known_at DESC, retrieved_at DESC"
        out: dict[tuple[str, str], Record] = {}
        for row in self.conn.execute(q, args):
            key = (row["provider"], row["period"])
            if key not in out:
                out[key] = self._row_to_record(row)
        return sorted(out.values(), key=lambda r: (r.period, r.provider))

    def latest(self, subject: str, field: str = "value", provider: str | None = None, as_of: str | None = None) -> Record | None:
        recs = [r for r in self.series(subject, field, provider, as_of=as_of) if r.value is not None]
        return recs[-1] if recs else None

    def versions(self, subject: str, field: str, period: str) -> list[Record]:
        rows = self.conn.execute(
            "SELECT * FROM records WHERE subject=? AND field=? AND period=? ORDER BY provider, known_at",
            (subject, field, period),
        )
        return [self._row_to_record(r) for r in rows]

    def providers_for(self, subject: str, field: str = "value") -> list[str]:
        rows = self.conn.execute(
            "SELECT DISTINCT provider FROM records WHERE subject=? AND field=?", (subject, field)
        )
        return [r[0] for r in rows]

    def fields_for(self, subject: str, provider: str | None = None) -> list[str]:
        q, args = "SELECT DISTINCT field FROM records WHERE subject=?", [subject]
        if provider:
            q += " AND provider=?"
            args.append(provider)
        return [r[0] for r in self.conn.execute(q, args)]

    def subjects(self, prefix: str = "") -> list[str]:
        rows = self.conn.execute("SELECT DISTINCT subject FROM records WHERE subject LIKE ?", (prefix + "%",))
        return sorted(r[0] for r in rows)

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]

    # ---- fetch log, health, errors ------------------------------------
    def log_fetch(self, provider: str, subject: str, ok: bool, error: str | None = None, raw_ref: str | None = None, n: int = 0) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO fetch_log (provider, subject, at, ok, error, raw_ref, n_records) VALUES (?,?,?,?,?,?,?)",
                (provider, subject, iso(utcnow()), int(ok), error, raw_ref, n),
            )
            self.conn.commit()

    def fetches_since(self, provider: str, since_iso: str) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) FROM fetch_log WHERE provider=? AND at>=?", (provider, since_iso)
        ).fetchone()[0]

    def last_fetch(self, provider: str, subject: str | None = None) -> dict | None:
        q, args = "SELECT * FROM fetch_log WHERE provider=?", [provider]
        if subject:
            q += " AND subject=?"
            args.append(subject)
        row = self.conn.execute(q + " ORDER BY id DESC LIMIT 1", args).fetchone()
        return dict(row) if row else None

    def recent_fetches(self, limit: int = 50) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM fetch_log ORDER BY id DESC LIMIT ?", (limit,))]

    def quarantine(self, provider: str, reason: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO health VALUES (?,?,?,?)", (provider, 1, reason, iso(utcnow()))
            )
            self.conn.commit()

    def release(self, provider: str) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM health WHERE provider=?", (provider,))
            self.conn.commit()

    def quarantined(self) -> dict[str, dict]:
        return {r["provider"]: dict(r) for r in self.conn.execute("SELECT * FROM health WHERE quarantined=1")}

    def log_error(self, place: str, message: str) -> None:
        with self._lock:
            self.conn.execute("INSERT INTO errors (at, place, message) VALUES (?,?,?)", (iso(utcnow()), place, message[:2000]))
            self.conn.commit()

    def errors(self, limit: int = 100) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM errors ORDER BY id DESC LIMIT ?", (limit,))]

    # ---- small key-value settings --------------------------------------
    def kv_get(self, key: str, default=None):
        row = self.conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def kv_set(self, key: str, value) -> None:
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, json.dumps(value)))
            self.conn.commit()

    # ---- deletion required by a provider's terms -------------------------
    def purge_provider(self, provider: str) -> dict:
        """Delete every record and raw response from one provider (for example when a
        licence ends and its terms require deletion). This is the only delete path."""
        with self._lock:
            n_rec = self.conn.execute("SELECT COUNT(*) FROM records WHERE provider=?", (provider,)).fetchone()[0]
            paths = [r[0] for r in self.conn.execute("SELECT path FROM raw WHERE provider=?", (provider,))]
            self.conn.execute("DELETE FROM records WHERE provider=?", (provider,))
            self.conn.execute("DELETE FROM raw WHERE provider=?", (provider,))
            self.conn.commit()
        for p in paths:
            (self.raw_dir / p).unlink(missing_ok=True)
        return {"records": n_rec, "raw": len(paths)}
