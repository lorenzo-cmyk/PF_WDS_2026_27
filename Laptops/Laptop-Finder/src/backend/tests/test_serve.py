"""The no-flags start: default host and port, and what the .env changes."""

import runpy
import socket
from unittest import mock

import pytest

from app import serve


def test_default_host_is_the_ipv6_loopback_when_it_can_be_bound():
    with mock.patch.object(serve.socket, "socket") as sock:
        assert serve.default_host() == "::1"
    sock.return_value.__enter__.return_value.bind.assert_called_once_with(("::1", 0))


def test_default_host_falls_back_to_ipv4_without_ipv6():
    with mock.patch.object(serve.socket, "socket", side_effect=OSError("no IPv6")):
        assert serve.default_host() == "127.0.0.1"
    with mock.patch.object(serve.socket, "socket") as sock:
        sock.return_value.__enter__.return_value.bind.side_effect = OSError("cannot assign")
        assert serve.default_host() == "127.0.0.1"


def test_default_host_probes_the_real_machine():
    assert serve.default_host() in ("::1", "127.0.0.1")
    assert serve.socket is socket


def test_main_with_no_settings_uses_the_defaults(monkeypatch):
    monkeypatch.delenv("LAPTOP_FINDER_API_HOST", raising=False)
    monkeypatch.delenv("LAPTOP_FINDER_API_PORT", raising=False)
    with (
        mock.patch.object(serve.uvicorn, "run") as run,
        mock.patch.object(serve, "default_host", return_value="::1"),
    ):
        serve.main()
    run.assert_called_once_with("app.main:app", host="::1", port=8085)


def test_main_takes_host_and_port_from_the_environment(monkeypatch):
    monkeypatch.setenv("LAPTOP_FINDER_API_HOST", "0.0.0.0")
    monkeypatch.setenv("LAPTOP_FINDER_API_PORT", "9000")
    with mock.patch.object(serve.uvicorn, "run") as run:
        serve.main()
    run.assert_called_once_with("app.main:app", host="0.0.0.0", port=9000)


def test_empty_settings_count_as_unset(monkeypatch):
    monkeypatch.setenv("LAPTOP_FINDER_API_HOST", "")
    monkeypatch.setenv("LAPTOP_FINDER_API_PORT", "")
    with (
        mock.patch.object(serve.uvicorn, "run") as run,
        mock.patch.object(serve, "default_host", return_value="::1"),
    ):
        serve.main()
    run.assert_called_once_with("app.main:app", host="::1", port=8085)


@pytest.mark.filterwarnings("ignore:.*found in sys.modules")
def test_running_the_module_starts_the_server(monkeypatch):
    monkeypatch.setenv("LAPTOP_FINDER_API_HOST", "127.0.0.1")
    with mock.patch("uvicorn.run") as run:
        runpy.run_module("app.serve", run_name="__main__")
    assert run.call_args.kwargs["host"] == "127.0.0.1"


@pytest.mark.parametrize("port", ["abc", "0", "70000", "-1", "80.5"])
def test_a_bad_port_stops_with_a_plain_message(monkeypatch, port):
    monkeypatch.setenv("LAPTOP_FINDER_API_PORT", port)
    with (
        mock.patch.object(serve.uvicorn, "run") as run,
        pytest.raises(SystemExit, match="LAPTOP_FINDER_API_PORT"),
    ):
        serve.main()
    run.assert_not_called()
