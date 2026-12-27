"""Read-only interface to the research engine (attest-engine). Contract version 1.

The terminal only ever reads. The HTTP client below has no method that can send anything
but GET, and it refuses any engine address that is not on this machine. See
docs/ENGINE-CONTRACT.md for the full contract the engine must expose.
"""

from __future__ import annotations

import ipaddress
from typing import Protocol
from urllib.parse import urlparse

import httpx

CONTRACT_VERSION = "1"
LABELS = ("confirmed", "neutral", "contradicted", "not_evaluated")
MIN_SAMPLE = 10  # label history with fewer outcomes shows the count only


class EngineReader(Protocol):
    name: str

    def health(self) -> dict: ...
    def ideas(self, book: str | None = None) -> list[dict]: ...
    def idea(self, idea_id: str) -> dict | None: ...
    def label_history(self, book: str | None = None) -> list[dict]: ...
    def evidence(self, entity: str | None = None, place: str | None = None, start: str | None = None, end: str | None = None) -> list[dict]: ...
    def snapshot(self, snapshot_id: str) -> dict | None: ...
    def ledger(self, since: str | None = None) -> list[dict]: ...
    def changes(self, since: str | None = None) -> list[dict]: ...
    def snapshot_for(self, subject: str) -> str | None: ...


class EngineError(RuntimeError):
    pass


def _is_local(url: str) -> bool:
    host = urlparse(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class HttpEngine:
    """GET-only client for an engine running on this machine."""

    name = "attest-engine"

    def __init__(self, base_url: str, client: httpx.Client | None = None):
        if not _is_local(base_url):
            raise EngineError("The engine address must be on this machine (localhost or 127.0.0.1).")
        self.base = base_url.rstrip("/")
        self.client = client or httpx.Client(timeout=5.0)

    def _get(self, path: str, **params):
        params = {k: v for k, v in params.items() if v is not None}
        try:
            r = self.client.get(f"{self.base}{path}", params=params)
        except httpx.HTTPError as e:
            raise EngineError(f"engine unreachable: {type(e).__name__}") from None
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise EngineError(f"engine answered {r.status_code}")
        return r.json()

    def health(self):
        h = self._get("/v1/health") or {}
        if str(h.get("contract")) != CONTRACT_VERSION:
            raise EngineError(f"engine speaks contract {h.get('contract')!r}; this terminal reads contract {CONTRACT_VERSION}")
        return h

    def ideas(self, book=None):
        return self._get("/v1/ideas", book=book) or []

    def idea(self, idea_id):
        return self._get(f"/v1/ideas/{idea_id}")

    def label_history(self, book=None):
        return self._get("/v1/label-stats", book=book) or []

    def evidence(self, entity=None, place=None, start=None, end=None):
        return self._get("/v1/evidence", entity=entity, place=place, start=start, end=end) or []

    def snapshot(self, snapshot_id):
        return self._get(f"/v1/evidence/snapshots/{snapshot_id}")

    def ledger(self, since=None):
        return self._get("/v1/ledger", since=since) or []

    def changes(self, since=None):
        return self._get("/v1/changes", since=since) or []

    def snapshot_for(self, subject):
        r = self._get("/v1/evidence/snapshots/latest", subject=subject)
        return r.get("snapshot_id") if r else None


def connect(settings, use_fake: bool) -> EngineReader | None:
    """The engine if configured, the invented fake if asked for, otherwise None (absent)."""
    if settings.engine_url:
        return HttpEngine(settings.engine_url)
    if use_fake:
        from .fake import FakeEngine

        return FakeEngine()
    return None
