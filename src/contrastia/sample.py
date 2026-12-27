"""The sample workspace: invented companies, prices, macro series, journal entries and paper
trades, so a fresh install has something to explore offline.

Nothing here describes a real company or market. Tickers end in ".S", names say "(invented)",
and every record has provider "sample" and status "sample".
"""

from __future__ import annotations

import math
import random
from datetime import UTC, date, datetime, timedelta

from .provenance import Record, Status

END = date(2026, 12, 24)
START = END - timedelta(days=730)
RETRIEVED = "2026-12-24T22:00:00Z"
CONNECTOR = "contrastia sample generator v1"

COMPANIES = {
    "ALDR.S": {"name": "Alder Robotics (invented)", "sector": "Technology", "country": "United States", "price": 84.0, "mu": 0.18, "vol": 0.34, "rev": 4200e6, "margin": 0.17, "shares": 310e6},
    "BRCK.S": {"name": "Brookline Cement (invented)", "sector": "Materials", "country": "United States", "price": 41.0, "mu": 0.06, "vol": 0.22, "rev": 2600e6, "margin": 0.14, "shares": 150e6},
    "CEDR.S": {"name": "Cedar Health (invented)", "sector": "Health Care", "country": "United States", "price": 132.0, "mu": 0.09, "vol": 0.20, "rev": 9100e6, "margin": 0.12, "shares": 220e6},
    "DUNE.S": {"name": "Dune Energy (invented)", "sector": "Energy", "country": "United States", "price": 57.0, "mu": 0.04, "vol": 0.29, "rev": 7300e6, "margin": 0.10, "shares": 400e6},
    "CEIB.S": {"name": "Río Ceibo Energía (invented)", "sector": "Energy", "country": "Argentina", "price": 23.0, "mu": 0.22, "vol": 0.48, "rev": 3100e6, "margin": 0.15, "shares": 390e6},
}

MACRO = {
    "SAMPLE:US_INDEX": ("US stock index (invented)", "Index", 5200.0, 0.10, 0.16, "level"),
    "SAMPLE:TECH_INDEX": ("US tech index (invented)", "Index", 16800.0, 0.14, 0.22, "level"),
    "SAMPLE:UST2Y": ("2-year yield (invented)", "Percent", 4.1, 0.0, 0.35, "rate"),
    "SAMPLE:UST10Y": ("10-year yield (invented)", "Percent", 4.4, 0.0, 0.25, "rate"),
    "SAMPLE:VOL": ("Volatility index (invented)", "Index", 16.0, 0.0, 0.9, "rate"),
    "SAMPLE:USD": ("Dollar index (invented)", "Index", 121.0, 0.0, 0.06, "level"),
    "SAMPLE:OIL": ("Crude oil (invented)", "USD per barrel", 74.0, 0.0, 0.30, "level"),
}


def business_days(start: date, end: date) -> list[str]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _rec(subject, field, period, value, unit, note=None, provider="sample", known_at=None, status=Status.SAMPLE):
    return Record(subject, field, period, value, unit, provider, CONNECTOR, "generated: seed 20261224", RETRIEVED,
                  known_at or (period + "T21:00:00Z" if len(period) == 10 else RETRIEVED), status, None, note)


def _walk(rng, n, start, mu, vol, mode):
    v, out = start, []
    dt = 1 / 252
    for _ in range(n):
        if mode == "rate":
            v = max(0.05, v + vol * math.sqrt(dt) * rng.gauss(0, 1) * 1.0)
        else:
            v = v * math.exp((mu - 0.5 * vol * vol) * dt + vol * math.sqrt(dt) * rng.gauss(0, 1))
        out.append(v)
    return out


def generate() -> list[Record]:
    rng = random.Random(20261224)
    days = business_days(START, END)
    recs: list[Record] = []
    for subj, (title, unit, start, mu, vol, mode) in MACRO.items():
        for d, v in zip(days, _walk(rng, len(days), start, mu, vol, mode), strict=True):
            recs.append(_rec(subj, "value", d, round(v, 2 if mode == "level" else 3), unit, title))
    for t, c in COMPANIES.items():
        closes = _walk(rng, len(days), c["price"] * 0.8, c["mu"], c["vol"], "level")
        for i, (d, px) in enumerate(zip(days, closes, strict=True)):
            if t == "BRCK.S" and d == "2026-11-13":
                recs.append(_rec(t, "close", d, None, "USD", "the sample provider skipped this day; shown as a gap", status=Status.MISSING))
                continue
            o = px * (1 + rng.gauss(0, 0.004))
            hi, lo = max(o, px) * (1 + abs(rng.gauss(0, 0.006))), min(o, px) * (1 - abs(rng.gauss(0, 0.006)))
            close = px * 10 if (t == "CEDR.S" and d == "2026-10-07") else px
            note = "a tenfold jump from the previous close; held back as suspect" if close != px else None
            st = Status.SUSPECT if close != px else Status.SAMPLE
            for f, v in (("open", o), ("high", hi), ("low", lo), ("close", close)):
                recs.append(_rec(t, f, d, round(v, 2), "USD", note if f == "close" else None, status=st if f == "close" else Status.SAMPLE))
            recs.append(_rec(t, "volume", d, float(int(abs(rng.gauss(2.5e6, 7e5)))), "shares"))
            if t == "ALDR.S" and i >= len(days) - 3:
                recs.append(_rec(t, "close", d, round(px * 1.006, 2), "USD", "second invented source, for showing disagreement", provider="sample2"))
        recs += _fundamentals(rng, t, c)
    recs += _argentina(rng, days)
    recs += _gold()
    return recs


GOLD_META = {"title": "Gold, monthly average (invented)", "units": "USD per troy ounce", "sample": True}


def _gold() -> list[Record]:
    """Invented monthly gold averages, on their own seed so the other sample series stay as they were."""
    rng = random.Random(20261227)
    months = sorted({d[:7] for d in business_days(START, END)})[:-1]
    out, v = [], 2300.0
    for m in months:
        v *= math.exp(0.006 + 0.04 * rng.gauss(0, 1))
        out.append(_rec("SAMPLE:GOLD", "value", m, round(v, 2), "USD per troy ounce", "Gold monthly average (invented)",
                        known_at=m + "-28T21:00:00Z"))
    return out


def _fundamentals(rng, t, c) -> list[Record]:
    out = []
    rev = c["rev"] * 0.7
    for fy in range(2021, 2026):
        rev *= 1 + rng.uniform(0.02, 0.16)
        end = f"{fy}-12-31"
        filed = f"{fy + 1}-02-{rng.randint(10, 27):02d}T00:00:00Z"
        margin = c["margin"] * rng.uniform(0.85, 1.12)
        op = rev * margin
        ni = op * 0.74
        dep = rev * 0.04
        capex = rev * rng.uniform(0.04, 0.08)
        ocf = ni + dep + rev * rng.uniform(-0.01, 0.02)
        shares = c["shares"] * (1 - 0.01 * (fy - 2021))
        vals = {
            "revenue:12m": rev, "gross_profit:12m": rev * (margin + 0.25), "operating_income:12m": op, "net_income:12m": ni,
            "operating_cash_flow:12m": ocf, "capex:12m": capex, "depreciation:12m": dep, "eps_diluted:12m": ni / shares,
            "total_assets": rev * 1.4, "total_liabilities": rev * 0.8, "equity": rev * 0.6, "cash": rev * 0.12,
            "long_term_debt": rev * 0.35, "shares_outstanding": shares, "diluted_shares:12m": shares * 1.01,
        }
        if t == "CEIB.S":
            vals.pop("gross_profit:12m")  # the invented filer reports no gross profit: a gap, not a zero
        for f, v in vals.items():
            unit = "shares" if "shares" in f else ("USD per share" if f.startswith("eps") else "USD")
            out.append(_rec(t, f, end, round(v, 4 if f.startswith("eps") else 0), unit, f"invented 10-K for FY{fy}", known_at=filed))
        if t == "ALDR.S" and fy == 2024:
            out.append(_rec(t, "revenue:12m", end, round(rev * 0.97, 0), "USD", "invented 10-K/A restating FY2024 revenue down 3%",
                            known_at="2025-06-18T00:00:00Z", status=Status.RESTATED))
    q_rev = rev / 4
    for i, (end, filed) in enumerate([("2025-03-31", "2025-05-02"), ("2025-06-30", "2025-08-01"), ("2025-09-30", "2025-10-31"),
                                       ("2025-12-31", "2026-02-20"), ("2026-03-31", "2026-05-01"), ("2026-06-30", "2026-07-31"),
                                       ("2026-09-30", "2026-10-30")]):
        q_rev *= 1 + rng.uniform(-0.03, 0.06)
        for f, v in (("revenue:3m", q_rev), ("operating_income:3m", q_rev * c["margin"]), ("net_income:3m", q_rev * c["margin"] * 0.74)):
            out.append(_rec(t, f, end, round(v, 0), "USD", f"invented 10-Q, quarter {i + 1}", known_at=filed + "T00:00:00Z"))
    return out


def _argentina(rng, days) -> list[Record]:
    out = []
    wholesale = 1050.0
    blue_gap = 0.06
    for d in days:
        wholesale *= 1 + rng.gauss(0.0006, 0.004)
        blue_gap = max(0.0, min(0.25, blue_gap + rng.gauss(0, 0.004)))
        blue = wholesale * (1 + blue_gap)
        out.append(_rec("AR:USD_WHOLESALE", "value", d, round(wholesale, 2), "ARS per USD", "invented official wholesale rate"))
        out.append(_rec("AR:USD_BLUE", "buy", d, round(blue - 15, 0), "ARS per USD", "invented informal rate"))
        out.append(_rec("AR:USD_BLUE", "sell", d, round(blue + 5, 0), "ARS per USD", "invented informal rate"))
        out.append(_rec("AR:USD_MEP", "sell", d, round(wholesale * (1 + blue_gap * 0.8), 2), "ARS per USD", "invented MEP rate"))
        out.append(_rec("AR:USD_CCL", "sell", d, round(wholesale * (1 + blue_gap * 0.9), 2), "ARS per USD", "invented CCL rate"))
    for d in days[-5:]:
        b = [r for r in out if r.subject == "AR:USD_BLUE" and r.field == "sell" and r.period == d][0].value
        out.append(_rec("AR:USD_BLUE", "sell", d, b + 20, "ARS per USD", "second invented source, for showing disagreement", provider="sample2"))
        out.append(_rec("AR:USD_BLUE", "buy", d, b, "ARS per USD", "second invented source, for showing disagreement", provider="sample2"))
    cpi = 7000.0
    m = date(START.year, START.month, 1)
    while m <= date(2026, 11, 1):
        infl = max(0.008, 0.028 - 0.0007 * ((m.year - START.year) * 12 + m.month - START.month) + rng.gauss(0, 0.002))
        cpi *= 1 + infl
        p = m.isoformat()
        out.append(_rec("AR:CPI", "value", p, round(cpi, 2), "index (Dec 2016 = 100)", "invented CPI", known_at=f"{p[:8]}28T00:00:00Z"))
        out.append(_rec("AR:INFLATION_MOM", "value", p, round(100 * infl, 1), "%", "invented monthly inflation", known_at=f"{p[:8]}28T00:00:00Z"))
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return out


def seed(app) -> dict:
    """Load the sample workspace: records, metadata, books, journal and trades."""
    store = app.store
    if store.kv_get("sample:seeded") == 1:
        if store.latest("SAMPLE:GOLD") is None:  # sample workspaces made before the gold series existed
            store.add_records(_gold())
            store.kv_set("meta:SAMPLE:GOLD", GOLD_META)
            return {"seeded": False, "added": "SAMPLE:GOLD"}
        return {"seeded": False}
    counts = store.add_records(generate())
    store.kv_set("meta:SAMPLE:GOLD", GOLD_META)
    for t, c in COMPANIES.items():
        store.kv_set(f"meta:{t}", {"name": c["name"], "sector": c["sector"], "country": c["country"], "sample": True})
    for s, (title, unit, *_rest) in MACRO.items():
        store.kv_set(f"meta:{s}", {"title": title, "units": unit, "sample": True})
    store.kv_set("filings:ALDR.S", {"name": COMPANIES["ALDR.S"]["name"], "retrieved_at": RETRIEVED, "connector": CONNECTOR,
                                    "request": "generated", "raw_ref": None, "sample": True,
                                    "rows": [{"form": "10-Q", "filed": "2026-10-30", "period": "2026-09-30", "accession": "sample-0003", "url": None},
                                             {"form": "10-K/A", "filed": "2025-06-18", "period": "2024-12-31", "accession": "sample-0002", "url": None},
                                             {"form": "10-K", "filed": "2026-02-20", "period": "2025-12-31", "accession": "sample-0001", "url": None}]})
    sectors = {t: c["sector"] for t, c in COMPANIES.items()}
    countries = {t: c["country"] for t, c in COMPANIES.items()}
    j = app.journal
    t1 = j.add("thesis", {
        "claim": "Alder Robotics' order backlog supports two more years of double-digit revenue growth.",
        "why_wrong": "The market prices it like a cyclical machinery maker.",
        "evidence_for": "Backlog up three quarters in a row in the invented filings.",
        "evidence_against": "Margins slipped in the restated FY2024 figures.",
        "falsifier": "Two consecutive quarters of falling revenue, or backlog below one year of sales.",
        "horizon": "2026-12-15", "size_considered": "5% of the book",
    }, book="personal", subject="ALDR.S", created_at="2026-06-02T13:00:00Z")
    t2 = j.add("thesis", {
        "claim": "Dune Energy's cash flow covers its capex even at lower oil prices.",
        "why_wrong": "Investors extrapolate last year's weak quarter.",
        "evidence_for": "Operating cash flow above capex in every invented year.",
        "evidence_against": "High share of revenue from one field.",
        "falsifier": "Operating cash flow below capex for a full year.",
        "horizon": "2027-06-30", "size_considered": "4%",
    }, book="personal", subject="DUNE.S", created_at="2026-07-10T14:00:00Z")
    t3 = j.add("thesis", {
        "claim": "Cedar Health's margins are stable enough to hold through a slowdown.",
        "falsifier": "Operating margin below 9% in any quarter.",
        "horizon": "2026-11-30",
    }, book="test", subject="CEDR.S", created_at="2026-03-03T15:00:00Z")
    j.add("review", {"thesis_id": t3["id"], "outcome": "Margin held at 11-12%; price flat.", "reason": "stated",
                     "tags": ["sized too small"], "text": "Thesis held; the stock did not move, so the idea was right but not useful."},
          book="test", subject="CEDR.S", created_at="2026-12-01T12:00:00Z")
    j.add("note", {"text": "Peso: the blue-official gap widened this month in the invented series; check MEP before converting returns."},
          book="personal", created_at="2026-12-20T11:00:00Z")
    books = app.books
    for bid, name in (("personal", "Personal paper book (sample)"), ("test", "Test book (sample)")):
        if not books.get(bid):
            books.create(bid, {"name": name, "benchmark": "SAMPLE:US_INDEX", "sectors": sectors, "countries": countries,
                               "limits": {"max_input_age_days": 100000, "cooling_off_hours": 24}}, created_at="2026-06-01T12:00:00Z")
    books.write_golive("personal", "Paper trading continues until all of these hold:\n"
                       "1. At least 30 closed paper trades.\n2. Confirmed ideas beat unconfirmed ones after costs over those trades.\n"
                       "3. The book never passed its 15% drawdown limit.\n4. No trade was logged on stale or suspect data.",
                       written=date(2026, 6, 1))

    def at(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)

    books.log_trade("personal", "ALDR.S", "buy", 55, t1["id"], now=at("2026-06-05T15:00:00Z"))
    books.log_trade("personal", "DUNE.S", "buy", 80, t2["id"], now=at("2026-07-14T15:00:00Z"))
    books.log_trade("personal", "ALDR.S", "sell", 15, None, now=at("2026-10-01T15:00:00Z"))
    books.log_trade("test", "CEDR.S", "buy", 30, t3["id"], now=at("2026-03-05T15:00:00Z"))
    store.kv_set("alerts", [
        {"id": "a1", "subject": "AR:USD_BLUE", "field": "sell", "kind": "gap_above", "threshold": 10, "against": "AR:USD_WHOLESALE",
         "text": "Blue more than 10% above the official wholesale rate", "created_at": "2026-11-01T12:00:00Z"},
        {"id": "a2", "subject": "SAMPLE:UST10Y", "field": "value", "kind": "move_abs", "threshold": 0.05,
         "text": "10-year yield moves 5 bp or more in a day", "created_at": "2026-11-01T12:00:00Z"},
        {"id": "a3", "subject": "ALDR.S", "field": "close", "kind": "move_pct", "threshold": 3,
         "text": "Alder moves 3% or more in a day", "created_at": "2026-11-01T12:00:00Z"},
    ])
    store.kv_set("sample:seeded", 1)
    return {"seeded": True, **counts}
