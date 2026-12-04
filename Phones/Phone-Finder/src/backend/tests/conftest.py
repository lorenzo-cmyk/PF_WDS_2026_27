# pylint: disable=wrong-import-position,wrong-import-order
# The order is load-bearing: env vars and the synthetic dataset come before `phonefinder.config`.
import atexit
import datetime as dt
import os
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
# Tests never read the local .env's provider, model or key (it may point at Ollama or a real key): set before
# `phonefinder.config` is imported, and again for every test (see `_isolated_environment`).
os.environ.update(
    PHONE_FINDER_PROVIDER="openrouter", PHONE_FINDER_MODEL="some/model", OPENROUTER_API_KEY="sk-test-fake"
)
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:1/v1"

# The dataset the whole suite reads, built from made-up inputs (tests/synthetic.py), never the real data: it is
# there before `phonefinder.config` is imported, as the API reads its folders at import.
_ROOT = Path(tempfile.mkdtemp(prefix="phonefinder-tests-"))
atexit.register(shutil.rmtree, _ROOT, ignore_errors=True)

from .synthetic import make_inputs  # noqa: E402

_PATHS = make_inputs(_ROOT)
os.environ["PHONE_FINDER_DATA_DIR"] = str(_PATHS["data_dir"])
os.environ["PHONE_FINDER_PRICES_DIR"] = str(_PATHS["prices_dir"])
os.environ["PHONE_FINDER_AMAZON_DIR"] = str(_PATHS["amazon_dir"])  # empty: the extra stays out, everywhere

from phonefinder import catalogue as C  # noqa: E402
from phonefinder.amazon import AmazonSku  # noqa: E402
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
    return C.load(DATA_DIR, PRICES_DIR)


@pytest.fixture(scope="session")
def store(catalogue):
    return DuckStore(catalogue, DATA_DIR)


HERO = "acme_one-101"


@pytest.fixture(scope="session")
def amazon_catalogue(catalogue):
    """The synthetic catalogue with two Amazon.it listings on the hero phone: its 256 GB, and one whose configuration
    is unknown. Nothing else has any."""
    day = dt.date(2026, 11, 24)
    skus = (
        AmazonSku("Acme One Nero", 899.0, "B000000002", "https://www.amazon.it/dp/B000000002", day),
        AmazonSku(
            'Acme One 256 GB: display 6,3" con ProMotion, chip A19',
            949.0,
            "B0FQFJRZNZ",
            "https://www.amazon.it/dp/B0FQFJRZNZ",
            day,
            (8, 256),
        ),
    )
    phones = [replace(p, amazon=skus) if p.rec["slug"] == HERO else p for p in catalogue.phones]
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
