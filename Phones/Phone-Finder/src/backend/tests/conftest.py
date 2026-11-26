# pylint: disable=wrong-import-position
import datetime as dt
import os
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
# Tests never read the local .env's provider, model or key (it may point at Ollama or a real key): set before
# `phonefinder.config` is imported, and again for every test (see `_isolated_environment`).
os.environ.update(
    PHONE_FINDER_PROVIDER="openrouter", PHONE_FINDER_MODEL="some/model", OPENROUTER_API_KEY="sk-test-fake"
)
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:1/v1"

from phonefinder import catalogue as C  # noqa: E402
from phonefinder.amazon import AmazonSku  # noqa: E402
from phonefinder import prices as P  # noqa: E402
from phonefinder.config import DATA_DIR, PRICES_DIR  # noqa: E402
from phonefinder.store import DuckStore  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch):
    monkeypatch.setenv("PHONE_FINDER_PROVIDER", "openrouter")
    monkeypatch.setenv("PHONE_FINDER_MODEL", "some/model")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-fake")
    monkeypatch.setattr("phonefinder.config.PROVIDER", "openrouter")
    monkeypatch.setattr("phonefinder.config.MODEL", "some/model")
    monkeypatch.setattr("phonefinder.config.OLLAMA_BASE_URL", "http://127.0.0.1:1/v1")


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


IPHONE_17 = "apple_iphone_17-14050"


@pytest.fixture(scope="session")
def amazon_catalogue(catalogue):
    """The real catalogue with two Amazon.it listings on the iPhone 17: its 256 GB, and one whose configuration is
    unknown. Nothing else has any."""
    day = dt.date(2026, 11, 24)
    skus = (
        AmazonSku("Apple iPhone 17 Nero", 899.0, "B000000002", "https://www.amazon.it/dp/B000000002", day),
        AmazonSku(
            'Apple iPhone 17 256 GB: display 6,3" con ProMotion, chip A19',
            949.0,
            "B0FQFJRZNZ",
            "https://www.amazon.it/dp/B0FQFJRZNZ",
            day,
            (8, 256),
        ),
    )
    phones = [replace(p, amazon=skus) if p.rec["slug"] == IPHONE_17 else p for p in catalogue.phones]
    return replace(catalogue, phones=phones, by_slug={p.rec["slug"]: p for p in phones})


@pytest.fixture(scope="session")
def amazon_store(amazon_catalogue):
    return DuckStore(amazon_catalogue, DATA_DIR)


@pytest.fixture()
def client(monkeypatch):
    """The API in demo mode (no OpenRouter key, and not Ollama from a local .env), lifespan included."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr("phonefinder.config.PROVIDER", "openrouter")
    monkeypatch.setattr("phonefinder.config.MODEL", "some/model")
    from app.main import app

    with TestClient(app) as c:
        yield c
