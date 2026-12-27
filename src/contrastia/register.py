"""The provider register: terms, limits and state for every source."""

from __future__ import annotations

from datetime import timedelta
from functools import lru_cache
from importlib.resources import files

import yaml


@lru_cache(maxsize=1)
def load_register() -> list[dict]:
    text = (files("contrastia") / "providers.yaml").read_text(encoding="utf-8")
    entries = yaml.safe_load(text)
    for e in entries:
        e.setdefault("limits", {})
        e.setdefault("key", None)
        e.setdefault("max_age_hours", 30)
        e["checked"] = str(e.get("checked", ""))
    return entries


def provider(pid: str) -> dict:
    for e in load_register():
        if e["id"] == pid:
            return e
    if pid == "derived":
        return {"id": "derived", "name": "Computed here", "state": "enabled", "redistribution": "attribution", "max_age_hours": 30, "limits": {}, "key": None}
    raise KeyError(pid)


def max_age(pid: str) -> timedelta:
    try:
        return timedelta(hours=float(provider(pid).get("max_age_hours", 30)))
    except KeyError:
        return timedelta(hours=30)


def restrictive(pid: str) -> bool:
    """True when the provider's terms do not allow passing the data on."""
    try:
        return provider(pid).get("redistribution") in ("none", "personal-only", "unknown")
    except KeyError:
        return True
