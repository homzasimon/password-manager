import pytest

from app.manager import Vault
from app.utils import vault_path


@pytest.fixture
def master():
    return "a sample phrase for tests only"


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("PM_HOME", str(tmp_path / "vaults"))
    monkeypatch.setenv("PM_TIMEOUT", "300")
    monkeypatch.setenv("PM_VAULT", "personal")


@pytest.fixture
def vault(master):
    vault = Vault.create(vault_path("personal"), master)
    yield vault
    vault.lock()
