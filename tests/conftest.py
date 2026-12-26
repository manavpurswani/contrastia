import pytest

from meridian.store import Store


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
