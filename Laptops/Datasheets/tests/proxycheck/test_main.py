"""The `uv run python -m src.proxycheck` command line: what it keeps, writes and says."""

import argparse
import runpy
import sys
from contextlib import nullcontext

import pytest

from src.proxycheck import __main__ as cli
from src.proxycheck import check
from src.scraper.socks5 import Proxy

from ..scraper.fake_socks import FakeSocks5Server
from ..scraper.support import closed_port


def run(monkeypatch, *argv):
    """Run main() with the given command line; return its status."""
    monkeypatch.setattr(sys, "argv", ["proxycheck", *map(str, argv)])
    return cli.main()


def write_list(tmp_path, *lines, name="proxies.txt"):
    """Write a proxy list and return its path."""
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("www.notebookcheck.net", ("www.notebookcheck.net", 443)),
        ("example.test:8443", ("example.test", 8443)),
        ("203.0.113.5:1", ("203.0.113.5", 1)),
    ],
)
def test_parse_target(value, expected):
    """host[:port], the port defaulting to 443."""
    assert cli.parse_target(value) == expected


@pytest.mark.parametrize("value", [":443", "host:0", "host:65536", "host:https", "host:"])
def test_parse_target_rejects_bad_values(value):
    """An empty host or a port that is not 1-65535 is an argument error."""
    with pytest.raises(argparse.ArgumentTypeError, match="not a host"):
        cli.parse_target(value)


def test_parser_defaults_come_from_the_check():
    """The command line starts from the check's own constants."""
    args = cli.build_parser().parse_args(["list.txt"])
    assert args.timeout == check.TIMEOUT == 2.5
    assert args.tls_timeout == check.TLS_TIMEOUT == 10
    assert args.batch == check.BATCH == 256
    assert args.target == check.TARGET and args.output is None and args.tcp_only is False


def test_parser_options():
    """The short and long spellings of the options."""
    args = cli.build_parser().parse_args(
        [
            "l.txt",
            "-o",
            "out.txt",
            "-t",
            "1",
            "--tls-timeout",
            "4",
            "-b",
            "8",
            "--tcp-only",
            "--target",
            "x.test:444",
        ]
    )
    assert (str(args.output), args.timeout, args.tls_timeout, args.batch) == ("out.txt", 1, 4, 8)
    assert args.target == ("x.test", 444) and args.tcp_only


def test_a_bad_target_is_a_usage_error(monkeypatch, tmp_path):
    """argparse rejects it with status 2."""
    with pytest.raises(SystemExit) as stop:
        run(monkeypatch, write_list(tmp_path, "a.test"), "--target", "x:0")
    assert stop.value.code == 2


def test_summary_says_where_the_others_stopped():
    """The one-liner: passed of checked, the steps, lines kept, malformed lines, destination."""
    results = {Proxy("a"): "ok", Proxy("b"): "tcp", Proxy("c"): "tls-cert", Proxy("d"): "tcp"}
    out = cli.summary(results, kept=3, total=6, malformed=2, out="alive.txt")
    assert out == (
        "1 of 4 proxies passed (stopped: 2 at tcp, 1 at tls-cert); 3 of 6 lines kept; "
        "2 malformed lines dropped -> alive.txt"
    )


def test_summary_when_everything_passes():
    """No 'stopped' part and no malformed part."""
    results = {Proxy("a"): "ok", Proxy("b"): "ok"}
    assert cli.summary(results, 2, 2, 0, "x") == "2 of 2 proxies passed; 2 of 2 lines kept -> x"


@pytest.mark.parametrize("options", [["-b", "0"], ["-t", "0"], ["--tls-timeout", "-1"]])
def test_invalid_numbers_are_refused(monkeypatch, tmp_path, options):
    """The batch size and the timeouts must be positive."""
    with pytest.raises(SystemExit, match="--batch must be at least 1, the timeouts positive"):
        run(monkeypatch, write_list(tmp_path, "a.test"), *options)


def test_an_unreadable_list_is_reported(monkeypatch, tmp_path):
    """A missing file is a message, not a traceback."""
    with pytest.raises(SystemExit, match="cannot read .*nope.txt: No such file"):
        run(monkeypatch, tmp_path / "nope.txt")


def test_a_list_without_proxies_is_refused(monkeypatch, tmp_path):
    """Only comments, blanks and malformed lines: nothing to check."""
    path = write_list(tmp_path, "# nothing", "", "garbage line")
    with pytest.raises(SystemExit, match="no proxy found in"):
        run(monkeypatch, path)
    assert path.read_text(encoding="utf-8") == "# nothing\n\ngarbage line\n"


def test_when_no_proxy_passes_nothing_is_written(monkeypatch, tmp_path):
    """A list of dead proxies is left alone, so a bad run cannot empty it."""
    path = write_list(tmp_path, f"127.0.0.1:{closed_port()}")
    original = path.read_text(encoding="utf-8")
    with pytest.raises(SystemExit) as stop:
        run(monkeypatch, path, "--tcp-only", "-o", tmp_path / "out.txt")
    assert "no proxy passed: nothing written" in str(stop.value)
    assert "0 of 1 proxies passed (stopped: 1 at tcp)" in str(stop.value)
    assert path.read_text(encoding="utf-8") == original
    assert not (tmp_path / "out.txt").exists()


def test_the_list_is_rewritten_in_place_keeping_comments_and_the_proxies_that_pass(
    monkeypatch, tmp_path, capsys
):
    """Comments, blanks and the working proxies' own lines (scheme and all) stay; dead and
    malformed ones go; a proxy listed twice is checked once and kept twice."""
    with FakeSocks5Server() as alive:
        port = alive.port
        path = write_list(
            tmp_path,
            "# my list",
            "",
            f"socks5://127.0.0.1:{port}",
            f"127.0.0.1:{closed_port()}",
            "not a proxy!!",
            f"127.0.0.1:{port}",
        )
        assert run(monkeypatch, path, "--tcp-only") == 0
    assert path.read_text(encoding="utf-8").splitlines() == [
        "# my list",
        "",
        f"socks5://127.0.0.1:{port}",
        f"127.0.0.1:{port}",
    ]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["proxies.txt"]  # no .part left
    err = capsys.readouterr().err
    assert "1 of 2 proxies passed (stopped: 1 at tcp); 2 of 4 lines kept" in err
    assert f"1 malformed lines dropped -> {path}" in err


def test_output_option_leaves_the_original_untouched(monkeypatch, tmp_path):
    """-o writes the survivors elsewhere."""
    with FakeSocks5Server() as alive:
        path = write_list(tmp_path, f"127.0.0.1:{alive.port}", f"127.0.0.1:{closed_port()}")
        original = path.read_text(encoding="utf-8")
        assert run(monkeypatch, path, "--tcp-only", "-o", tmp_path / "alive.txt") == 0
    assert path.read_text(encoding="utf-8") == original
    assert (tmp_path / "alive.txt").read_text(encoding="utf-8") == f"127.0.0.1:{alive.port}\n"


def test_the_full_check_with_a_target_and_timeouts(monkeypatch, tmp_path):
    """Without --tcp-only the tunnel goes to --target and the TLS step decides."""
    context_hosts = []

    class Context:
        """A TLS context that accepts everyone."""

        def wrap_socket(self, _sock, server_hostname=None):
            """Record the name and pass."""
            context_hosts.append(server_hostname)
            return nullcontext()

    monkeypatch.setattr(check, "tls_context", Context)
    with FakeSocks5Server() as good, FakeSocks5Server(connect_reply=5) as refusing:
        path = write_list(tmp_path, good.proxy.name, refusing.proxy.name)
        assert run(monkeypatch, path, "--target", "example.test:8443", "-t", "2") == 0
    assert path.read_text(encoding="utf-8") == f"{good.proxy.name}\n"
    assert good.targets == [("example.test", 8443)] and context_hosts == ["example.test"]


def test_the_options_reach_the_check(monkeypatch, tmp_path):
    """Batch size, timeouts, target and --tcp-only are passed on as given."""
    calls = []

    def fake(proxies, batch, **options):
        """Record the call and let every proxy pass."""
        calls.append((len(proxies), batch, options))
        return {p: "ok" for p in proxies}

    monkeypatch.setattr(cli, "check_all", fake)
    path = write_list(tmp_path, "a.test:1", "b.test:2")
    run(monkeypatch, path, "-b", "7", "-t", "1.5", "--tls-timeout", "3", "--target", "x.test")
    assert calls == [
        (
            2,
            7,
            {
                "target": ("x.test", 443),
                "timeout": 1.5,
                "tls_timeout": 3.0,
                "tcp_only": False,
                "fetch": None,
                "fetch_timeout": check.FETCH_TIMEOUT,
            },
        )
    ]


def test_running_the_module_exits_with_the_status_of_main(monkeypatch, tmp_path):
    """python -m src.proxycheck FILE: the process exit status is main()'s."""
    with FakeSocks5Server() as alive:
        path = write_list(tmp_path, f"127.0.0.1:{alive.port}")
        monkeypatch.setattr(sys, "argv", ["proxycheck", str(path), "--tcp-only"])
        monkeypatch.delitem(sys.modules, "src.proxycheck.__main__")  # run it afresh as __main__
        with pytest.raises(SystemExit) as stop:
            runpy.run_module("src.proxycheck", run_name="__main__")
    assert stop.value.code == 0


URL = "https://www.notebookcheck.net/Acemagic-AX15.815767.0.html"


def test_parse_fetch_wants_the_https_address_of_a_notebook_page():
    """Parse fetch wants the https address of a notebook page."""
    assert cli.parse_fetch(URL) == URL
    for value in (
        "http://www.notebookcheck.net/Acemagic-AX15.815767.0.html",
        "https://www.notebookcheck.net/Sorting-by-manufacturer.html",
        "815767",
        "https:///x.1.0.html",
    ):
        with pytest.raises(argparse.ArgumentTypeError, match="notebook's page"):
            cli.parse_fetch(value)


def test_fetch_is_off_by_default_and_has_its_own_timeout():
    """Fetch is off by default and has its own timeout."""
    args = cli.build_parser().parse_args(["list.txt"])
    assert args.fetch is None and args.fetch_timeout == check.FETCH_TIMEOUT
    args = cli.build_parser().parse_args(["list.txt", "--fetch", URL, "--fetch-timeout", "5"])
    assert args.fetch == URL and args.fetch_timeout == 5


def test_fetch_checks_the_page_through_the_proxies_that_pass_and_tunnels_to_its_host(
    monkeypatch, tmp_path, capsys
):
    """Fetch checks the page through the proxies that pass and tunnels to its host."""
    seen = {}

    def fake_check_all(proxies, _batch, **options):
        seen.update(options)
        return {proxies[0]: "ok", proxies[1]: "page"}

    monkeypatch.setattr(cli, "check_all", fake_check_all)
    path = write_list(tmp_path, "a.test:1", "b.test:2")
    out = tmp_path / "valid.txt"
    assert run(monkeypatch, path, "-o", out, "--fetch", URL) == 0
    assert seen["fetch"] == URL and seen["target"] == ("www.notebookcheck.net", 443)
    assert out.read_text(encoding="utf-8") == "a.test:1\n"
    assert "1 at page" in capsys.readouterr().err


def test_fetch_and_tcp_only_exclude_each_other(monkeypatch, tmp_path):
    """Fetch and tcp only exclude each other."""
    with pytest.raises(SystemExit, match="exclude each other"):
        run(monkeypatch, write_list(tmp_path, "a.test:1"), "--fetch", URL, "--tcp-only")
