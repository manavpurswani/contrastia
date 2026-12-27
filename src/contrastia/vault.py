"""Encrypted local key vault.

Keys are stored in ``data/vault.enc`` encrypted with Fernet (AES-128-CBC + HMAC-SHA256).
The encryption key comes from, in order:
  1. ``CONTRASTIA_VAULT_PASSPHRASE`` (scrypt-derived; nothing written anywhere), or
  2. the operating system's keychain through ``keyring`` (macOS Keychain, Windows Credential
     Locker, Secret Service on Linux), under the service ``contrastia``, or
  3. where no keychain is usable, a random key file (default ``.secrets/vault.key``, mode 0600,
     gitignored, outside ``data/`` so a copy of the data folder does not carry its key).

``CONTRASTIA_VAULT_BACKEND=file`` forces the key file; ``keyring`` refuses to fall back.
A key file left from an older version is moved into the keychain the first time the keychain
works: written, read back, checked against the vault, and only then deleted.

Values never leave this module except to the connector that needs them. ``names()`` and
``describe()`` exist so the interface can show which keys are present without showing them.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .config import env

KNOWN_KEYS = {
    "FRED_API_KEY": "fred",
    "SEC_USER_AGENT": "sec",
    "MASSIVE_API_KEY": "massive",
    "ALPHAVANTAGE_API_KEY": "alphavantage",
}

# Kept from the project's old name (Meridian): changing it would lock out vaults opened by passphrase.
_SALT = b"meridian-terminal-vault-v1"
KEYRING_SERVICE = "contrastia"


def _usable_keyring():
    """The active keyring backend, or None when it is the fail/null backend or not installed."""
    try:
        import keyring
        from keyring.backends import fail, null
    except Exception:  # noqa: BLE001 - keyring is optional at runtime
        return None
    kr = keyring.get_keyring()
    if isinstance(kr, (fail.Keyring, null.Keyring)):
        return None
    from keyring.backends.chainer import ChainerBackend

    if isinstance(kr, ChainerBackend) and not kr.backends:
        return None
    return kr


class VaultError(RuntimeError):
    pass


class Vault:
    def __init__(self, path: Path, key_file: Path):
        self.path = Path(path)
        self.key_file = Path(key_file)
        self.backend = "file"
        self._fernet = Fernet(self._load_key())

    @property
    def keyring_account(self) -> str:
        """One keychain item per vault file, so two data folders never share or overwrite a key."""
        return "vault-" + hashlib.sha256(str(self.path.resolve()).encode()).hexdigest()[:16]

    def _load_key(self) -> bytes:
        phrase = env("VAULT_PASSPHRASE")
        if phrase:
            self.backend = "passphrase"
            kdf = Scrypt(salt=_SALT, length=32, n=2**15, r=8, p=1)
            return base64.urlsafe_b64encode(kdf.derive(phrase.encode()))
        choice = (env("VAULT_BACKEND") or "auto").lower()
        if choice not in ("auto", "keyring", "file"):
            raise VaultError("CONTRASTIA_VAULT_BACKEND is auto, keyring or file.")
        kr = None if choice == "file" else _usable_keyring()
        if kr is None and choice == "keyring":
            raise VaultError("No usable keychain on this system, and CONTRASTIA_VAULT_BACKEND=keyring.")
        if kr is not None:
            return self._keyring_key(kr)
        return self._file_key()

    def _keyring_key(self, kr) -> bytes:
        self.backend = "keyring"
        acct = self.keyring_account
        stored = kr.get_password(KEYRING_SERVICE, acct)
        if stored:
            return stored.encode()
        if self.key_file.exists():  # move an older key file into the keychain
            key = self.key_file.read_bytes().strip()
            self._check_opens(key)
            kr.set_password(KEYRING_SERVICE, acct, key.decode())
            if (kr.get_password(KEYRING_SERVICE, acct) or "").encode() != key:
                raise VaultError("The keychain did not keep the vault key; the key file was left in place.")
            self.key_file.unlink()
            return key
        if self.path.exists():
            raise VaultError(
                "The vault exists but its key is in neither the keychain nor the key file. "
                "Restore the key, or delete data/vault.enc and add the keys again."
            )
        key = Fernet.generate_key()
        kr.set_password(KEYRING_SERVICE, acct, key.decode())
        return key

    def _check_opens(self, key: bytes) -> None:
        if self.path.exists():
            try:
                Fernet(key).decrypt(self.path.read_bytes())
            except (InvalidToken, ValueError) as e:
                raise VaultError("The key file does not open this vault; nothing was moved.") from e

    def _file_key(self) -> bytes:
        self.backend = "file"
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
