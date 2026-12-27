"""US sources: FRED (through the Open Data Platform), SEC EDGAR, Massive, Alpha Vantage."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..provenance import Record
from ..sanity import check_series
from .base import Connector, ConnectorError, ShapeError, pkg_version

NY = ZoneInfo("America/New_York")


# --------------------------------------------------------------------------- FRED
class FredConnector(Connector):
    """Reads FRED through the Open Data Platform's FRED fetcher (openbb-fred)."""

    id = "fred"

    @property
    def connector_name(self) -> str:
        return f"openbb-fred {pkg_version('openbb-fred')} FredSeriesFetcher"

    def fetch_raw(self, subject: str, start: str | None = None, **_) -> tuple[str, bytes]:
        from openbb_fred.models.series import FredSeriesFetcher

        series_id = subject.removeprefix("FRED:")
        start = start or (date.today() - timedelta(days=3 * 365)).isoformat()
        key = self.key()
        query = FredSeriesFetcher.transform_query({"symbol": series_id, "start_date": start, "use_cache": False})

        async def go():
            return await FredSeriesFetcher.aextract_data(query, {"fred_api_key": key})

        try:
            data = asyncio.run(go())
        except Exception as e:  # the ODP raises its own error types
            raise ConnectorError(f"FRED: {type(e).__name__}") from None
        request = (
            f"openbb_fred FredSeriesFetcher(symbol={series_id}, start_date={start}) -> "
            f"https://api.stlouisfed.org/fred/series/observations?series_id={series_id}&observation_start={start}&api_key=REDACTED"
        )
        return request, json.dumps(data, sort_keys=True).encode()

    def parse(self, subject, body, request, retrieved_at, raw_ref):
        data = self.load_json(body)
        series_id = subject.removeprefix("FRED:")
        if not isinstance(data, list) or not data or series_id not in data[0]:
            raise ShapeError(f"no series {series_id} in the response")
        s = data[0][series_id]
        if not isinstance(s.get("data"), dict):
            raise ShapeError("series has no observations")
        notes = s.get("notes") or ""
        copyright_note = "third-party series, personal use only" if "copyright" in notes.lower() else None
        unit = s.get("units") or ""
        recs = []
        for d, v in s["data"].items():
            if v is not None and not isinstance(v, (int, float)):
                raise ShapeError("non-numeric observation")
            recs.append(
                Record(
                    subject=f"FRED:{series_id}",
                    field="value",
                    period=str(d)[:10],
                    value=None if v is None else float(v),
                    unit=unit,
                    provider=self.id,
                    connector=self.connector_name,
                    request=request,
                    retrieved_at=retrieved_at,
                    known_at=retrieved_at,
                    raw_ref=raw_ref,
                    note=copyright_note,
                )
            )
        meta = {k: s.get(k) for k in ("title", "units", "frequency", "seasonal_adjustment")}
        meta["copyright"] = bool(copyright_note)
        self.store.kv_set(f"meta:FRED:{series_id}", meta)
        kind = "rate" if "percent" in unit.lower() else "level"
        return check_series(recs, kind)


# --------------------------------------------------------------------------- SEC
# Canonical fields and the XBRL concepts that report them, in order of preference.
SEC_CONCEPTS: dict[str, list[tuple[str, str]]] = {
    "revenue": [("us-gaap", "Revenues"), ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"), ("us-gaap", "SalesRevenueNet"), ("ifrs-full", "Revenue")],
    "gross_profit": [("us-gaap", "GrossProfit"), ("ifrs-full", "GrossProfit")],
    "operating_income": [("us-gaap", "OperatingIncomeLoss"), ("ifrs-full", "ProfitLossFromOperatingActivities")],
    "net_income": [("us-gaap", "NetIncomeLoss"), ("ifrs-full", "ProfitLossAttributableToOwnersOfParent"), ("ifrs-full", "ProfitLoss")],
    "eps_diluted": [("us-gaap", "EarningsPerShareDiluted"), ("ifrs-full", "DilutedEarningsLossPerShare")],
    "operating_cash_flow": [("us-gaap", "NetCashProvidedByUsedInOperatingActivities"), ("ifrs-full", "CashFlowsFromUsedInOperatingActivities")],
    "capex": [("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment"), ("ifrs-full", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities")],
    "depreciation": [("us-gaap", "DepreciationDepletionAndAmortization"), ("us-gaap", "DepreciationAndAmortization"), ("ifrs-full", "DepreciationAndAmortisationExpense")],
    "total_assets": [("us-gaap", "Assets"), ("ifrs-full", "Assets")],
    "total_liabilities": [("us-gaap", "Liabilities"), ("ifrs-full", "Liabilities")],
    "equity": [("us-gaap", "StockholdersEquity"), ("ifrs-full", "EquityAttributableToOwnersOfParent"), ("ifrs-full", "Equity")],
    "cash": [("us-gaap", "CashAndCashEquivalentsAtCarryingValue"), ("ifrs-full", "CashAndCashEquivalents")],
    "long_term_debt": [("us-gaap", "LongTermDebtNoncurrent"), ("us-gaap", "LongTermDebt"), ("ifrs-full", "NoncurrentPortionOfNoncurrentBorrowings")],
    "shares_outstanding": [("dei", "EntityCommonStockSharesOutstanding")],
    "diluted_shares": [("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding"), ("ifrs-full", "WeightedAverageShares")],
}
INSTANT_FIELDS = {"total_assets", "total_liabilities", "equity", "cash", "long_term_debt", "shares_outstanding"}
SEC_FORMS = {"10-K", "10-Q", "20-F", "40-F", "10-K/A", "10-Q/A", "20-F/A", "6-K"}


def _months(start: str, end: str) -> int:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return round((b - a).days / 30.44)


class SecConnector(Connector):
    """EDGAR company facts (XBRL) and submissions, with your declared User-Agent."""

    id = "sec"
    TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"

    def headers(self) -> dict:
        return {"User-Agent": self.key(), "Accept-Encoding": "gzip, deflate"}

    def cik_for(self, ticker: str) -> tuple[int, str]:
        ticker = ticker.upper()
        cached = self.store.kv_get("sec:tickers")
        fresh_enough = cached and (datetime.now(UTC) - datetime.fromisoformat(cached["at"])) < timedelta(days=7)
        if not fresh_enough:
            body = self.get(self.TICKERS_URL, headers=self.headers())
            self.store.put_raw(self.id, self.TICKERS_URL, body)
            data = self.load_json(body)
            table = {v["ticker"].upper(): [int(v["cik_str"]), v["title"]] for v in data.values()}
            cached = {"at": datetime.now(UTC).isoformat(), "table": table}
            self.store.kv_set("sec:tickers", cached)
        hit = cached["table"].get(ticker)
        if not hit:
            raise ConnectorError(f"{ticker} is not in the SEC ticker list")
        return hit[0], hit[1]

    def fetch_raw(self, subject: str, kind: str = "facts", **_) -> tuple[str, bytes]:
        cik, _title = self.cik_for(subject)
        if kind == "filings":
            url = f"https://data.sec.gov/submissions/CIK{cik:010d}.json"
        else:
            url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
        return url, self.get(url, headers=self.headers())

    def parse(self, subject, body, request, retrieved_at, raw_ref):
        data = self.load_json(body)
        if "filings" in data:
            return self._parse_filings(subject, data, request, retrieved_at, raw_ref)
        facts = data.get("facts")
        if not isinstance(facts, dict):
            raise ShapeError("no facts in company facts response")
        self.store.kv_set(
            f"meta:{subject.upper()}",
            {"name": data.get("entityName"), "cik": data.get("cik"), "taxonomies": sorted(facts.keys())},
        )
        out: list[Record] = []
        for canon, concepts in SEC_CONCEPTS.items():
            chosen: dict[str, Record] = {}
            covered: set[str] = set()
            for taxonomy, concept in concepts:
                node = facts.get(taxonomy, {}).get(concept)
                units = (node or {}).get("units") or {}
                if not units:
                    continue
                unit = max(units, key=lambda u: len(units[u]))  # the reporting currency
                new: set[str] = set()
                for f in sorted(units[unit], key=lambda f: f.get("filed", "")):
                    if f.get("form") not in SEC_FORMS or "val" not in f or "end" not in f:
                        continue
                    if canon in INSTANT_FIELDS:
                        fld = canon
                    else:
                        if "start" not in f:
                            continue
                        m = _months(f["start"], f["end"])
                        if m not in (3, 12):
                            continue
                        fld = f"{canon}:{m}m"
                    pkey = f"{fld}|{f['end']}"
                    if pkey in covered:
                        continue  # a preferred concept already reports this period
                    new.add(pkey)
                    filed = f.get("filed") or retrieved_at[:10]
                    rec = Record(
                        subject=subject.upper(),
                        field=fld,
                        period=f["end"],
                        value=float(f["val"]),
                        unit=unit,
                        provider=self.id,
                        connector=self.connector_name,
                        request=request,
                        retrieved_at=retrieved_at,
                        known_at=filed + "T00:00:00Z",
                        raw_ref=raw_ref,
                        note=f"{taxonomy}:{concept}, {f.get('form')} filed {filed}, accession {f.get('accn')}",
                    )
                    chosen[f"{pkey}|{filed}|{rec.value}"] = rec
                covered |= new
            recs = sorted(chosen.values(), key=lambda r: (r.field, r.period, r.known_at))
            if canon == "shares_outstanding":
                recs = check_series(recs, "shares")
            out.extend(recs)
        if not out:
            raise ShapeError("company facts had none of the expected concepts")
        return out

    def _parse_filings(self, subject, data, request, retrieved_at, raw_ref):
        recent = data.get("filings", {}).get("recent")
        if not isinstance(recent, dict) or "form" not in recent:
            raise ShapeError("submissions response has no recent filings")
        rows = []
        cik = int(data.get("cik", 0) or 0)
        n = len(recent["form"])
        docs = recent.get("primaryDocument") or [""] * n
        reports = recent.get("reportDate") or [""] * n
        for i, form in enumerate(recent["form"]):
            if form not in SEC_FORMS and form not in ("8-K", "DEF 14A", "S-1", "424B4"):
                continue
            accn = recent["accessionNumber"][i]
            rows.append(
                {
                    "form": form,
                    "filed": recent["filingDate"][i],
                    "period": reports[i],
                    "accession": accn,
                    "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/{docs[i]}",
                }
            )
            if len(rows) >= 60:
                break
        self.store.kv_set(
            f"filings:{subject.upper()}",
            {
                "name": data.get("name"),
                "rows": rows,
                "retrieved_at": retrieved_at,
                "raw_ref": raw_ref,
                "request": request,
                "connector": self.connector_name,
            },
        )
        return []


# --------------------------------------------------------------------------- prices
def close_time(period: str) -> str:
    """A daily bar is public from the US close (16:00 New York) of its day."""
    d = datetime.fromisoformat(period).replace(hour=16, tzinfo=NY)
    return d.astimezone(UTC).isoformat().replace("+00:00", "Z")


def bar_records(subject, bars, provider_id, connector, request, retrieved_at, raw_ref, note, known_at=None, status=None):
    fields = ("open", "high", "low", "close", "volume")
    out: dict[str, list[Record]] = {k: [] for k in fields}
    for period, bar in bars:
        for k in fields:
            v = bar.get(k)
            r = Record(
                subject=subject,
                field=k,
                period=period,
                value=None if v is None else float(v),
                unit="shares" if k == "volume" else "USD",
                provider=provider_id,
                connector=connector,
                request=request,
                retrieved_at=retrieved_at,
                known_at=known_at(period) if callable(known_at) else retrieved_at,
                raw_ref=raw_ref,
                note=note,
            )
            if status is not None:
                r = r.with_status(status)
            out[k].append(r)
    recs = []
    for k, rs in out.items():
        recs.extend(check_series(rs, "price" if k != "volume" else "level"))
    return recs


class MassiveConnector(Connector):
    """Massive Stocks Basic. Terms: personal use only; no redistribution; no training models on
    the data; delete it within 30 days if the plan ends."""

    id = "massive"
    BASE = "https://api.massive.com"

    def fetch_raw(self, subject: str, start: str | None = None, **_) -> tuple[str, bytes]:
        ticker = subject.upper()
        key = self.key()
        end = date.today().isoformat()
        start = start or (date.today() - timedelta(days=729)).isoformat()
        path = f"/v2/aggs/ticker/{ticker}/range/1/day/{start}/{end}"
        params = {"adjusted": "true", "sort": "asc", "limit": "50000"}
        body = self.get(self.BASE + path, params={**params, "apiKey": key})
        return f"{self.BASE}{path}?adjusted=true&sort=asc&limit=50000&apiKey=REDACTED", body

    def parse(self, subject, body, request, retrieved_at, raw_ref):
        data = self.load_json(body)
        if not isinstance(data, dict) or ("results" not in data and data.get("status") not in ("OK", "DELAYED")):
            raise ShapeError(f"unexpected response status {data.get('status') if isinstance(data, dict) else type(data).__name__!r}")
        bars = []
        for b in data.get("results") or []:
            if "t" not in b or "c" not in b:
                raise ShapeError("bar without time or close")
            d = datetime.fromtimestamp(b["t"] / 1000, tz=UTC).astimezone(NY).date().isoformat()
            bars.append((d, {"open": b.get("o"), "high": b.get("h"), "low": b.get("l"), "close": b.get("c"), "volume": b.get("v")}))
        return bar_records(subject.upper(), bars, self.id, self.connector_name, request, retrieved_at, raw_ref, "split-adjusted by the provider", known_at=close_time)


class AlphaVantageConnector(Connector):
    id = "alphavantage"

    def fetch_raw(self, subject: str, **_) -> tuple[str, bytes]:
        key = self.key()
        url = "https://www.alphavantage.co/query"
        body = self.get(url, params={"function": "TIME_SERIES_DAILY", "symbol": subject.upper(), "outputsize": "compact", "apikey": key})
        return f"{url}?function=TIME_SERIES_DAILY&symbol={subject.upper()}&outputsize=compact&apikey=REDACTED", body

    def parse(self, subject, body, request, retrieved_at, raw_ref):
        data = self.load_json(body)
        ts = data.get("Time Series (Daily)") if isinstance(data, dict) else None
        if not isinstance(ts, dict):
            msg = data.get("Note") or data.get("Information") or data.get("Error Message") if isinstance(data, dict) else None
            if msg:
                raise ConnectorError(f"alphavantage: {str(msg)[:160]}")
            raise ShapeError("no daily series in response")
        bars = []
        for d, b in sorted(ts.items()):
            bars.append((d, {"open": b.get("1. open"), "high": b.get("2. high"), "low": b.get("3. low"), "close": b.get("4. close"), "volume": b.get("5. volume")}))
        return bar_records(subject.upper(), bars, self.id, self.connector_name, request, retrieved_at, raw_ref, "as traded, not adjusted for splits or dividends", known_at=close_time)
