import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "vault"))
sys.path.insert(0, str(ROOT / "gateway"))  # flat imports, same layout as the Lambda zip
sys.path.insert(0, str(ROOT))

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    import investec_client

    for var in ("INVESTEC_SECRET_ARN", "INVESTEC_CLIENT_ID", "INVESTEC_CLIENT_SECRET",
                "INVESTEC_API_KEY", "DEMO_ACCOUNT_ALIAS"):
        monkeypatch.delenv(var, raising=False)
    investec_client._reset_caches()
    yield
    investec_client._reset_caches()


@pytest.fixture
def fake_creds(monkeypatch):
    monkeypatch.setenv("INVESTEC_CLIENT_ID", "test-client")
    monkeypatch.setenv("INVESTEC_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("INVESTEC_API_KEY", "test-api-key")
