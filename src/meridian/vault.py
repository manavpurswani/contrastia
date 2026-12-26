"""Encrypted local key vault.

Keys are stored in ``data/vault.enc`` encrypted with Fernet (AES-128-CBC + HMAC-SHA256).
The encryption key comes from, in order:
  1. ``MERIDIAN_VAULT_PASSPHRASE`` (scrypt-derived; nothing written to disk), or
  2. a random key file (default ``.secrets/vault.key``, mode 0600, gitignored, outside ``data/``
     so a copy of the data folder does not carry the key that opens it).

Values never leave this module except to the connector that needs them. ``names()`` and
``describe()`` exist so the interface can show which keys are present without showing them.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

KNOWN_KEYS = {
    "FRED_API_KEY": "fred",
    "SEC_USER_AGENT": "sec",
    "MASSIVE_API_KEY": "massive",
    "ALPHAVANTAGE_API_KEY": "alphavantage",
}

_SALT = b"meridian-terminal-vault-v1"


class VaultError(RuntimeError):
    pass


class Vault:
    def __init__(self, path: Path, key_file: Path):
        self.path = Path(path)
        self.key_file = Path(key_file)
        self._fernet = Fernet(self._load_key())

    def _load_key(self) -> bytes:
        phrase = os.environ.get("MERIDIAN_VAULT_PASSPHRASE")
        if phrase:
            kdf = Scrypt(salt=_SALT, length=32, n=2**15, r=8, p=1)
            return base64.urlsafe_b64encode(kdf.derive(phrase.encode()))
        if self.key_file.exists():
            return self.key_file.read_bytes().strip()
        self.key_file.parent.mkdir(parents=True, exist_ok=True)
        key = Fernet.generate_key()
        fd = os.open(self.key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key)
        return key

    def _read(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self._fernet.decrypt(self.path.read_bytes()))
        except InvalidToken as e:
            raise VaultError("The vault could not be opened with this key.") from e

    def _write(self, data: dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(self._fernet.encrypt(json.dumps(data).encode()))
        os.replace(tmp, self.path)

    def get(self, name: str) -> str | None:
        return self._read().get(name) or None

    def set(self, name: str, value: str) -> None:
        if not value or not value.strip():
            raise VaultError("Empty value")
        data = self._read()
        data[name] = value.strip()
        self._write(data)

    def delete(self, name: str) -> bool:
        data = self._read()
        if name in data:
            del data[name]
            self._write(data)
            return True
        return False

    def names(self) -> list[str]:
        return sorted(self._read().keys())

    def describe(self) -> list[dict]:
        present = set(self.names())
        return [
            {"name": k, "provider": p, "present": k in present}
            for k, p in KNOWN_KEYS.items()
        ]

    def import_env(self, env_path: Path) -> list[str]:
        """Copy known keys from a .env file into the vault. Returns the names imported, never values."""
        from dotenv import dotenv_values

        if not Path(env_path).exists():
            return []
        values = dotenv_values(env_path)
        data = self._read()
        imported = []
        for name in KNOWN_KEYS:
            v = (values.get(name) or "").strip()
            if v and data.get(name) != v:
                data[name] = v
                imported.append(name)
        if imported:
            self._write(data)
        return imported
