# pylint: disable=wrong-import-position
import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from phonefinder import catalogue as C  # noqa: E402
from phonefinder import prices as P  # noqa: E402
from phonefinder.config import DATA_DIR, PRICES_DIR  # noqa: E402
from phonefinder.store import DuckStore  # noqa: E402


@pytest.fixture(scope="session")
def catalogue():
    if not (DATA_DIR / "parsed" / "datasheets.jsonl").exists():
        pytest.skip("no dataset")
    if P.latest_snapshot(PRICES_DIR) is None:
        pytest.skip("no idealo prices")
    return C.load(DATA_DIR, PRICES_DIR)


@pytest.fixture(scope="session")
def store(catalogue):
    return DuckStore(catalogue, DATA_DIR)


@pytest.fixture()
def client(monkeypatch):
    """The API in demo mode (no OpenRouter key, and not Ollama from a local .env), lifespan included."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr("phonefinder.config.PROVIDER", "openrouter")
    monkeypatch.setattr("phonefinder.config.MODEL", "some/model")
    from app.main import app

    with TestClient(app) as c:
        yield c
