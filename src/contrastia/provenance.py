"""Provenance records: every number on screen is one of these.

A record is immutable. A changed value for the same subject, field and period from the same
provider is a new record (status ``restated``); the old one stays.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum

FORMULA_PREFIX = "formula:"


class Status(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    ESTIMATED = "estimated"
    RESTATED = "restated"
    MISSING = "missing"
    SUSPECT = "suspect"
    SAMPLE = "sample"  # invented data shipped for the sample workspace


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_iso(s: str) -> datetime:
    if len(s) == 10:
        return datetime.fromisoformat(s).replace(tzinfo=UTC)
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


_SECRET_PARAMS = re.compile(r"(?i)([?&](?:api_key|apikey|token|key|access_token)=)[^&#\s]+")


def redact(request: str) -> str:
    """Strip credentials from a request string before it is stored or shown."""
    return _SECRET_PARAMS.sub(r"\1REDACTED", request)


@dataclass(frozen=True)
class Record:
    subject: str  # what the number is about, e.g. "FRED:DGS10", "AAPL", "AR:USD_BLUE"
    field: str  # e.g. "value", "close", "Revenues"
    period: str  # the time the value describes: a date, "2025-Q3", "FY2024"
    value: float | None
    unit: str
    provider: str  # register id, e.g. "fred"
    connector: str  # e.g. "openbb-fred 2.0.0 FredSeriesFetcher"
    request: str  # exact request, credentials redacted
    retrieved_at: str  # ISO UTC, when this machine got it
    known_at: str  # ISO UTC, when the fact became public (filing date) or retrieved_at
    status: Status = Status.FRESH
    raw_ref: str | None = None  # hash of the cached raw response
    note: str | None = None
    formula: str | None = None  # for derived values, e.g. "dcf@1"
    inputs: tuple[str, ...] = field(default_factory=tuple)
    confirmed_at: str | None = None  # last time a fetch returned the same value (not part of the id)
    id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "request", redact(self.request))
        if not self.id:
            object.__setattr__(self, "id", self.compute_id())

    def compute_id(self) -> str:
        key = json.dumps(
            [self.subject, self.field, self.period, self.value, self.provider, self.known_at, self.formula],
            sort_keys=True,
            default=str,
        )
        return "r_" + hashlib.sha256(key.encode()).hexdigest()[:16]

    def with_status(self, status: Status, note: str | None = None) -> Record:
        return replace(self, status=status, note=note if note is not None else self.note)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = str(self.status)
        d["inputs"] = list(self.inputs)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Record:
        d = dict(d)
        d["status"] = Status(d.get("status", "fresh"))
        d["inputs"] = tuple(d.get("inputs") or ())
        return cls(**d)


def missing(subject: str, field: str, period: str, provider: str, reason: str, unit: str = "") -> Record:
    """An explicit gap. Gaps are shown, never filled."""
    now = iso(utcnow())
    return Record(
        subject=subject,
        field=field,
        period=period,
        value=None,
        unit=unit,
        provider=provider,
        connector="-",
        request="-",
        retrieved_at=now,
        known_at=now,
        status=Status.MISSING,
        note=reason,
    )


_STATUS_PRIORITY = (
    Status.MISSING,
    Status.SUSPECT,
    Status.STALE,
    Status.ESTIMATED,
    Status.SAMPLE,
    Status.RESTATED,
)


def worst_status(statuses) -> Status:
    s = set(statuses)
    for st in _STATUS_PRIORITY:
        if st in s:
            return st
    return Status.FRESH


def derived(
    subject: str,
    field: str,
    period: str,
    value: float | None,
    unit: str,
    formula: str,
    inputs: list[Record],
    note: str | None = None,
) -> Record:
    """A value computed here from stored records. It carries its formula and the input ids."""
    known = max((r.known_at for r in inputs), default=iso(utcnow()))
    retrieved = max((r.retrieved_at for r in inputs), default=iso(utcnow()))
    status = worst_status(r.status for r in inputs)
    if status == Status.RESTATED:
        status = Status.FRESH
    if value is None:
        status = Status.MISSING
    return Record(
        subject=subject,
        field=field,
        period=period,
        value=value,
        unit=unit,
        provider="derived",
        connector="contrastia",
        request=FORMULA_PREFIX + formula,
        retrieved_at=retrieved,
        known_at=known,
        status=status,
        formula=formula,
        inputs=tuple(r.id for r in inputs),
        note=note,
    )


def age_status(record: Record, now: datetime, max_age: timedelta) -> Status:
    """Fresh or stale, judged against the provider's expected cadence.

    Statuses that say more than freshness (missing, suspect, estimated, restated, sample) win.
    """
    if record.status not in (Status.FRESH, Status.STALE):
        return record.status
    age = now - parse_iso(record.confirmed_at or record.retrieved_at)
    return Status.STALE if age > max_age else Status.FRESH
