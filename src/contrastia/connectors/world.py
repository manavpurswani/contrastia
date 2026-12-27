"""World Bank Commodity Price Data (the Pink Sheet): monthly average prices, CC BY 4.0.

The monthly workbook (CMO-Historical-Data-Monthly.xlsx) moves to a new address each month, so the
connector reads the current link from the commodity-markets page first. The workbook is read with
the standard library (zipfile and ElementTree), with size caps, and any part that declares a DTD
is refused, so entity tricks never reach the XML parser.
"""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET  # noqa: S405 - parts are size-capped and DTDs are refused first
import zipfile
from urllib.parse import urlparse

from ..provenance import Record
from ..sanity import check_series
from .base import Connector, ConnectorError, ShapeError

LANDING = "https://www.worldbank.org/en/research/commodity-markets"
LAST_KNOWN = "https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx"
LINK = re.compile(rb'href="(https://thedocs\.worldbank\.org/[^"\s<>]*/CMO-Historical-Data-Monthly\.xlsx)"')
SHEET = "Monthly Prices"
# subject -> (column heading in the workbook, unit we expect under it)
SERIES = {
    "WB:GOLD": ("Gold", "($/troy oz)"),
    "WB:SILVER": ("Silver", "($/troy oz)"),
    "WB:COPPER": ("Copper", "($/mt)"),
}
UNITS = {"($/troy oz)": "USD per troy ounce", "($/mt)": "USD per metric ton"}
MAX_WORKBOOK = 20 * 1024 * 1024
MAX_PART = 60 * 1024 * 1024
MONTH = re.compile(r"^(\d{4})M(0[1-9]|1[0-2])$")
M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element:
    try:
        info = z.getinfo(name)
    except KeyError as e:
        raise ShapeError(f"workbook has no {name}") from e
    if info.file_size > MAX_PART:
        raise ShapeError(f"{name} is larger than {MAX_PART // (1024 * 1024)} MB unpacked")
    data = z.read(info)
    if b"<!DOCTYPE" in data:
        raise ShapeError(f"{name} declares a DTD; refused")
    try:
        return ET.fromstring(data)  # noqa: S314 - see the DTD check above
    except ET.ParseError as e:
        raise ShapeError(f"{name} is not valid XML") from e


def read_sheet(body: bytes, sheet: str) -> list[tuple[int, dict[str, str]]]:
    """Rows of one worksheet as (row number, {column letters: text})."""
    try:
        z = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile as e:
        raise ShapeError("response is not an xlsx workbook") from e
    wb = _xml(z, "xl/workbook.xml")
    sheets = wb.find(f"{M}sheets")
    rid = next((s.get(R_ID) for s in (sheets if sheets is not None else []) if s.get("name") == sheet), None)
    if not rid:
        raise ShapeError(f"no '{sheet}' sheet")
    rels = _xml(z, "xl/_rels/workbook.xml.rels")
    target = next((r.get("Target") for r in rels if r.get("Id") == rid), None)
    if not target:
        raise ShapeError(f"'{sheet}' sheet has no part")
    target = target.lstrip("/")
    if not target.startswith("xl/"):
        target = "xl/" + target
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = ["".join(t.text or "" for t in si.iter(f"{M}t")) for si in _xml(z, "xl/sharedStrings.xml")]
    out = []
    for row in _xml(z, target).iter(f"{M}row"):
        cells: dict[str, str] = {}
        for c in row.findall(f"{M}c"):
            m = re.match(r"[A-Z]+", c.get("r") or "")
            if not m:
                continue
            v = c.find(f"{M}v")
            kind = c.get("t")
            if kind == "s" and v is not None and v.text is not None:
                idx = int(v.text)
                if idx >= len(shared):
                    raise ShapeError("cell points past the shared strings")
                cells[m.group(0)] = shared[idx]
            elif kind == "inlineStr":
                cells[m.group(0)] = "".join(t.text or "" for t in c.iter(f"{M}t"))
            elif v is not None and v.text is not None:
                cells[m.group(0)] = v.text
        out.append((int(row.get("r") or 0), cells))
    return out


class WorldBankConnector(Connector):
    id = "worldbank"

    def workbook_url(self) -> str:
        """The current monthly workbook link from the commodity-markets page, or the last one seen."""
        try:
            page = self.get(LANDING)
        except ConnectorError:
            page = b""
        m = LINK.search(page)
        if m:
            url = m.group(1).decode("ascii", "replace")
            self.store.kv_set("worldbank:workbook_url", {"url": url})
            return url
        saved = self.store.kv_get("worldbank:workbook_url") or {}
        return saved.get("url") or LAST_KNOWN

    def fetch_raw(self, subject: str = "WB:PINK", **_) -> tuple[str, bytes]:
        url = self.workbook_url()
        host = urlparse(url).hostname
        if host != "thedocs.worldbank.org":
            raise ConnectorError(f"workbook link points at {host}, not thedocs.worldbank.org")
        body = self.get(url)
        if len(body) > MAX_WORKBOOK:
            raise ShapeError("workbook is larger than expected")
        return url, body

    def parse(self, subject, body, request, retrieved_at, raw_ref):
        rows = read_sheet(body, SHEET)
        by_num = dict(rows)
        updated = next((v for _, cells in rows[:8] for v in cells.values() if v.startswith("Updated on")), None)
        head_num = next((n for n, cells in rows[:12] if any(v.strip() == "Gold" for v in cells.values())), None)
        if head_num is None:
            raise ShapeError("no 'Gold' column heading in the first rows")
        heads = {v.strip(): col for col, v in by_num[head_num].items()}
        units = by_num.get(head_num + 1, {})
        want = SERIES if subject == "WB:PINK" else {subject: SERIES[subject]} if subject in SERIES else None
        if want is None:
            raise ShapeError(f"unknown World Bank subject {subject}")
        recs: list[Record] = []
        for subj, (heading, unit_text) in want.items():
            col = heads.get(heading)
            if col is None:
                raise ShapeError(f"no '{heading}' column")
            if units.get(col, "").strip() != unit_text:
                raise ShapeError(f"'{heading}' unit is {units.get(col)!r}, expected {unit_text!r}")
            series = []
            for n, cells in rows:
                if n <= head_num + 1:
                    continue
                m = MONTH.match(cells.get("A", "").strip())
                if not m:
                    continue
                raw = cells.get(col, "").strip()
                if raw in ("", "…", "...", ".."):
                    continue
                try:
                    value = float(raw)
                except ValueError as e:
                    raise ShapeError(f"'{heading}' {cells['A']} is not a number") from e
                series.append(
                    Record(
                        subject=subj,
                        field="value",
                        period=f"{m.group(1)}-{m.group(2)}",
                        value=value,
                        unit=UNITS[unit_text],
                        provider=self.id,
                        connector=self.connector_name,
                        request=request,
                        retrieved_at=retrieved_at,
                        known_at=retrieved_at,
                        raw_ref=raw_ref,
                        note=f"World Bank Pink Sheet, {heading}, monthly average in nominal USD"
                        + (f"; workbook {updated[0].lower()}{updated[1:]}" if updated else "")
                        + "; recent months can be revised",
                    )
                )
            if not series:
                raise ShapeError(f"'{heading}' has no monthly values")
            recs.extend(check_series(series, "price"))
        return recs
