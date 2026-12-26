"""Sanity rules. A value that breaks one is kept, marked suspect and held back from calculations."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from .provenance import Record, Status

PRICE_JUMP = 10.0  # a close ten times (or a tenth of) the previous close
SPREAD_MAX = 0.15  # buy/sell spread above 15% of the sell quote


def _suspect(r: Record, why: str) -> Record:
    return replace(r, status=Status.SUSPECT, note=(r.note + "; " if r.note else "") + why)


def check_series(records: Sequence[Record], kind: str) -> list[Record]:
    """kind: 'price' | 'shares' | 'rate' | 'level' | 'any'"""
    out: list[Record] = []
    prev: Record | None = None
    for r in sorted(records, key=lambda x: x.period):
        v = r.value
        if v is None:
            out.append(r)
            continue
        if kind in ("price", "shares", "level") and v < 0:
            r = _suspect(r, f"negative {kind}")
        elif kind == "shares" and v == 0:
            r = _suspect(r, "zero share count")
        elif kind == "price" and prev is not None and prev.value and prev.status != Status.SUSPECT:
            ratio = v / prev.value
            if ratio >= PRICE_JUMP or ratio <= 1 / PRICE_JUMP:
                r = _suspect(r, f"moved {ratio:.1f}x in one step from {prev.period}; check for an unapplied split")
        if kind == "rate" and abs(v) > 1000:
            r = _suspect(r, "rate above 1000%")
        out.append(r)
        if r.status != Status.SUSPECT:
            prev = r
    return out


def check_quote(buy: Record, sell: Record) -> tuple[Record, Record]:
    """Buy and sell quotes of the same instrument."""
    if buy.value is None or sell.value is None or sell.value <= 0:
        return buy, sell
    if buy.value > sell.value:
        why = "buy quote above sell quote"
        return _suspect(buy, why), _suspect(sell, why)
    spread = (sell.value - buy.value) / sell.value
    if spread > SPREAD_MAX:
        why = f"buy/sell spread {spread:.0%} is unusually wide"
        return _suspect(buy, why), _suspect(sell, why)
    return buy, sell


def usable(records: Sequence[Record]) -> list[Record]:
    """Records fit for calculations: no gaps, nothing suspect."""
    return [r for r in records if r.value is not None and r.status not in (Status.SUSPECT, Status.MISSING)]
