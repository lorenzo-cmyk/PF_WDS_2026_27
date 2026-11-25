"""Fixtures of the scraper tests: a throw-away data folder, a clock that never waits, and a
Net over a scripted transport. Nothing reaches the network or the real `data/` folder."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.scraper import cli, combos, config, discover, fetch, status, store, transport
from src.scraper.net import Net

# the autouse network guard lives in support.py (shared with the proxycheck tests)
from .support import FakeClock, FakeTransport
from .support import block_network_fixture, stderr_logging_fixture  # pylint: disable=unused-import

# every module that imported a path from config.py by name: they all get the temporary one
PATH_MODULES = (config, cli, combos, discover, fetch, status, store)


@pytest.fixture(name="clock", autouse=True)
def clock_fixture(monkeypatch):
    """Replace the transport's time and random jitter: sleeping is recorded, not done."""
    fake = FakeClock()
    monkeypatch.setattr(transport, "time", fake)
    monkeypatch.setattr(transport, "uniform", lambda low, high: low)
    return fake


@pytest.fixture(name="data", autouse=True)
def data_fixture(tmp_path, monkeypatch):
    """A temporary `data/` folder; every path the scraper knows points into it, in every test
    (so that no test can read or write the real, git-ignored one)."""
    root = tmp_path / "data"
    paths = {
        "DATA": root,
        "PHONES_DIR": root / "phones",
        "IMAGES_DIR": root / "images",
        "LISTINGS_DIR": root / "listings",
        "COMBOS_DIR": root / "combos",
        "PHONES_TSV": root / "phones.tsv",
        "FAILED_TSV": root / "failed.tsv",
    }
    for module in PATH_MODULES:
        for name, value in paths.items():
            if hasattr(module, name):
                monkeypatch.setattr(module, name, value)
    # read_tsv() and write_tsv() bind their default path when they are defined
    monkeypatch.setattr(store.read_tsv, "__defaults__", (paths["PHONES_TSV"],))
    monkeypatch.setattr(store.write_tsv, "__defaults__", (paths["PHONES_TSV"],))
    return SimpleNamespace(root=root, **{k.lower(): v for k, v in paths.items()})


@pytest.fixture(name="site")
def site_fixture():
    """The scripted transport: tests add routes to it."""
    return FakeTransport()


@pytest.fixture(name="net")
def net_fixture(site):
    """A Net over the scripted transport, with the default policy."""
    return Net(site)
