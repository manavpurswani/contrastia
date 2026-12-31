"""The terminal's service layer: wires store, vault, journal, books and engine, and builds the
view models the interface shows. Every number leaves here as a record or a record id."""

from __future__ import annotations

import math
import re
import secrets
import subprocess
import threading
import time
from datetime import date, datetime, timedelta

from .analytics import dcf as DCF
from .analytics import returns as R
from .config import REPO_ROOT, Settings, load_settings
from .connectors.ar import BcraConnector, BluelyticsConnector, DatosGobArConnector, DolarApiConnector
from .connectors.base import Connector
from .connectors.us import AlphaVantageConnector, FredConnector, MassiveConnector, SecConnector
from .connectors.world import WorldBankConnector
from .engine.contract import MIN_SAMPLE, EngineError, connect
from .engine.normalize import FEED_STATUS, POOLING, normalize_idea, verify_idea
from .engine.verify import verify_chain
from .journal import Journal
from .paper import Books
from .provenance import Record, Status, age_status, derived, iso, parse_iso, utcnow
from .register import load_register, max_age, restrictive
from .sanity import usable
from .store import Store, as_of_bound
from .vault import Vault, VaultError

STRIP_LIVE = [
    {"group": "US", "label": "S&P 500", "subject": "FRED:SP500", "field": "value", "fmt": "index"},
    {"group": "US", "label": "Nasdaq Composite", "subject": "FRED:NASDAQCOM", "field": "value", "fmt": "index"},
    {"group": "US", "label": "Dow Jones Industrial", "subject": "FRED:DJIA", "field": "value", "fmt": "index"},
    {"group": "Rates", "label": "US 2-year", "subject": "FRED:DGS2", "field": "value", "fmt": "pct"},
    {"group": "Rates", "label": "US 10-year", "subject": "FRED:DGS10", "field": "value", "fmt": "pct"},
    {"group": "Risk", "label": "VIX", "subject": "FRED:VIXCLS", "field": "value", "fmt": "num"},
    {"group": "FX", "label": "Dollar index (broad)", "subject": "FRED:DTWEXBGS", "field": "value", "fmt": "num"},
    {"group": "FX", "label": "USD per EUR", "subject": "FRED:DEXUSEU", "field": "value", "fmt": "fx"},
    {"group": "Commodities", "label": "WTI crude", "subject": "FRED:DCOILWTICO", "field": "value", "fmt": "usd"},
    {"group": "Commodities", "label": "Brent crude", "subject": "FRED:DCOILBRENTEU", "field": "value", "fmt": "usd"},
    {"group": "Commodities", "label": "Gold, monthly average", "subject": "WB:GOLD", "field": "value", "fmt": "usd"},
    {"group": "Argentina", "label": "Dólar mayorista (A 3500)", "subject": "AR:USD_WHOLESALE", "field": "value", "fmt": "ars"},
    {"group": "Argentina", "label": "Dólar blue (venta)", "subject": "AR:USD_BLUE", "field": "sell", "fmt": "ars"},
    {"group": "Argentina", "label": "Dólar MEP (venta)", "subject": "AR:USD_MEP", "field": "sell", "fmt": "ars"},
    {"group": "Argentina", "label": "Dólar CCL (venta)", "subject": "AR:USD_CCL", "field": "sell", "fmt": "ars"},
    {"group": "Argentina", "label": "Inflación mensual", "subject": "AR:INFLATION_MOM", "field": "value", "fmt": "pct1"},
]
STRIP_SAMPLE = [
    {"group": "US", "label": "US stock index (invented)", "subject": "SAMPLE:US_INDEX", "field": "value", "fmt": "index"},
    {"group": "US", "label": "US tech index (invented)", "subject": "SAMPLE:TECH_INDEX", "field": "value", "fmt": "index"},
    {"group": "Rates", "label": "2-year yield (invented)", "subject": "SAMPLE:UST2Y", "field": "value", "fmt": "pct"},
    {"group": "Rates", "label": "10-year yield (invented)", "subject": "SAMPLE:UST10Y", "field": "value", "fmt": "pct"},
    {"group": "Risk", "label": "Volatility index (invented)", "subject": "SAMPLE:VOL", "field": "value", "fmt": "num"},
    {"group": "FX", "label": "Dollar index (invented)", "subject": "SAMPLE:USD", "field": "value", "fmt": "num"},
    {"group": "Commodities", "label": "Crude oil (invented)", "subject": "SAMPLE:OIL", "field": "value", "fmt": "usd"},
    {"group": "Commodities", "label": "Gold, monthly average (invented)", "subject": "SAMPLE:GOLD", "field": "value", "fmt": "usd"},
    {"group": "Argentina", "label": "Dólar mayorista (invented)", "subject": "AR:USD_WHOLESALE", "field": "value", "fmt": "ars"},
    {"group": "Argentina", "label": "Dólar blue (invented)", "subject": "AR:USD_BLUE", "field": "sell", "fmt": "ars"},
    {"group": "Argentina", "label": "Dólar MEP (invented)", "subject": "AR:USD_MEP", "field": "sell", "fmt": "ars"},
    {"group": "Argentina", "label": "Dólar CCL (invented)", "subject": "AR:USD_CCL", "field": "sell", "fmt": "ars"},
    {"group": "Argentina", "label": "Inflación mensual (invented)", "subject": "AR:INFLATION_MOM", "field": "value", "fmt": "pct1"},
]

PRICE_PROVIDERS = ("massive", "alphavantage", "sample", "sample2")
ALERT_KINDS = ("move_abs", "move_pct", "above", "below", "gap_above")
ALERT_FIELDS = ("value", "close", "buy", "sell")
MAX_ALERTS = 100
MAX_LAYOUTS = 40
SUBJECT_RE = re.compile(r"^[A-Z0-9][A-Z0-9.:_\-]{0,39}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SCREEN_RETURNS = (("ret_1m", 21), ("ret_3m", 63), ("ret_1y", 252))
SCREEN_RATIOS = ("market_cap", "pe", "ev_ebit", "fcf_yield", "operating_margin")
SCREEN_COLUMNS = [
    {"key": "price", "label": "Last close", "fmt": "num"},
    {"key": "ret_1m", "label": "1 month", "fmt": "pct", "help": "Return over the last 21 trading days"},
    {"key": "ret_3m", "label": "3 months", "fmt": "pct", "help": "Return over the last 63 trading days"},
    {"key": "ret_1y", "label": "1 year", "fmt": "pct", "help": "Return over the last 252 trading days"},
    {"key": "market_cap", "label": "Market cap", "fmt": "big", "help": "Price x shares outstanding"},
    {"key": "pe", "label": "P/E", "fmt": "x", "help": "Price / diluted EPS of the last fiscal year"},
    {"key": "ev_ebit", "label": "EV/EBIT", "fmt": "x", "help": "(Market cap + debt - cash) / operating income"},
    {"key": "fcf_yield", "label": "FCF yield", "fmt": "pct", "help": "(Operating cash flow - capex) / market cap"},
    {"key": "operating_margin", "label": "Op. margin", "fmt": "pct", "help": "Operating income / revenue, last fiscal year"},
    {"key": "revenue_growth", "label": "Revenue growth", "fmt": "pct", "help": "Last fiscal year against the one before"},
]
LAYOUT_VIEWS = ("morning", "security", "valuation", "portfolio", "macro", "journal", "research", "screener", "sources")


def alert_text(subject: str, kind: str, threshold: float, against: str | None) -> str:
    t = f"{threshold:,.4g}"
    return {
        "move_abs": f"{subject} moves by {t} or more in one step",
        "move_pct": f"{subject} moves {t}% or more in one step",
        "above": f"{subject} is above {t}",
        "below": f"{subject} is below {t}",
        "gap_above": f"{subject} is {t}% or more above {against}",
    }[kind]
FUND_FIELDS = [
    ("revenue", "Revenue"), ("gross_profit", "Gross profit"), ("operating_income", "Operating income"),
    ("net_income", "Net income"), ("eps_diluted", "Diluted EPS"), ("operating_cash_flow", "Operating cash flow"),
    ("capex", "Capital expenditure"), ("depreciation", "Depreciation and amortization"),
]
BALANCE_FIELDS = [
    ("total_assets", "Total assets"), ("total_liabilities", "Total liabilities"), ("equity", "Shareholders' equity"),
    ("cash", "Cash and equivalents"), ("long_term_debt", "Long-term debt"), ("shares_outstanding", "Shares outstanding"),
]


def git_version() -> str:
    try:
        out = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=3)  # noqa: S603,S607
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def rec_out(r: Record | None, now=None) -> dict | None:
    """A record as the interface sees it: value plus enough to draw its badge."""
    if r is None:
        return None
    st = age_status(r, now or utcnow(), max_age(r.provider))
    return {"id": r.id, "value": r.value, "unit": r.unit, "period": r.period, "provider": r.provider, "status": str(st),
            "retrieved_at": r.retrieved_at, "known_at": r.known_at, "note": r.note}


class App:
    def __init__(self, settings: Settings | None = None, *, fake_engine: bool | None = None):
        self.settings = settings or load_settings()
        s = self.settings
        s.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.store = Store(s.db_path, s.raw_dir)
        self.vault = Vault(s.vault_path, s.vault_key_file)
        self.journal = Journal(self.store.conn)
        use_fake = fake_engine if fake_engine is not None else (s.workspace == "sample")
        try:
            self.engine = connect(s, use_fake)
        except EngineError as e:
            self.engine = None
            self.store.log_error("engine", str(e))
        self.books = Books(self.store, self.journal, s.books_dir, engine=self.engine)
        self._engine_cache: dict[str, tuple[float, object]] = {}
        self._engine_lock = threading.Lock()
        self.derived: dict[str, Record] = {}
        self._refresh_lock = threading.Lock()
        self.refreshing: dict | None = None
        if s.workspace == "sample":
            from .sample import seed

            seed(self)
        else:
            self.books.ensure_default()
        self.connectors: dict[str, Connector] = {
            c.id: c(self.store, self.vault)
            for c in (FredConnector, SecConnector, BcraConnector, BluelyticsConnector, DolarApiConnector,
                      DatosGobArConnector, MassiveConnector, AlphaVantageConnector, WorldBankConnector)
        }

    # ---- helpers -------------------------------------------------------
    @property
    def sample(self) -> bool:
        return self.settings.workspace == "sample"

    def remember(self, r: Record) -> Record:
        self.derived[r.id] = r
        return r

    def record(self, rid: str) -> Record | None:
        return self.store.get(rid) or self.derived.get(rid)

    def latest_by_provider(self, subject: str, field: str, as_of: str | None) -> list[Record]:
        out = []
        for p in self.store.providers_for(subject, field):
            r = self.store.latest(subject, field, p, as_of=as_of)
            if r:
                out.append(r)
        order = {p: i for i, p in enumerate(PRICE_PROVIDERS + ("bcra", "bluelytics", "dolarapi", "fred", "worldbank", "sec", "datosgobar"))}
        return sorted(out, key=lambda r: order.get(r.provider, 99))

    def primary_provider(self, subject: str, field: str) -> str | None:
        provs = self.store.providers_for(subject, field)
        for p in PRICE_PROVIDERS + ("bcra", "bluelytics", "dolarapi", "fred", "worldbank", "sec", "datosgobar"):
            if p in provs:
                return p
        return provs[0] if provs else None

    # ---- status --------------------------------------------------------
    def status(self) -> dict:
        try:
            keys = self.vault.describe()
            vault_ok = True
        except VaultError:
            keys, vault_ok = [], False
        engine = {"connected": False, "message": "The research engine is not connected. Everything else works without it."}
        if self.engine is not None:
            try:
                h = self._engine("health", self.engine.health)
                engine = {"connected": True, "name": h.get("name"), "fake": bool(h.get("fake")), "contract": h.get("contract"), "feeds": h.get("feeds", [])}
            except EngineError as e:
                engine = {"connected": False, "message": f"The research engine did not answer: {e}"}
        providers = []
        q = self.store.quarantined()
        since = iso(utcnow() - timedelta(days=1))
        for e in load_register():
            last = self.store.last_fetch(e["id"])
            providers.append({
                "id": e["id"], "name": e["name"], "state": e["state"], "route": e.get("route"), "covers": e.get("covers", []),
                "terms": e.get("terms"), "terms_url": e.get("terms_url"), "checked": e.get("checked"),
                "redistribution": e.get("redistribution"), "limits": e.get("limits"), "key": e.get("key"),
                "key_present": bool(e.get("key")) and any(k["name"] == e["key"] and k["present"] for k in keys),
                "quarantined": q.get(e["id"]), "last_fetch": last, "requests_24h": self.store.fetches_since(e["id"], since),
                "attribution": e.get("attribution"),
            })
        return {
            "workspace": self.settings.workspace, "sample": self.sample, "version": git_version(), "records": self.store.count(),
            "vault_ok": vault_ok, "vault_backend": getattr(self.vault, "backend", None), "keys": keys, "engine": engine, "providers": providers, "refreshing": self.refreshing,
            "errors": self.store.errors(30), "journal_chain": self.journal.verify_chain(),
        }

    # ---- refresh -------------------------------------------------------
    def refresh_plan(self, scope: str = "morning", ticker: str | None = None) -> list[tuple[str, str, dict]]:
        plan: list[tuple[str, str, dict]] = []
        if scope in ("morning", "all"):
            for s in STRIP_LIVE:
                if s["subject"].startswith("FRED:"):
                    plan.append(("fred", s["subject"], {}))
            for subj in ("AR:USD_WHOLESALE", "AR:INFLATION_MOM", "AR:INFLATION_YOY", "AR:USD_RETAIL_AVG"):
                plan.append(("bcra", subj, {}))
            plan.append(("bluelytics", "AR:USD_BLUE", {}))
            plan.append(("dolarapi", "AR:USD_ALL", {}))
            plan.append(("datosgobar", "AR:CPI", {}))
            plan.append(("worldbank", "WB:PINK", {}))
            for b in self.books.list():
                for subj in self.books.holdings(b["id"]):
                    plan.append(("massive", subj, {}))
        if ticker:
            plan += [("sec", ticker, {}), ("sec", ticker, {"kind": "filings"}), ("massive", ticker, {})]
        return plan

    def refresh(self, scope: str = "morning", ticker: str | None = None) -> dict:
        if self.sample:
            return {"ok": False, "message": "The sample workspace is invented data and never fetches."}
        if not self._refresh_lock.acquire(blocking=False):
            return {"ok": False, "message": "A refresh is already running."}
        try:
            plan = self.refresh_plan(scope, ticker)
            self.refreshing = {"done": 0, "total": len(plan), "started_at": iso(utcnow())}
            results = []
            for pid, subj, params in plan:
                c = self.connectors[pid]
                if not c.has_key():
                    results.append({"provider": pid, "subject": subj, "ok": False, "kind": "NeedsKey", "error": f"{c.entry.get('key')} not in the vault"})
                else:
                    results.append(c.run(subj, **params))
                self.refreshing["done"] += 1
            for b in self.books.list():
                self.books.process_fills(b["id"])
            return {"ok": all(r["ok"] for r in results), "results": results}
        finally:
            self.refreshing = None
            self._refresh_lock.release()

    # ---- morning -------------------------------------------------------
    def strip(self, as_of: str | None = None) -> list[dict]:
        out = []
        now = utcnow()
        for s in STRIP_SAMPLE if self.sample else STRIP_LIVE:
            item = dict(s)
            if s.get("gap"):
                item["missing"] = s["gap"]
                out.append(item)
                continue
            provs = self.latest_by_provider(s["subject"], s["field"], as_of)
            if not provs:
                item["missing"] = "Not fetched yet." if not self.sample else "No sample series."
                out.append(item)
                continue
            primary = provs[0]
            series = [r for r in self.store.series(s["subject"], s["field"], primary.provider, as_of=as_of) if r.value is not None]
            prev = series[-2] if len(series) >= 2 else None
            item["record"] = rec_out(primary, now)
            item["previous"] = rec_out(prev, now)
            if prev and prev.value:
                chg = derived(s["subject"], s["field"] + ":change", primary.period, primary.value - prev.value, primary.unit, "change@1", [primary, prev])
                item["change"] = rec_out(self.remember(chg), now)
                pct = derived(s["subject"], s["field"] + ":change_pct", primary.period, primary.value / prev.value - 1, "fraction", "change_pct@1", [primary, prev])
                item["change_pct"] = rec_out(self.remember(pct), now)
            item["spark"] = [r.value for r in series[-30:]]
            if len(provs) > 1:
                item["others"] = [rec_out(r, now) for r in provs[1:]]
            out.append(item)
        return out

    # ---- alerts and layouts ---------------------------------------------
    def _eval_alert(self, a: dict, as_of: str | None) -> tuple[bool, str, Record | None]:
        p = self.primary_provider(a["subject"], a["field"])
        if not p:
            return False, "no data for this subject yet", None
        series = [r for r in self.store.series(a["subject"], a["field"], p, as_of=as_of) if r.value is not None and r.status != Status.SUSPECT]
        if not series:
            return False, "no usable value yet", None
        last = series[-1]
        prev = series[-2] if len(series) > 1 else None
        hit, detail = False, ""
        if a["kind"] == "move_abs":
            if not prev:
                return False, "needs two values", last
            d = last.value - prev.value
            hit, detail = abs(d) >= a["threshold"], f"{d:+.3f}"
        elif a["kind"] == "move_pct":
            if not prev or not prev.value:
                return False, "needs two values", last
            d = 100 * (last.value / prev.value - 1)
            hit, detail = abs(d) >= a["threshold"], f"{d:+.2f}%"
        elif a["kind"] == "above":
            hit, detail = last.value > a["threshold"], f"{last.value:,.2f}"
        elif a["kind"] == "below":
            hit, detail = last.value < a["threshold"], f"{last.value:,.2f}"
        elif a["kind"] == "gap_above":
            base_p = self.primary_provider(a["against"], "value") if a.get("against") else None
            base = self.store.latest(a["against"], "value", base_p, as_of=as_of) if base_p else None
            if not base or not base.value:
                return False, f"no data for {a.get('against')} yet", last
            g = 100 * (last.value / base.value - 1)
            hit, detail = g >= a["threshold"], f"gap {g:.1f}%"
        return hit, detail, last

    def _alerts(self, as_of: str | None) -> list[dict]:
        fired = []
        for a in self.store.kv_get("alerts", []):
            hit, detail, last = self._eval_alert(a, as_of)
            if hit and last:
                fired.append({"kind": "alert", "alert_id": a["id"], "text": a["text"], "detail": detail, "record": rec_out(last), "subject": a["subject"], "at": last.known_at})
        return fired

    def alert_list(self, as_of: str | None = None) -> list[dict]:
        out = []
        for a in self.store.kv_get("alerts", []):
            hit, detail, last = self._eval_alert(a, as_of)
            out.append({**a, "fired": hit, "detail": detail, "record": rec_out(last) if last else None})
        return out

    def add_alert(self, payload: dict) -> dict:
        kind = payload.get("kind")
        if kind not in ALERT_KINDS:
            raise ValueError(f"Pick a condition: {', '.join(ALERT_KINDS)}.")
        subject = str(payload.get("subject") or "").strip().upper()
        if not SUBJECT_RE.match(subject):
            raise ValueError("The subject must be a ticker or series id such as AAPL or FRED:DGS10.")
        field = payload.get("field")
        if not field:  # pick the field this subject actually has: prices are "close", the dollar rates "sell"
            field = next((f for f in ("value", "close", "sell") if self.primary_provider(subject, f)), "value")
        field = str(field)
        if field not in ALERT_FIELDS:
            raise ValueError(f"The field must be one of {', '.join(ALERT_FIELDS)}.")
        try:
            threshold = float(payload.get("threshold"))
        except (TypeError, ValueError):
            raise ValueError("The threshold must be a number.") from None
        if not math.isfinite(threshold) or abs(threshold) > 1e12:
            raise ValueError("The threshold must be a finite number.")
        if kind in ("move_abs", "move_pct", "gap_above") and threshold < 0:
            raise ValueError("Use a positive size for moves and gaps.")
        against = None
        if kind == "gap_above":
            against = str(payload.get("against") or "").strip().upper()
            if not SUBJECT_RE.match(against) or against == subject:
                raise ValueError("A gap alert needs a second, different subject to compare with.")
        alerts = self.store.kv_get("alerts", [])
        if len(alerts) >= MAX_ALERTS:
            raise ValueError(f"There are already {MAX_ALERTS} alerts. Remove one first.")
        text = " ".join(str(payload.get("text") or "").split())[:160] or alert_text(subject, kind, threshold, against)
        item = {"id": f"a{secrets.token_hex(4)}", "subject": subject, "field": field, "kind": kind, "threshold": threshold,
                "against": against, "text": text, "created_at": iso(utcnow())}
        alerts.append(item)
        self.store.kv_set("alerts", alerts)
        return item

    def delete_alert(self, alert_id: str) -> int:
        alerts = self.store.kv_get("alerts", [])
        kept = [x for x in alerts if x["id"] != alert_id]
        self.store.kv_set("alerts", kept)
        return len(alerts) - len(kept)

    def layouts(self) -> list[dict]:
        raw = self.store.kv_get("layouts", [])
        return raw if isinstance(raw, list) else []

    def save_layout(self, payload: dict) -> dict:
        name = " ".join(str(payload.get("name") or "").split())[:40]
        if not name:
            raise ValueError("Give the layout a name.")
        view = payload.get("view")
        if view not in LAYOUT_VIEWS:
            raise ValueError("That screen cannot be saved as a layout.")
        ticker = payload.get("ticker")
        if ticker is not None:
            ticker = str(ticker).upper()
            if not SUBJECT_RE.match(ticker):
                raise ValueError("The ticker is not valid.")
        as_of = payload.get("as_of")
        if as_of is not None and not DATE_RE.match(str(as_of)):
            raise ValueError("The as-of date must look like 2026-12-01.")
        items = [x for x in self.layouts() if x["name"].lower() != name.lower()]
        if len(items) >= MAX_LAYOUTS:
            raise ValueError(f"There are already {MAX_LAYOUTS} layouts. Remove one first.")
        item = {"name": name, "view": view, "ticker": ticker, "as_of": as_of, "saved_at": iso(utcnow())}
        items.append(item)
        self.store.kv_set("layouts", sorted(items, key=lambda x: x["name"].lower()))
        return item

    def delete_layout(self, name: str) -> int:
        items = self.layouts()
        kept = [x for x in items if x["name"].lower() != name.strip().lower()]
        self.store.kv_set("layouts", kept)
        return len(items) - len(kept)

    def changes(self, as_of: str | None = None, strip: list[dict] | None = None) -> list[dict]:
        items = self._alerts(as_of)
        for t in strip or []:
            r = t.get("record")
            if not r:
                continue
            if r["status"] in ("suspect", "stale"):
                why = "failed a sanity check" if r["status"] == "suspect" else f"last value is from {r['period']}"
                items.append({"kind": "data", "text": f"{t['label']}: {r['status']}", "detail": why + (f" ({r['note']})" if r.get("note") and r["status"] == "suspect" else ""),
                              "subject": t["subject"], "at": r["period"], "record": r})
                continue
            ch, cp = t.get("change"), t.get("change_pct")
            if t["fmt"] in ("pct", "pct1") and ch and ch["value"] is not None and abs(ch["value"]) >= (0.10 if t["fmt"] == "pct" else 0.5):
                size = f"{ch['value'] * 100:+.0f} bp" if t["fmt"] == "pct" else f"{ch['value']:+.1f} pp"
                items.append({"kind": "move", "text": f"{t['label']} moved {size}", "detail": f"to {r['value']:g}% on {r['period']}", "subject": t["subject"], "at": r["period"], "record": ch})
            elif t["fmt"] not in ("pct", "pct1") and cp and cp["value"] is not None and abs(cp["value"]) >= 0.015:
                items.append({"kind": "move", "text": f"{t['label']} {'up' if cp['value'] > 0 else 'down'} {abs(cp['value']) * 100:.1f}%",
                              "detail": f"to {r['value']:,.2f} on {r['period']}", "subject": t["subject"], "at": r["period"], "record": cp})
        today = (as_of or date.today().isoformat())[:10]
        for t in self.journal.due_reviews(today):
            items.append({"kind": "review_due", "text": f"Review due: {t['title']}", "detail": f"horizon {t['body'].get('horizon')}",
                          "journal_id": t["id"], "subject": t["subject"], "at": t["body"].get("horizon")})
        for b in self.books.list():
            m = self.books.mandate(b["id"])
            v = self.books.valuation(b["id"])
            cap = float(m["limits"].get("loss_review_pct", 100))
            for p in v["positions"]:
                if p["return"] is not None and -100 * p["return"] >= cap:
                    items.append({"kind": "position", "text": f"{p['subject']} in {b['name']} is down {-100 * p['return']:.1f}%",
                                  "detail": f"mandate asks for a review past {cap:g}%", "subject": p["subject"], "book": b["id"], "at": None})
            dd = v["drawdown"]
            ddcap = float(m["limits"].get("max_drawdown_pct", 100))
            if dd is not None and -100 * dd >= 0.8 * ddcap:
                items.append({"kind": "book", "text": f"{b['name']} is {-100 * dd:.1f}% below its peak", "detail": f"limit {ddcap:g}%", "book": b["id"], "at": None})
        if self.engine is not None:
            try:
                for c in self._engine("changes", self.engine.changes)[:12]:
                    items.append({**c, "kind": "engine_" + c.get("kind", "item")})
            except EngineError as e:
                items.append({"kind": "data", "text": "Research engine unreachable", "detail": str(e), "at": None})
        q = self.store.quarantined()
        for pid, info in q.items():
            items.append({"kind": "data", "text": f"{pid} is quarantined", "detail": info["reason"], "at": info["since"]})
        for f in self.store.recent_fetches(40):
            if not f["ok"] and f["provider"] not in q:
                items.append({"kind": "data", "text": f"{f['provider']} failed for {f['subject']}", "detail": f["error"], "at": f["at"]})
                break
        return items

    ENGINE_TTL = 20.0  # seconds; engine reads are cached briefly so screens do not refetch 2,000 ledger entries each time

    def _engine(self, key: str, fn):
        now = time.monotonic()
        with self._engine_lock:
            hit = self._engine_cache.get(key)
            if hit and now - hit[0] < self.ENGINE_TTL:
                return hit[1]
        value = fn()
        with self._engine_lock:
            self._engine_cache[key] = (now, value)
        return value

    def company_name(self, subject: str) -> str | None:
        meta = self.store.kv_get(f"meta:{subject}") or {}
        if meta.get("name"):
            return meta["name"]
        hit = ((self.store.kv_get("sec:tickers") or {}).get("table") or {}).get(subject.upper())
        return hit[1] if hit else None

    def _verified_ledger(self) -> tuple[list[dict], dict]:
        try:
            entries = self._engine("ledger", self.engine.ledger)
        except EngineError as e:
            return [], {"entries": 0, "problems": [str(e)], "checked_here": False}
        problems = self._engine("ledger_check", lambda: verify_chain(entries))
        return entries, {"entries": len(entries), "problems": problems, "checked_here": True}

    def ideas(self, limit: int | None = None) -> dict:
        if self.engine is None:
            return {"connected": False, "ideas": [], "message": "The research engine is not connected. Everything else works without it."}
        try:
            raw = self._engine("ideas", self.engine.ideas)
            stats = [dict(x) for x in self._engine("label_stats", self.engine.label_history)]
            health = dict(self._engine("health", self.engine.health))
        except EngineError as e:
            return {"connected": False, "ideas": [], "message": str(e)}
        for st in stats:
            if st.get("n", 0) < MIN_SAMPLE:
                for k in ("mean_return", "ci_low", "ci_high", "benchmark_mean"):
                    st[k] = None
                st["too_small"] = True
        health["feeds"] = [dict(f, status_help=FEED_STATUS.get(f.get("status"), "")) for f in health.get("feeds") or []]
        ideas = sorted((normalize_idea(i, self.company_name) for i in raw),
                       key=lambda i: ((i.get("label") or {}).get("labelled_at") or i.get("created_at") or ""), reverse=True)
        counts: dict[str, int] = {}
        for i in ideas:
            v = (i.get("label") or {}).get("value", "unknown")
            counts[v] = counts.get(v, 0) + 1
        _entries, ledger = self._verified_ledger()
        return {"connected": True, "fake": any(i.get("fake") for i in raw), "total": len(ideas), "counts": counts,
                "ideas": ideas[:limit] if limit else ideas, "label_stats": stats, "min_sample": MIN_SAMPLE,
                "health": health, "ledger": ledger, "pooling": POOLING}

    def idea_detail(self, idea_id: str) -> dict | None:
        if self.engine is None:
            return None
        raw = self.engine.idea(idea_id)
        if not raw:
            return None
        idea = normalize_idea(raw, self.company_name)
        snaps = {}
        for c in idea["checks"]:
            sid = c.get("evidence_snapshot_id")
            if sid and sid not in snaps:
                snaps[sid] = self.engine.snapshot(sid)
        entries, ledger = self._verified_ledger()
        verification = verify_idea(idea, entries, snaps)
        verification["ledger_ok"] = ledger["checked_here"] and not ledger["problems"]
        evidence, seen = [], set()
        decided = parse_iso(idea["created_at"]) if idea.get("created_at") else None
        for c in idea["checks"]:
            w = c.get("window")
            # the current window plus the baseline windows the rule compares it with
            span = int(w) * (1 + len(c.get("baseline_windows") or [])) + 1 if isinstance(w, int) else None
            start = iso(decided - timedelta(days=span)) if decided and span else None
            for e in self.engine.evidence(entity=idea["subject"], start=start, end=iso(decided) if decided and start else None):
                if e.get("record_id") not in seen:
                    seen.add(e.get("record_id"))
                    evidence.append(e)
        used = set()
        for sn in snaps.values():
            used.update((sn or {}).get("records") or [])
        for c in idea["checks"]:
            sn = snaps.get(c.get("evidence_snapshot_id")) or {}
            c["snapshot"] = {"frozen_at": sn.get("frozen_at"), "records": len(sn.get("records") or []),
                             "content_sha256": sn.get("content_sha256")} if sn else None
        shown = [e for e in evidence if e.get("record_id") in used] or evidence
        shown.sort(key=lambda e: e.get("event_time") or "", reverse=True)
        return {**idea, "verification": verification, "pooling": POOLING,
                "evidence": shown[:200], "evidence_total": len(shown), "evidence_capped": len(evidence) >= 500,
                "history": raw.get("history") or []}

    # ---- security ------------------------------------------------------
    def search(self, q: str) -> list[dict]:
        q = q.strip().upper()
        if not q:
            out = []
            for subj in self.store.subjects():
                if ":" in subj:
                    continue
                meta = self.store.kv_get(f"meta:{subj}") or {}
                out.append({"subject": subj, "name": meta.get("name") or meta.get("title") or subj, "stored": True})
            return sorted(out, key=lambda x: x["subject"])[:25]
        out: dict[str, dict] = {}
        for subj in self.store.subjects():
            meta = self.store.kv_get(f"meta:{subj}") or {}
            name = (meta.get("name") or meta.get("title") or "").upper()
            if q in subj or q in name:
                out[subj] = {"subject": subj, "name": meta.get("name") or meta.get("title") or subj, "stored": True}
        tickers = (self.store.kv_get("sec:tickers") or {}).get("table", {})
        for t, (_cik, title) in tickers.items():
            if len(out) > 25:
                break
            if t.startswith(q) or (len(q) > 2 and q in title.upper()):
                out.setdefault(t, {"subject": t, "name": title, "stored": False})
        return sorted(out.values(), key=lambda x: (x["subject"] != q, not x["stored"], x["subject"]))[:25]

    def prices(self, ticker: str, as_of: str | None = None) -> dict:
        t = ticker.upper()
        provs = [p for p in PRICE_PROVIDERS if p in self.store.providers_for(t, "close")]
        if not provs:
            has_key = self.connectors["massive"].has_key()
            return {"subject": t, "providers": [], "missing": "No stored prices." + ("" if has_key else " Add MASSIVE_API_KEY to fetch daily bars.")}
        now = utcnow()
        series = {}
        for p in provs:
            rs = self.store.series(t, "close", p, as_of=as_of)
            series[p] = [{"period": r.period, "value": r.value, "id": r.id, "status": str(r.status), "note": r.note} for r in rs]
        primary = provs[0]
        last = [r for r in self.store.series(t, "close", primary, as_of=as_of) if r.value is not None and r.status != Status.SUSPECT]
        vol = {r.period: r.value for r in self.store.series(t, "volume", primary, as_of=as_of)}
        disagreements = []
        if len(provs) > 1:
            a = {x["period"]: x for x in series[provs[0]]}
            for p in provs[1:]:
                for x in series[p]:
                    y = a.get(x["period"])
                    if y and y["value"] and x["value"] and abs(x["value"] / y["value"] - 1) > 0.001:
                        disagreements.append({"period": x["period"], "providers": {provs[0]: y, p: x}})
        out = {"subject": t, "providers": provs, "primary": primary, "series": series, "volume": vol, "disagreements": disagreements[-20:]}
        if len(last) >= 2:
            out["last"] = rec_out(last[-1], now)
            chg = derived(t, "close:change_pct", last[-1].period, last[-1].value / last[-2].value - 1, "fraction", "change_pct@1", [last[-1], last[-2]])
            out["change_pct"] = rec_out(self.remember(chg), now)
        return out

    def fundamentals(self, ticker: str, as_of: str | None = None, freq: str = "12m") -> dict:
        t = ticker.upper()
        now = utcnow()
        rows = []
        periods: set[str] = set()
        for key, label in FUND_FIELDS:
            f = f"{key}:{freq}"
            recs = self.store.series(t, f, as_of=as_of)
            cells = {}
            for r in recs:
                o = rec_out(r, now)
                o["versions"] = len(self.store.versions(t, f, r.period))
                cells[r.period] = o
                periods.add(r.period)
            rows.append({"field": f, "label": label, "cells": cells})
        for key, label in BALANCE_FIELDS:
            recs = self.store.series(t, key, as_of=as_of)
            cells = {}
            for r in recs:
                o = rec_out(r, now)
                o["versions"] = len(self.store.versions(t, key, r.period))
                cells[r.period] = o
            rows.append({"field": key, "label": label, "cells": cells, "instant": True})
        cols = sorted(periods)[-(6 if freq == "12m" else 8):]
        for row in rows:
            if row.get("instant"):
                # balance-sheet values: the one dated at or just before each column
                row["cells"] = {c: _nearest(row["cells"], c) for c in cols}
                row["cells"] = {k: v for k, v in row["cells"].items() if v}
        meta = self.store.kv_get(f"meta:{t}") or {}
        return {"subject": t, "name": meta.get("name"), "freq": freq, "periods": cols, "rows": rows,
                "has_data": bool(periods), "ratios": self.ratios(t, as_of)}

    def ratios(self, ticker: str, as_of: str | None = None) -> list[dict]:
        t = ticker.upper()
        price_p = next((p for p in PRICE_PROVIDERS if p in self.store.providers_for(t, "close")), None)
        px = None
        if price_p:
            ok = usable(self.store.series(t, "close", price_p, as_of=as_of))
            px = ok[-1] if ok else None

        def last(field):
            rs = usable(self.store.series(t, field, as_of=as_of))
            return rs[-1] if rs else None

        sh, eps, rev, op = last("shares_outstanding") or last("diluted_shares:12m"), last("eps_diluted:12m"), last("revenue:12m"), last("operating_income:12m")
        ocf, capex, cash, debt = last("operating_cash_flow:12m"), last("capex:12m"), last("cash"), last("long_term_debt")
        out = []

        def add(name, value, unit, formula, inputs, explain):
            if any(i is None for i in inputs):
                missing_names = [n for n, i in zip(explain["inputs"], inputs, strict=True) if i is None]
                out.append({"name": name, "missing": "Needs " + ", ".join(missing_names)})
                return
            r = self.remember(derived(t, name, inputs[0].period, value(), unit, formula, inputs, explain["text"]))
            out.append({"name": name, "record": rec_out(r)})

        add("market_cap", lambda: px.value * sh.value, "USD", "market_cap@1", [px, sh],
            {"inputs": ["price", "shares outstanding"], "text": "price x shares outstanding"})
        add("pe", lambda: px.value / eps.value if eps.value else None, "x", "pe@1", [px, eps],
            {"inputs": ["price", "diluted EPS (last fiscal year)"], "text": "price / diluted EPS of the last fiscal year"})
        add("net_debt", lambda: debt.value - cash.value, "USD", "net_debt@1", [debt, cash],
            {"inputs": ["long-term debt", "cash"], "text": "long-term debt - cash (other borrowings not included)"})
        add("ev_ebit", lambda: (px.value * sh.value + debt.value - cash.value) / op.value if op.value else None, "x", "ev_ebit@1",
            [px, sh, debt, cash, op], {"inputs": ["price", "shares", "debt", "cash", "operating income"], "text": "(market cap + debt - cash) / operating income"})
        add("fcf_yield", lambda: (ocf.value - capex.value) / (px.value * sh.value), "fraction", "fcf_yield@1", [ocf, capex, px, sh],
            {"inputs": ["operating cash flow", "capex", "price", "shares"], "text": "(operating cash flow - capex) / market cap"})
        add("operating_margin", lambda: op.value / rev.value if rev.value else None, "fraction", "op_margin@1", [op, rev],
            {"inputs": ["operating income", "revenue"], "text": "operating income / revenue, last fiscal year"})
        return out

    def filings(self, ticker: str) -> dict:
        f = self.store.kv_get(f"filings:{ticker.upper()}")
        if not f:
            return {"subject": ticker.upper(), "rows": [], "missing": "No filings stored yet."}
        return f

    def security(self, ticker: str, as_of: str | None = None) -> dict:
        t = ticker.upper()
        meta = self.store.kv_get(f"meta:{t}") or {}
        return {
            "subject": t, "meta": meta, "prices": self.prices(t, as_of), "filings": self.filings(t),
            "estimates": {"missing": "No registered provider supplies analyst estimates under terms that allow keeping them. See the provider register."},
            "news": {"missing": "No news provider is registered. Headlines would need a source whose terms allow local storage."},
            "ownership": {"missing": "Ownership data (13F filings) is not collected yet."},
            "journal": self.journal.list(subject=t, as_of=as_of, limit=20),
        }

    # ---- screener ------------------------------------------------------
    def screener(self, as_of: str | None = None) -> dict:
        """Every stored security with the same columns, each one a record that opens its source."""
        now = utcnow()
        rows = []
        for t in self.store.subjects():
            if ":" in t:
                continue
            price_p = next((p for p in PRICE_PROVIDERS if p in self.store.providers_for(t, "close")), None)
            closes = usable(self.store.series(t, "close", price_p, as_of=as_of)) if price_p else []
            revs = usable(self.store.series(t, "revenue:12m", as_of=as_of))
            if not closes and not revs:
                continue
            meta = self.store.kv_get(f"meta:{t}") or {}
            cells: dict[str, dict | None] = {"price": rec_out(closes[-1], now) if closes else None}
            missing: dict[str, str] = {}
            for col, n in SCREEN_RETURNS:
                if len(closes) > n:
                    a, b = closes[-1], closes[-1 - n]
                    r = derived(t, f"close:return_{n}d", a.period, a.value / b.value - 1, "fraction", f"return_{n}d@1", [a, b],
                                f"close on {a.period} / close on {b.period} - 1, {n} trading days")
                    cells[col] = rec_out(self.remember(r), now)
                else:
                    missing[col] = f"Needs {n + 1} daily closes; {len(closes)} stored."
            if len(revs) >= 2 and revs[-2].value:
                a, b = revs[-1], revs[-2]
                r = derived(t, "revenue:growth", a.period, a.value / b.value - 1, "fraction", "revenue_growth@1", [a, b],
                            f"revenue of the year to {a.period} / revenue of the year to {b.period} - 1")
                cells["revenue_growth"] = rec_out(self.remember(r), now)
            else:
                missing["revenue_growth"] = "Needs two fiscal years of revenue."
            for x in self.ratios(t, as_of):
                if x["name"] in SCREEN_RATIOS:
                    if x.get("record") and x["record"]["value"] is not None:
                        cells[x["name"]] = x["record"]
                    else:
                        missing[x["name"]] = x.get("missing") or "Not computable (a zero input)."
            rows.append({"subject": t, "name": meta.get("name") or self.company_name(t) or t, "sector": meta.get("sector"),
                         "country": meta.get("country"), "cells": cells, "missing": missing})
        return {"as_of": as_of, "columns": SCREEN_COLUMNS, "rows": rows,
                "note": "Only securities stored on this computer are screened. Fetch a ticker to add it."}

    def screens(self) -> list[dict]:
        raw = self.store.kv_get("screens", [])
        return raw if isinstance(raw, list) else []

    def save_screen(self, payload: dict) -> dict:
        name = " ".join(str(payload.get("name") or "").split())[:40]
        if not name:
            raise ValueError("Give the screen a name.")
        conds = payload.get("conditions")
        if not isinstance(conds, list) or len(conds) > 12:
            raise ValueError("A screen has up to 12 conditions.")
        keys = {c["key"] for c in SCREEN_COLUMNS}
        clean = []
        for c in conds:
            if not isinstance(c, dict) or c.get("column") not in keys or c.get("op") not in (">", "<"):
                raise ValueError("Each condition needs a column, > or <, and a number.")
            try:
                v = float(c.get("value"))
            except (TypeError, ValueError):
                raise ValueError("Each condition needs a number.") from None
            if not math.isfinite(v):
                raise ValueError("Each condition needs a finite number.")
            clean.append({"column": c["column"], "op": c["op"], "value": v})
        items = self.screens()
        old = next((x for x in items if x["name"].lower() == name.lower()), None)
        if old is None and len(items) >= MAX_LAYOUTS:
            raise ValueError(f"There are already {MAX_LAYOUTS} screens. Remove one first.")
        version = {"version": (old["versions"][-1]["version"] + 1) if old else 1, "conditions": clean, "saved_at": iso(utcnow())}
        item = {"name": old["name"] if old else name, "versions": (old["versions"] if old else []) + [version]}
        items = [x for x in items if x is not old] + [item]
        self.store.kv_set("screens", sorted(items, key=lambda x: x["name"].lower()))
        return item

    def delete_screen(self, name: str) -> int:
        items = self.screens()
        kept = [x for x in items if x["name"].lower() != name.strip().lower()]
        self.store.kv_set("screens", kept)
        return len(items) - len(kept)

    # ---- valuation -----------------------------------------------------
    def dcf_defaults(self, ticker: str, as_of: str | None = None) -> dict:
        t = ticker.upper()

        def series(f):
            return usable(self.store.series(t, f, as_of=as_of))

        rev = series("revenue:12m")
        op = series("operating_income:12m")
        capex, dep = series("capex:12m"), series("depreciation:12m")
        sh = series("shares_outstanding") or series("diluted_shares:12m")
        cash, debt = series("cash"), series("long_term_debt")
        px_p = next((p for p in PRICE_PROVIDERS if p in self.store.providers_for(t, "close")), None)
        px = usable(self.store.series(t, "close", px_p, as_of=as_of)) if px_p else []
        missing = [n for n, s in (("revenue", rev), ("operating income", op), ("shares", sh)) if not s]
        if missing:
            return {"subject": t, "missing": "Needs " + ", ".join(missing) + " from filings."}
        sources = {}
        g = 0.05
        if len(rev) >= 4:
            g = max(-0.1, min(0.3, (rev[-1].value / rev[-4].value) ** (1 / 3) - 1))
            sources["growth"] = {"text": f"3-year revenue CAGR {rev[-4].period[:4]} to {rev[-1].period[:4]}", "inputs": [rev[-4].id, rev[-1].id]}
        margin = op[-1].value / rev[-1].value if rev[-1].value else 0.1
        sources["margin"] = {"text": f"operating margin in FY{op[-1].period[:4]}", "inputs": [op[-1].id, rev[-1].id]}
        reinv = 0.3
        if capex and dep:
            nopat = op[-1].value * (1 - 0.21)
            reinv = max(0.0, min(0.8, (capex[-1].value - dep[-1].value) / nopat)) if nopat > 0 else 0.3
            sources["reinvestment"] = {"text": "(capex - depreciation) / NOPAT, last fiscal year, clipped to 0-80%", "inputs": [capex[-1].id, dep[-1].id, op[-1].id]}
        nd = (debt[-1].value if debt else 0) - (cash[-1].value if cash else 0)
        sources["net_debt"] = {"text": "long-term debt - cash", "inputs": [r.id for r in (debt[-1:] + cash[-1:])]}
        sources["shares"] = {"text": "latest shares outstanding", "inputs": [sh[-1].id]}
        sources["base_revenue"] = {"text": f"revenue FY{rev[-1].period[:4]}", "inputs": [rev[-1].id]}
        if px:
            sources["price"] = {"text": f"close {px[-1].period} ({px[-1].provider})", "inputs": [px[-1].id]}
        sources["wacc"] = {"text": "a placeholder: set your own discount rate", "inputs": []}
        sources["tax_rate"] = {"text": "US federal statutory rate 21%; set your own", "inputs": []}
        sources["terminal_growth"] = {"text": "a placeholder: long-run nominal growth", "inputs": []}
        years = 5
        return {
            "subject": t,
            "inputs": {"base_revenue": rev[-1].value, "growth": [round(g, 4)] * years, "margin": [round(margin, 4)] * years,
                       "tax_rate": 0.21, "reinvestment": [round(reinv, 4)] * years, "wacc": 0.09, "terminal_growth": 0.025,
                       "net_debt": nd, "shares": sh[-1].value, "price": px[-1].value if px else None},
            "sources": sources, "unit": rev[-1].unit,
        }

    def dcf(self, ticker: str, inputs: dict) -> dict:
        inp = DCF.DcfInputs(**inputs)
        res = DCF.run(inp)
        implied = DCF.implied_growth(inp)
        waccs = [round(inp.wacc + d, 4) for d in (-0.02, -0.01, 0, 0.01, 0.02)]
        tgs = [round(inp.terminal_growth + d, 4) for d in (-0.01, -0.005, 0, 0.005, 0.01)]
        grid = DCF.sensitivity(inp, waccs, tgs)
        out = res.to_dict()
        out.update({"implied_growth": implied, "sensitivity": {"wacc": waccs, "terminal_growth": tgs, "per_share": grid},
                    "formula_text": DCF.__doc__, "subject": ticker.upper()})
        return out

    # ---- macro and argentina ---------------------------------------------
    def series_view(self, subject: str, field: str = "value", as_of: str | None = None) -> dict:
        provs = self.store.providers_for(subject, field)
        meta = self.store.kv_get(f"meta:{subject}") or {}
        return {"subject": subject, "field": field, "meta": meta, "series": {
            p: [{"period": r.period, "value": r.value, "id": r.id, "status": str(r.status)} for r in self.store.series(subject, field, p, as_of=as_of)]
            for p in provs}}

    def argentina(self, as_of: str | None = None) -> dict:
        now = utcnow()
        rates = []
        for subj, label in (("AR:USD_WHOLESALE", "Mayorista (BCRA Com. A 3500)"), ("AR:USD_RETAIL_OFFICIAL", "Oficial minorista (banco)"),
                            ("AR:USD_RETAIL_AVG", "Minorista promedio (BCRA)"), ("AR:USD_MEP", "MEP (bolsa)"), ("AR:USD_CCL", "Contado con liquidación"),
                            ("AR:USD_BLUE", "Blue (informal)"), ("AR:USD_CARD", "Tarjeta"), ("AR:USD_CRYPTO", "Cripto")):
            row = {"subject": subj, "label": label, "quotes": []}
            for f in ("value", "buy", "sell"):
                for r in self.latest_by_provider(subj, f, as_of):
                    row["quotes"].append({"field": f, **rec_out(r, now)})
            rates.append(row)
        base = self.store.latest("AR:USD_WHOLESALE", "value", self.primary_provider("AR:USD_WHOLESALE", "value"), as_of=as_of)
        gaps = []
        if base and base.value:
            for subj, label in (("AR:USD_BLUE", "Blue"), ("AR:USD_MEP", "MEP"), ("AR:USD_CCL", "CCL")):
                for r in self.latest_by_provider(subj, "sell", as_of):
                    if r.value and r.status != Status.SUSPECT:
                        g = self.remember(derived(subj, "gap_vs_wholesale", r.period, r.value / base.value - 1, "fraction", "fx_gap@1", [r, base],
                                                  "sell quote / official wholesale - 1"))
                        gaps.append({"label": label, "provider": r.provider, "record": rec_out(g, now)})
        infl = {k: rec_out(self.store.latest(k, "value", self.primary_provider(k, "value"), as_of=as_of), now)
                for k in ("AR:INFLATION_MOM", "AR:INFLATION_YOY", "AR:INFLATION_EXPECTED_12M")}
        cpi = self.store.series("AR:CPI", "value", self.primary_provider("AR:CPI", "value"), as_of=as_of)
        return {"rates": rates, "gaps": gaps, "inflation": infl, "cpi_points": len(cpi),
                "regime": {
                    "text": "Official rate floats inside bands set by the BCRA. Since 1 Jan 2026 the band floor and ceiling move each month by the latest INDEC monthly inflation figure (two months' lag). Individuals can buy official dollars; buying official dollars and MEP/CCL within 90 days of each other is restricted.",
                    "source": "https://www.bcra.gob.ar/regimen-de-bandas-cambiarias/", "checked": "2026-12-26"}}

    def real_return(self, start: str, end: str, nominal: float | None = None, usd_price_start: float | None = None, usd_price_end: float | None = None) -> dict:
        """Inflation-adjusted and dollar returns for an ARS amount between two months."""
        cpi_p = self.primary_provider("AR:CPI", "value")
        cpi = {r.period[:7]: r for r in usable(self.store.series("AR:CPI", "value", cpi_p))} if cpi_p else {}
        a, b = cpi.get(start[:7]), cpi.get(end[:7])
        out: dict = {"start": start, "end": end}
        if not a or not b:
            out["missing"] = "CPI is not stored for one of those months."
            return out
        infl = self.remember(derived("AR:CPI", "inflation", f"{start[:7]}/{end[:7]}", b.value / a.value - 1, "fraction", "cpi_change@1", [b, a]))
        out["inflation"] = rec_out(infl)
        if nominal is not None:
            out["real"] = R.real_return(nominal, infl.value)
        rates = {}
        for subj, field in (("AR:USD_WHOLESALE", "value"), ("AR:USD_BLUE", "sell"), ("AR:USD_MEP", "sell")):
            p = self.primary_provider(subj, field)
            if not p:
                continue
            s = usable(self.store.series(subj, field, p))
            sa = [r for r in s if r.period <= start[:10]]
            sb = [r for r in s if r.period <= end[:10]]
            if sa and sb and nominal is not None:
                usd = (1 + nominal) * sa[-1].value / sb[-1].value - 1
                rates[subj] = {"usd_return": usd, "from": rec_out(sa[-1]), "to": rec_out(sb[-1])}
        out["in_dollars"] = rates
        return out

    # ---- provenance and export -----------------------------------------
    def provenance(self, rid: str) -> dict | None:
        r = self.record(rid)
        if not r:
            return None
        d = r.to_dict()
        d["display_status"] = str(age_status(r, utcnow(), max_age(r.provider)))
        try:
            from .register import provider

            e = provider(r.provider)
            d["provider_info"] = {k: e.get(k) for k in ("name", "route", "terms", "terms_url", "checked", "redistribution", "attribution")}
        except KeyError:
            d["provider_info"] = None
        d["versions"] = [v.to_dict() for v in self.store.versions(r.subject, r.field, r.period)] if r.provider != "derived" else []
        d["inputs_detail"] = [x.to_dict() for x in (self.record(i) for i in r.inputs) if x]
        raw = self.store.raw_info(r.raw_ref) if r.raw_ref else None
        d["raw"] = {k: raw[k] for k in ("hash", "size", "retrieved_at")} if raw else None  # no local file paths
        if r.formula:
            d["formula_text"] = R.FORMULAS.get(r.formula) or {
                "change@1": "latest - previous observation", "change_pct@1": "latest / previous - 1",
                "market_cap@1": "price x shares outstanding", "pe@1": "price / diluted EPS (fiscal year)",
                "net_debt@1": "long-term debt - cash", "ev_ebit@1": "(market cap + debt - cash) / operating income",
                "fcf_yield@1": "(operating cash flow - capex) / market cap", "op_margin@1": "operating income / revenue",
                "fx_gap@1": "quote / official wholesale - 1", "cpi_change@1": "CPI end / CPI start - 1",
            }.get(r.formula)
        return d

    def export(self, view: str, params: dict, record_ids: list[str], confirm: bool = False) -> dict:
        recs = [r for r in (self.record(i) for i in record_ids) if r]
        providers = sorted({r.provider for r in recs} | {p for r in recs for x in (self.record(i) for i in r.inputs) if x for p in [x.provider]})
        limited = [p for p in providers if restrictive(p)]
        if limited and not confirm:
            return {"needs_confirmation": True, "restricted_providers": limited,
                    "message": "This export contains data whose terms do not allow passing it on. Keep the file on this machine."}
        payload = {
            "exported_at": iso(utcnow()), "workspace": self.settings.workspace, "code_version": git_version(), "view": view,
            "query": params, "records": [r.to_dict() for r in recs], "providers": providers,
            "notice": "Research, not investment advice. Paper trading only.",
            "restricted_providers": limited,
        }
        self._assert_no_secrets(payload)
        return payload

    def _assert_no_secrets(self, payload) -> None:
        import json

        text = json.dumps(payload, default=str)
        try:
            for name in self.vault.names():
                v = self.vault.get(name)
                if v and len(v) >= 6 and v in text:
                    raise ValueError(f"export blocked: it would contain {name}")
        except VaultError:
            pass


def _nearest(cells: dict, col: str):
    keys = sorted(k for k in cells if k <= col)
    if not keys:
        return None
    k = keys[-1]
    if (datetime.fromisoformat(col) - datetime.fromisoformat(k)).days > 120:
        return None
    return cells[k]


def parse_as_of(as_of: str | None) -> str | None:
    if not as_of:
        return None
    try:
        parse_iso(as_of)
    except ValueError as e:
        raise ValueError("as_of must be YYYY-MM-DD") from e
    return as_of_bound(as_of)
