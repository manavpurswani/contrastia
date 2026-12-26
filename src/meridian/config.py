"""Paths and settings. Everything lives under one data directory on this machine."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

API_HOST = "127.0.0.1"  # never bind to other interfaces
API_PORT = int(os.environ.get("MERIDIAN_PORT", "4480"))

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
        return self.workspace_dir / "meridian.db"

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
    ws = workspace or os.environ.get("MERIDIAN_WORKSPACE", "live")
    if ws not in WORKSPACES:
        raise ValueError(f"unknown workspace {ws!r}; use one of {WORKSPACES}")
    base = Path(data_dir or os.environ.get("MERIDIAN_DATA_DIR", REPO_ROOT / "data")).resolve()
    key_file = Path(os.environ.get("MERIDIAN_VAULT_KEY_FILE", REPO_ROOT / ".secrets" / "vault.key")).resolve()
    engine = os.environ.get("MERIDIAN_ENGINE_URL") or None
    return Settings(data_dir=base, workspace=ws, vault_key_file=key_file, engine_url=engine)
