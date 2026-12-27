"""Paper portfolio: books, mandates, guardrails, simulated fills and book analytics.

Paper only. Nothing here talks to a broker; there is no code path that sends an order.
A paper trade is a journal-linked record that fills at the next stored close after it is
logged, with costs from the mandate.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import yaml

from .analytics import returns as R
from .journal import Journal
from .provenance import Record, Status, iso, parse_iso, utcnow
from .store import Store

DEFAULT_MANDATE = {
    "name": "Paper book",
    "starting_notional": 100000,
    "currency": "USD",
    "benchmark": "FRED:SP500",
    "limits": {
        "max_position_pct": 10,
        "max_sector_pct": 30,
        "max_drawdown_pct": 15,
        "loss_review_pct": 8,
        "cooling_off_hours": 24,
        "max_input_age_days": 5,
        "allow_short": False,
    },
    "costs": {"bps": 10, "source": "mandate default; the research engine's cost model is not connected"},
    "sectors": {},
    "countries": {},
    "who_may_change_limits": "owner",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (id TEXT PRIMARY KEY, name TEXT, created_at TEXT, starting_notional REAL, currency TEXT);
CREATE TABLE IF NOT EXISTS trades (
  id TEXT PRIMARY KEY, book TEXT, created_at TEXT, subject TEXT, side TEXT, quantity REAL,
  thesis_id TEXT, entry_rule TEXT, status TEXT, reason TEXT, fill_period TEXT, fill_price REAL,
  fill_record TEXT, cost REAL, evidence_snapshot TEXT
);
CREATE TABLE IF NOT EXISTS mandate_log (id INTEGER PRIMARY KEY AUTOINCREMENT, book TEXT, at TEXT, hash TEXT, content TEXT);
CREATE TABLE IF NOT EXISTS golive_lock (book TEXT PRIMARY KEY, locked_at TEXT, hash TEXT);
CREATE TRIGGER IF NOT EXISTS trades_no_delete BEFORE DELETE ON trades
BEGIN SELECT RAISE(ABORT, 'paper trades cannot be deleted'); END;
"""


MAX_QUANTITY = 1_000_000_000


class GuardrailError(ValueError):
    def __init__(self, rule: str, message: str):
        super().__init__(message)
        self.rule = rule


@dataclass
class Check:
    rule: str
    ok: bool
    message: str


class Books:
    def __init__(self, store: Store, journal: Journal, books_dir: Path, engine=None):
        self.store = store
        self.conn = store.conn
        self.journal = journal
        self.dir = Path(books_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.engine = engine
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---- books and mandates -------------------------------------------
    def create(self, book_id: str, mandate: dict | None = None, created_at: str | None = None) -> dict:
        if not book_id.replace("-", "").isalnum():
            raise ValueError("book id: letters, digits and dashes only")
        if self.conn.execute("SELECT 1 FROM books WHERE id=?", (book_id,)).fetchone():
            raise ValueError("book exists")
        m = json.loads(json.dumps(DEFAULT_MANDATE))
        for k, v in (mandate or {}).items():
            if isinstance(v, dict) and isinstance(m.get(k), dict):
                m[k].update(v)
            else:
                m[k] = v
        d = self.dir / book_id
        d.mkdir(parents=True, exist_ok=True)
        (d / "mandate.yaml").write_text(yaml.safe_dump(m, sort_keys=False, allow_unicode=True))
        self.conn.execute(
            "INSERT INTO books VALUES (?,?,?,?,?)", (book_id, m["name"], created_at or iso(utcnow()), float(m["starting_notional"]), m["currency"])
        )
        self.conn.commit()
        self.mandate(book_id)  # logs the first version
        return self.get(book_id)

    def get(self, book_id: str) -> dict | None:
        r = self.conn.execute("SELECT * FROM books WHERE id=?", (book_id,)).fetchone()
        return dict(r) if r else None

    def list(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM books ORDER BY created_at")]

    def mandate(self, book_id: str) -> dict:
        """Read the mandate file. Every change is logged with its date and hash."""
        path = self.dir / book_id / "mandate.yaml"
        text = path.read_text()
        h = hashlib.sha256(text.encode()).hexdigest()
        last = self.conn.execute("SELECT hash FROM mandate_log WHERE book=? ORDER BY id DESC LIMIT 1", (book_id,)).fetchone()
        if not last or last[0] != h:
            self.conn.execute("INSERT INTO mandate_log (book, at, hash, content) VALUES (?,?,?,?)", (book_id, iso(utcnow()), h, text))
            self.conn.commit()
        m = yaml.safe_load(text) or {}
        book = self.get(book_id)
        if book and float(m.get("starting_notional", book["starting_notional"])) != book["starting_notional"]:
            # the starting notional is fixed when the book is created: no top-ups
            m["starting_notional"] = book["starting_notional"]
            m["_notice"] = "starting_notional in the file was changed; the book keeps its original notional (no top-ups)"
        return m

    def mandate_history(self, book_id: str) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT id, at, hash FROM mandate_log WHERE book=? ORDER BY id", (book_id,))]

    # ---- go-live criteria ---------------------------------------------
    def golive_path(self, book_id: str) -> Path:
        return self.dir / book_id / "go-live.md"

    def golive(self, book_id: str) -> dict:
        p = self.golive_path(book_id)
        text = p.read_text() if p.exists() else ""
        lock = self.conn.execute("SELECT * FROM golive_lock WHERE book=?", (book_id,)).fetchone()
        h = hashlib.sha256(text.encode()).hexdigest()
        return {
            "text": text,
            "locked": bool(lock),
            "locked_at": lock["locked_at"] if lock else None,
            "intact": (not lock) or lock["hash"] == h,
        }

    def write_golive(self, book_id: str, text: str, written: date | None = None) -> dict:
        if self.conn.execute("SELECT 1 FROM golive_lock WHERE book=?", (book_id,)).fetchone():
            raise GuardrailError("golive_locked", "The go-live criteria were locked when paper trading began and cannot be edited.")
        if not text.strip():
            raise ValueError("empty criteria")
        dated = text if text.lstrip().startswith("Written ") else f"Written {(written or date.today()).isoformat()}\n\n{text.strip()}\n"
        self.golive_path(book_id).write_text(dated)
        return self.golive(book_id)

    def _lock_golive(self, book_id: str, now=None) -> None:
        p = self.golive_path(book_id)
        text = p.read_text() if p.exists() else ""
        h = hashlib.sha256(text.encode()).hexdigest()
        self.conn.execute("INSERT OR IGNORE INTO golive_lock VALUES (?,?,?)", (book_id, iso(now or utcnow()), h))

    # ---- trades -------------------------------------------------------
    def trades(self, book_id: str) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM trades WHERE book=? ORDER BY created_at", (book_id,))]

    def holdings(self, book_id: str) -> dict[str, float]:
        q: dict[str, float] = {}
        for t in self.trades(book_id):
            if t["status"] != "filled":
                continue
            sign = 1 if t["side"] == "buy" else -1
            q[t["subject"]] = q.get(t["subject"], 0.0) + sign * t["quantity"]
        return {k: v for k, v in q.items() if abs(v) > 1e-12}

    def _price(self, subject: str, as_of: str | None = None) -> Record | None:
        return self.store.latest(subject, "close", as_of=as_of)

    def checks(self, book_id: str, subject: str, side: str, quantity: float, thesis_id: str | None, now=None) -> list[Check]:
        """Every guardrail, evaluated without changing anything."""
        now = now or utcnow()
        m = self.mandate(book_id)
        lim = m["limits"]
        out: list[Check] = []
        subject = subject.upper()
        if side not in ("buy", "sell"):
            out.append(Check("side", False, "Side must be buy or sell."))
            return out
        if not (isinstance(quantity, (int, float)) and math.isfinite(quantity) and 0 < quantity <= MAX_QUANTITY):
            out.append(Check("quantity", False, f"Quantity must be a positive number up to {MAX_QUANTITY:,.0f}."))
            return out
        thesis = self.journal.get(thesis_id) if thesis_id else None
        if side == "buy":
            if not thesis or thesis["kind"] != "thesis":
                out.append(Check("thesis", False, "A paper buy must link to a written thesis."))
            else:
                age = (now - parse_iso(thesis["created_at"])).total_seconds() / 3600
                need = float(lim.get("cooling_off_hours", 0))
                out.append(Check("cooling_off", age >= need,
                                 f"Thesis is {age:.0f} h old; the mandate asks for {need:.0f} h between idea and trade." if age < need
                                 else f"Cooling-off met ({age:.0f} h ≥ {need:.0f} h)."))
        held = self.holdings(book_id).get(subject, 0.0)
        if side == "sell" and quantity > held + 1e-9 and not lim.get("allow_short"):
            out.append(Check("no_short", False, f"Selling {quantity:g} but the book holds {held:g}. Short selling is off in this mandate."))
        as_of = iso(now)
        px = self.store.latest(subject, "close", as_of=as_of)
        if px is None:
            out.append(Check("input_fresh", False, f"No stored close for {subject}. Fetch prices first."))
            return out
        if px.status == Status.SUSPECT:
            out.append(Check("input_fresh", False, f"The latest close for {subject} is marked suspect: {px.note}."))
        else:
            age_days = (now.date() - date.fromisoformat(px.period)).days
            max_age = int(lim.get("max_input_age_days", 5))
            out.append(Check("input_fresh", age_days <= max_age,
                             f"Latest close is {age_days} days old (limit {max_age})." if age_days > max_age else f"Latest close {px.period}."))
        val = self.valuation(book_id, as_of=now.date().isoformat())
        equity = val["equity"]
        if side == "buy":
            pos_after = (held + quantity) * px.value
            pct = 100 * pos_after / equity if equity > 0 else float("inf")
            cap = float(lim.get("max_position_pct", 100))
            out.append(Check("max_position", pct <= cap + 1e-9, f"Position would be {pct:.1f}% of the book (limit {cap:g}%)."))
            sector = (m.get("sectors") or {}).get(subject, "Unclassified")
            sector_now = sum(p["value"] for p in val["positions"] if p["sector"] == sector)
            spct = 100 * (sector_now + quantity * px.value) / equity if equity > 0 else float("inf")
            scap = float(lim.get("max_sector_pct", 100))
            out.append(Check("max_sector", spct <= scap + 1e-9, f"{sector} would be {spct:.1f}% of the book (limit {scap:g}%)."))
            cost = quantity * px.value * (1 + float(m["costs"]["bps"]) / 1e4)
            out.append(Check("cash", cost <= val["cash"] + 1e-9, f"Needs about {cost:,.0f}; cash is {val['cash']:,.0f}."))
            dd = val["drawdown"]
            ddcap = float(lim.get("max_drawdown_pct", 100))
            if dd is not None and -100 * dd > ddcap:
                breach = val["drawdown_since"] or iso(now)
                reviewed = any(e["created_at"] >= breach for e in self.journal.list(kind="review", book=book_id, limit=1000))
                out.append(Check("drawdown_pause", reviewed,
                                 f"The book is {-100 * dd:.1f}% below its peak (limit {ddcap:g}%). Write a review before new trades." if not reviewed
                                 else "Drawdown limit passed; a review was written."))
            loss_cap = float(lim.get("loss_review_pct", 100))
            for p in val["positions"]:
                if p["return"] is not None and -100 * p["return"] > loss_cap:
                    reviewed = any(e["subject"] == p["subject"] for e in self.journal.list(kind="review", book=book_id, limit=1000))
                    out.append(Check("loss_review", reviewed,
                                     f"{p['subject']} is down {-100 * p['return']:.1f}% (review limit {loss_cap:g}%). Write a review of it first." if not reviewed
                                     else f"{p['subject']} loss reviewed."))
        return out

    def log_trade(self, book_id: str, subject: str, side: str, quantity: float, thesis_id: str | None = None, now=None) -> dict:
        if not self.get(book_id):
            raise ValueError("unknown book")
        checks = self.checks(book_id, subject, side, quantity, thesis_id, now=now)
        failed = [c for c in checks if not c.ok]
        if failed:
            raise GuardrailError(failed[0].rule, " ".join(c.message for c in failed))
        snapshot = None
        if self.engine is not None:
            try:
                snapshot = self.engine.snapshot_for(subject)
            except Exception:  # the engine is optional
                snapshot = None
        tid = "t_" + uuid.uuid4().hex[:12]
        created = iso(now or utcnow())
        self.conn.execute(
            "INSERT INTO trades (id, book, created_at, subject, side, quantity, thesis_id, entry_rule, status, reason, evidence_snapshot) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (tid, book_id, created, subject.upper(), side, float(quantity), thesis_id, "next close", "pending", None, snapshot),
        )
        self._lock_golive(book_id, now)
        self.conn.commit()
        self.process_fills(book_id)
        return dict(self.conn.execute("SELECT * FROM trades WHERE id=?", (tid,)).fetchone())

    def process_fills(self, book_id: str) -> int:
        """Fill pending trades at the first stored close on a day after the trade was logged."""
        m = self.mandate(book_id)
        bps = float(m["costs"]["bps"])
        n = 0
        for t in self.trades(book_id):
            if t["status"] != "pending":
                continue
            logged_day = t["created_at"][:10]
            closes = [r for r in self.store.series(t["subject"], "close") if r.period > logged_day and r.value is not None and r.status != Status.SUSPECT]
            if not closes:
                continue
            c = closes[0]
            cost = abs(t["quantity"] * c.value) * bps / 1e4
            # status and fill details are written once, when the fill happens
            self.conn.execute(
                "UPDATE trades SET status='filled', fill_period=?, fill_price=?, fill_record=?, cost=? WHERE id=? AND status='pending'",
                (c.period, c.value, c.id, cost, t["id"]),
            )
            n += 1
        self.conn.commit()
        return n

    # ---- valuation and analytics --------------------------------------
    def valuation(self, book_id: str, as_of: str | None = None) -> dict:
        book = self.get(book_id)
        m = self.mandate(book_id)
        cash = book["starting_notional"]
        qty: dict[str, float] = {}
        cost_basis: dict[str, float] = {}
        costs_paid = 0.0
        for t in self.trades(book_id):
            if t["status"] != "filled" or (as_of and t["fill_period"] > as_of):
                continue
            notional = t["quantity"] * t["fill_price"]
            costs_paid += t["cost"]
            if t["side"] == "buy":
                cash -= notional + t["cost"]
                qty[t["subject"]] = qty.get(t["subject"], 0) + t["quantity"]
                cost_basis[t["subject"]] = cost_basis.get(t["subject"], 0) + notional
            else:
                cash += notional - t["cost"]
                held = qty.get(t["subject"], 0)
                if held > 0:
                    cost_basis[t["subject"]] *= max(held - t["quantity"], 0) / held
                qty[t["subject"]] = held - t["quantity"]
        positions = []
        for s, q in qty.items():
            if abs(q) < 1e-12:
                continue
            px = self.store.latest(s, "close", as_of=(as_of + "T23:59:59Z") if as_of else None)
            value = q * px.value if px else None
            basis = cost_basis.get(s, 0)
            positions.append({
                "subject": s, "quantity": q, "price": px.value if px else None, "price_record": px.id if px else None,
                "price_status": str(px.status) if px else "missing", "value": value or 0.0, "cost_basis": basis,
                "return": (value / basis - 1) if (value is not None and basis) else None,
                "sector": (m.get("sectors") or {}).get(s, "Unclassified"),
                "country": (m.get("countries") or {}).get(s, "Unclassified"),
                "currency": m.get("currency", "USD"),
            })
        equity = cash + sum(p["value"] for p in positions)
        for p in positions:
            p["weight"] = p["value"] / equity if equity else None
        curve = self.equity_curve(book_id)
        dd = None
        since = None
        if curve:
            vals = [v for _, v in curve]
            peak = max(vals)
            dd = vals[-1] / peak - 1 if peak else None
            peak_i = vals.index(peak)
            since = curve[peak_i][0] + "T23:59:59Z" if dd and dd < 0 else None
        return {"book": book_id, "cash": cash, "equity": equity, "positions": positions, "costs_paid": costs_paid,
                "starting_notional": book["starting_notional"], "drawdown": dd, "drawdown_since": since, "as_of": as_of}

    def equity_curve(self, book_id: str) -> list[tuple[str, float]]:
        """Daily book value from the first fill, from stored closes only (no gaps filled:
        a day without a close for every holding is skipped)."""
        book = self.get(book_id)
        filled = [t for t in self.trades(book_id) if t["status"] == "filled"]
        if not filled:
            return []
        subjects = sorted({t["subject"] for t in filled})
        closes = {s: {r.period: r.value for r in self.store.series(s, "close") if r.value is not None and r.status != Status.SUSPECT} for s in subjects}
        start = min(t["fill_period"] for t in filled)
        days = sorted({d for s in subjects for d in closes[s] if d >= start})
        out = []
        for d in days:
            cash = book["starting_notional"]
            q: dict[str, float] = {}
            for t in filled:
                if t["fill_period"] > d:
                    continue
                n = t["quantity"] * t["fill_price"]
                if t["side"] == "buy":
                    cash -= n + t["cost"]
                    q[t["subject"]] = q.get(t["subject"], 0) + t["quantity"]
                else:
                    cash += n - t["cost"]
                    q[t["subject"]] = q.get(t["subject"], 0) - t["quantity"]
            if any(abs(v) > 1e-12 and d not in closes[s] for s, v in q.items()):
                continue
            out.append((d, cash + sum(v * closes[s][d] for s, v in q.items() if abs(v) > 1e-12)))
        return out

    def analytics(self, book_id: str) -> dict:
        m = self.mandate(book_id)
        curve = self.equity_curve(book_id)
        val = self.valuation(book_id)
        res: dict = {"book": book_id, "observations": len(curve), "formulas": {}}
        if len(curve) < 2:
            res["message"] = "Not enough history yet: the book needs filled trades and at least two stored closes."
            return res
        dates = [d for d, _ in curve]
        values = [v for _, v in curve]
        rets = R.simple_returns(values)
        res["window"] = {"start": dates[0], "end": dates[-1]}
        res["twr"] = R.total_return(values)
        res["volatility"] = R.volatility(rets) if len(rets) > 1 else None
        res["downside_deviation"] = R.downside_deviation(rets)
        dd = R.max_drawdown(values, dates)
        res["max_drawdown"] = {"depth": dd.depth, "peak": dd.peak, "trough": dd.trough, "recovery": dd.recovery}
        res["warning"] = R.sample_warning(len(rets))
        bench_id = m.get("benchmark")
        bench = {r.period: r.value for r in self.store.series(bench_id, "value") if r.value is not None} if bench_id else {}
        if not bench and bench_id:
            bench = {r.period: r.value for r in self.store.series(bench_id, "close") if r.value is not None}
        common = [d for d in dates if d in bench]
        if len(common) >= 2:
            bvals = [bench[d] for d in common]
            bv = {d: v for d, v in curve}
            pvals = [bv[d] for d in common]
            br, pr = R.simple_returns(bvals), R.simple_returns(pvals)
            b = R.beta(pr, br) if len(br) > 2 else float("nan")
            bt = R.total_return(bvals)
            pt = R.total_return(pvals)
            costs = val["costs_paid"] / val["starting_notional"]
            res["benchmark"] = {"id": bench_id, "return": bt, "observations": len(common),
                                "note": "Benchmark with the same cash flows: the whole starting notional held from the first fill."}
            res["beta"] = None if b != b else b
            if b == b:
                market = b * bt
                res["attribution"] = {"market": market, "picks": pt + costs - market, "costs": -costs,
                                      "note": "market = beta x benchmark return; picks = book return before costs - market; small samples make this rough."}
            bdd = R.max_drawdown(bvals, common)
            res["stress"] = [{"case": f"Benchmark's worst drawdown in the window ({bdd.depth:.1%}) times beta", "loss": (b if b == b else 1.0) * bdd.depth}]
        subjects = [p["subject"] for p in val["positions"]]
        if len(subjects) >= 2:
            series = {s: {r.period: r.value for r in self.store.series(s, "close") if r.value is not None and r.status != Status.SUSPECT} for s in subjects}
            common_d = sorted(set.intersection(*(set(v) for v in series.values())))[-252:]
            rets_by = [R.simple_returns([series[s][d] for d in common_d]) for s in subjects]
            if len(common_d) > 2:
                res["correlation"] = {"subjects": subjects, "matrix": [[R.correlation(a, b) for b in rets_by] for a in rets_by], "observations": len(common_d) - 1}
                cov = R.cov_matrix(rets_by)
                w = [p["weight"] or 0 for p in val["positions"]]
                res["risk_contribution"] = dict(zip(subjects, R.risk_contributions(w, cov), strict=True))
        exp: dict[str, dict[str, float]] = {"sector": {}, "country": {}, "currency": {}}
        for p in val["positions"]:
            for k in exp:
                exp[k][p[k]] = exp[k].get(p[k], 0) + (p["weight"] or 0)
        exp["currency"]["cash " + m.get("currency", "USD")] = val["cash"] / val["equity"] if val["equity"] else 0
        res["exposure"] = exp
        res["formulas"] = {k: R.FORMULAS[k] for k in ("twr@1", "volatility@1", "downside@1", "max_drawdown@1", "beta@1", "correlation@1", "risk_contribution@1")}
        return res

    def ensure_default(self) -> None:
        if not self.get("personal"):
            self.create("personal", {"name": "Personal paper book"})
        if not self.get("test"):
            self.create("test", {"name": "Test book", "limits": {"cooling_off_hours": 0}})


def days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def next_business_day(d: date) -> date:
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d
