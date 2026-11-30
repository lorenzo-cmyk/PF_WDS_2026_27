# pylint: disable=wrong-import-position
import atexit
import os
import shutil
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
# Tests never read the local .env's provider, model or key (it may point at Ollama or a real key): set before
# `laptopfinder.config` is imported, and again for every test (see `_isolated_environment`).
os.environ.update(
    LAPTOP_FINDER_PROVIDER="openrouter",
    LAPTOP_FINDER_MODEL="some/model",
    OPENROUTER_API_KEY="sk-test-fake",
)
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:1/v1"

# The dataset the whole suite reads, built from made-up inputs (tests/synthetic.py), never the real data: it is
# there before `laptopfinder.config` is imported, as the API reads its folder at import.
_ROOT = Path(tempfile.mkdtemp(prefix="laptopfinder-tests-"))
atexit.register(shutil.rmtree, _ROOT, ignore_errors=True)
os.environ["LAPTOP_FINDER_DATA_DIR"] = str(_ROOT / "data")

from laptopfinder import build  # noqa: E402
from laptopfinder import catalogue as C  # noqa: E402
from laptopfinder.store import DuckStore  # noqa: E402

from .synthetic import make_inputs  # noqa: E402

_INPUTS = make_inputs(_ROOT)
build.build(
    _INPUTS["prices_dir"], _INPUTS["pages_file"], _INPUTS["images_dir"], _ROOT / "data", _INPUTS["library_file"]
)


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch):
    monkeypatch.setenv("LAPTOP_FINDER_PROVIDER", "openrouter")
    monkeypatch.setenv("LAPTOP_FINDER_MODEL", "some/model")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-fake")
    monkeypatch.setattr("laptopfinder.config.PROVIDER", "openrouter")
    monkeypatch.setattr("laptopfinder.config.MODEL", "some/model")
    monkeypatch.setattr("laptopfinder.config.OLLAMA_BASE_URL", "http://127.0.0.1:1/v1")


@pytest.fixture(scope="session")
def data_dir():
    return _ROOT / "data"


@pytest.fixture(scope="session")
def catalogue(data_dir):
    return C.load(data_dir)


@pytest.fixture(scope="session")
def store(catalogue, data_dir):
    return DuckStore(catalogue, data_dir)


@pytest.fixture()
def client(monkeypatch):
    """The API in demo mode (no OpenRouter key, and not Ollama from a local .env), lifespan included."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr("laptopfinder.config.PROVIDER", "openrouter")
    monkeypatch.setattr("laptopfinder.config.MODEL", "some/model")
    from app.main import app

    with TestClient(app) as c:
        yield c
