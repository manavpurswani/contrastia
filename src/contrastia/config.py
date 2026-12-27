"""Paths and settings. Everything lives under one data directory on this machine."""

from __future__ import annotations

import os
import warnings
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

API_HOST = "127.0.0.1"  # never bind to other interfaces
# The project was called Meridian until 2026-12-27. For one release the old MERIDIAN_* variables
# and the old database file name still work, with a warning; remove both shims after that.
_OLD_ENV_PREFIX = "MERIDIAN_"
_OLD_DB_NAME = "meridian.db"


def env(name: str, default: str | None = None) -> str | None:
    """Read CONTRASTIA_<name>, falling back to the deprecated MERIDIAN_<name> with a warning."""
    value = os.environ.get("CONTRASTIA_" + name)
    if value is not None:
        return value
    old = os.environ.get(_OLD_ENV_PREFIX + name)
    if old is not None:
        warnings.warn(
            f"{_OLD_ENV_PREFIX}{name} is deprecated; rename it to CONTRASTIA_{name}. "
            "The old name stops working in the next release.",
            FutureWarning,
            stacklevel=2,
        )
        return old
    return default


def _move_old_db(workspace_dir: Path) -> None:
    old, new = workspace_dir / _OLD_DB_NAME, workspace_dir / "contrastia.db"
    if old.exists() and not new.exists():
        for suffix in ("", "-wal", "-shm"):
            src = old.with_name(old.name + suffix)
            if src.exists():
                src.rename(new.with_name(new.name + suffix))


API_PORT = int(env("PORT", "4480"))

WORKSPACES = ("live", "sample")


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    workspace: str
    vault_key_file: Path
    engine_url: str | None

    @property
    def workspace_dir(self) -> Path:
        return self.data_dir / self.workspace

    @property
    def db_path(self) -> Path:
        return self.workspace_dir / "contrastia.db"

    @property
    def raw_dir(self) -> Path:
        return self.workspace_dir / "raw"

    @property
    def books_dir(self) -> Path:
        return self.workspace_dir / "books"

    @property
    def vault_path(self) -> Path:
        return self.data_dir / "vault.enc"


def load_settings(workspace: str | None = None, data_dir: str | os.PathLike | None = None) -> Settings:
    ws = workspace or env("WORKSPACE", "live")
    if ws not in WORKSPACES:
        raise ValueError(f"unknown workspace {ws!r}; use one of {WORKSPACES}")
    base = Path(data_dir or env("DATA_DIR") or REPO_ROOT / "data").resolve()
    key_file = Path(env("VAULT_KEY_FILE") or REPO_ROOT / ".secrets" / "vault.key").resolve()
    engine = env("ENGINE_URL") or None
    _move_old_db(base / ws)
    return Settings(data_dir=base, workspace=ws, vault_key_file=key_file, engine_url=engine)
