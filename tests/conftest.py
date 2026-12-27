import keyring
import pytest
from keyring.backend import KeyringBackend

from contrastia.store import Store


class MemoryKeyring(KeyringBackend):
    """In-memory keychain. Every test runs with it, so no test can read or write the real one."""

    priority = 1

    def __init__(self):
        super().__init__()
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.items.get((service, username))

    def set_password(self, service, username, password):
        self.items[(service, username)] = password

    def delete_password(self, service, username):
        self.items.pop((service, username), None)


@pytest.fixture(autouse=True)
def fake_keychain(monkeypatch):
    kr = MemoryKeyring()
    previous = keyring.get_keyring()
    keyring.set_keyring(kr)
    monkeypatch.delenv("CONTRASTIA_VAULT_BACKEND", raising=False)
    monkeypatch.delenv("CONTRASTIA_VAULT_PASSPHRASE", raising=False)
    yield kr
    keyring.set_keyring(previous)


class FakeSecrets:
    def __init__(self, **values):
        self.values = values

    def get(self, name):
        return self.values.get(name)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "m.db", tmp_path / "raw")


@pytest.fixture
def secrets():
    return FakeSecrets(FRED_API_KEY="k-test-fred", SEC_USER_AGENT="Example Research you@example.com", MASSIVE_API_KEY="k-test-massive")
