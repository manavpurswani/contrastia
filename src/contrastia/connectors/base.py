"""Connector base: fetch raw, keep it, parse it into records, guard limits, quarantine odd shapes.

Each connector is isolated: one that fails or returns an unexpected shape is quarantined and
reported, and every panel falls back to the labelled cache.
"""

from __future__ import annotations

import json
import time
from datetime import timedelta
from importlib.metadata import PackageNotFoundError, version

import httpx

from ..provenance import Record, iso, utcnow
from ..register import provider
from ..store import Store


class ConnectorError(RuntimeError):
    pass


class ShapeError(ConnectorError):
    """The provider answered with something this connector does not understand."""


class NeedsKey(ConnectorError):
    pass


class RateLimited(ConnectorError):
    pass


class Quarantined(ConnectorError):
    pass


def pkg_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "unknown"


def contrastia_version() -> str:
    return pkg_version("contrastia")


class Connector:
    id: str = ""
    route: str = ""

    def __init__(self, store: Store, secrets=None, client: httpx.Client | None = None):
        self.store = store
        self.secrets = secrets  # object with .get(name) -> str | None (the vault)
        self.client = client or httpx.Client(timeout=httpx.Timeout(15.0, connect=8.0), follow_redirects=True)
        self.entry = provider(self.id)

    # -- to implement ------------------------------------------------------
    def fetch_raw(self, subject: str, **params) -> tuple[str, bytes]:
        """Return (request description with no secrets, raw body)."""
        raise NotImplementedError

    def parse(self, subject: str, body: bytes, request: str, retrieved_at: str, raw_ref: str) -> list[Record]:
        raise NotImplementedError

    @property
    def connector_name(self) -> str:
        return f"contrastia {contrastia_version()} {type(self).__name__}"

    # -- shared ------------------------------------------------------------
    def key(self) -> str:
        name = self.entry.get("key")
        if not name:
            return ""
        value = self.secrets.get(name) if self.secrets else None
        if not value:
            raise NeedsKey(f"{name} is not in the vault")
        return value

    def has_key(self) -> bool:
        try:
            self.key()
            return True
        except NeedsKey:
            return False

    def guard(self) -> None:
        if self.id in self.store.quarantined():
            raise Quarantined(self.store.quarantined()[self.id]["reason"])
        limits = self.entry.get("limits") or {}
        now = utcnow()
        windows = {
            "per_second": timedelta(seconds=1),
            "per_minute": timedelta(minutes=1),
            "per_hour": timedelta(hours=1),
            "per_day": timedelta(days=1),
        }
        for name, span in windows.items():
            cap = limits.get(name)
            if cap and self.store.fetches_since(self.id, iso(now - span)) >= cap:
                raise RateLimited(f"{self.entry.get('name', self.id)}: limit of {cap} {name.replace('_', ' ')} reached")

    def get(self, url: str, headers: dict | None = None, params: dict | None = None) -> bytes:
        r = self.client.get(url, headers=headers, params=params)
        if r.status_code == 429:
            raise RateLimited(f"{self.id}: provider answered 429 (too many requests)")
        if r.status_code in (401, 403):
            raise ConnectorError(f"{self.id}: provider refused the request ({r.status_code}); check the key")
        if r.status_code == 404:
            raise ConnectorError(f"{self.id}: not found (404)")
        if r.status_code >= 400:
            raise ConnectorError(f"{self.id}: provider error {r.status_code}")
        return r.content

    @staticmethod
    def load_json(body: bytes):
        try:
            return json.loads(body)
        except (ValueError, UnicodeDecodeError) as e:
            raise ShapeError("response is not JSON") from e

    def run(self, subject: str, **params) -> dict:
        """Fetch, keep raw, parse, store. Never raises: returns a summary the UI can show."""
        started = time.monotonic()
        try:
            self.guard()
            request, body = self.fetch_raw(subject, **params)
        except (NeedsKey, RateLimited, Quarantined) as e:
            return {"provider": self.id, "subject": subject, "ok": False, "error": str(e), "kind": type(e).__name__}
        except (httpx.HTTPError, ConnectorError, OSError) as e:
            msg = _clean_error(e)
            self.store.log_fetch(self.id, subject, False, msg)
            self.store.log_error(f"connector:{self.id}", f"{subject}: {msg}")
            return {"provider": self.id, "subject": subject, "ok": False, "error": msg, "kind": "unavailable"}
        retrieved = iso(utcnow())
        raw_ref = self.store.put_raw(self.id, request, body)
        try:
            records = self.parse(subject, body, request, retrieved, raw_ref)
        except ShapeError as e:
            reason = f"{subject}: {e}"
            self.store.quarantine(self.id, reason)
            self.store.log_fetch(self.id, subject, False, f"quarantined: {e}", raw_ref)
            self.store.log_error(f"connector:{self.id}", f"quarantined: {reason}")
            return {"provider": self.id, "subject": subject, "ok": False, "error": str(e), "kind": "quarantined"}
        except ConnectorError as e:  # the provider answered with a message instead of data
            msg = _clean_error(e)
            self.store.log_fetch(self.id, subject, False, msg, raw_ref)
            self.store.log_error(f"connector:{self.id}", f"{subject}: {msg}")
            return {"provider": self.id, "subject": subject, "ok": False, "error": msg, "kind": "unavailable"}
        counts = self.store.add_records(records)
        self.store.log_fetch(self.id, subject, True, None, raw_ref, len(records))
        return {
            "provider": self.id,
            "subject": subject,
            "ok": True,
            "records": len(records),
            **counts,
            "ms": int((time.monotonic() - started) * 1000),
        }

    def reparse(self, raw_ref: str, subject: str) -> list[Record]:
        """Rebuild records from a cached raw response (used for audits and tests)."""
        info = self.store.raw_info(raw_ref)
        body = self.store.get_raw(raw_ref)
        if not info or body is None:
            raise ConnectorError("raw response not found")
        return self.parse(subject, body, info["request"], info["retrieved_at"], raw_ref)


def _clean_error(e: Exception) -> str:
    """Error text without URLs (they may carry keys)."""
    from ..provenance import redact

    text = redact(str(e)) or type(e).__name__
    if isinstance(e, httpx.TimeoutException):
        return "provider timed out"
    if isinstance(e, httpx.ConnectError):
        return "could not reach the provider (offline?)"
    return text[:300]
