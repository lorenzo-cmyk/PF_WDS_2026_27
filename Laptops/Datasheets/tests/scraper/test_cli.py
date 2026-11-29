"""The command line: arguments, the network stack the flags build, and the exit statuses."""

# pylint: disable=missing-function-docstring  # the test names say what they check
import runpy
import sys

import pytest

from src.scraper import cli
from src.scraper.errors import (
    LiveBlocked,
    Offline,
    ProxiesExhausted,
    Unavailable,
    WaybackRateLimited,
)
from src.scraper.socks5 import Proxy

from .support import FakeTransport


def parse(*argv):
    """Parse a command line."""
    return cli.build_parser().parse_args(list(argv))


def test_global_flags_work_before_or_after_the_command():
    """--offline discover and discover --offline mean the same."""
    for argv in (["--offline", "status"], ["status", "--offline"]):
        assert parse(*argv).offline is True
    assert parse("status").offline is False


def test_a_flag_given_before_the_command_survives_the_commands_own_defaults():
    """The hidden copies of the flags on a command do not reset what came before it."""
    args = parse("--socks5", "a.test", "--no-wayback", "discover", "--refresh")
    assert args.socks5 == "a.test" and args.no_wayback is True and args.refresh is True
    assert parse("discover", "--socks5", "b.test").socks5 == "b.test"


def test_discover_arguments_and_defaults():
    """--refresh is off unless asked for."""
    assert parse("discover").refresh is False
    assert parse("discover", "--refresh").refresh is True


def test_a_command_is_required():
    """No command is a usage error of the parser (status 2)."""
    with pytest.raises(SystemExit) as stop:
        parse()
    assert stop.value.code == 2


def test_the_command_help_does_not_repeat_the_global_flags(capsys):
    """The flags are documented once, on the main parser."""
    with pytest.raises(SystemExit):
        parse("discover", "--help")
    assert "--offline" not in capsys.readouterr().out
    assert "--offline" in cli.build_parser().format_help()


def test_build_net_passes_the_flags_down():
    """The Net reflects --offline, --wayback-only and --no-wayback."""
    net = cli.build_net(parse("--offline", "--no-wayback", "status"))
    assert net.offline and net.no_wayback and not net.wayback_only
    net = cli.build_net(parse("discover", "--wayback-only"))
    assert net.wayback_only and net.live_blocked and not net.offline


def test_contradictory_flags_are_fatal():
    """--wayback-only with --no-wayback makes no sense."""
    with pytest.raises(SystemExit, match="exclude each other"):
        cli.build_net(parse("discover", "--wayback-only", "--no-wayback"))


def test_socks5_builds_the_pool_and_says_which_proxy_is_first(capsys):
    """--socks5 gives the transport a pool, first proxy in use."""
    net = cli.build_net(parse("status", "--socks5", "a.test:1,b.test:2"))
    assert net.transport.pool.current() == Proxy("a.test", 1) and len(net.transport.pool) == 2
    assert "traffic through SOCKS5 proxy a.test:1 (1 of 2)" in capsys.readouterr().err


@pytest.mark.parametrize("spec", ["proxies.txt", "a.test:notaport", "  "])
def test_a_bad_socks5_value_is_fatal_and_named(spec):
    """A missing file, a malformed proxy or an empty value exit with a --socks5 message."""
    with pytest.raises(SystemExit, match="--socks5: "):
        cli.build_net(parse("status", "--socks5", spec))


def test_an_unreadable_socks5_file_is_fatal(tmp_path):
    """A file that cannot be decoded is reported, not a traceback."""
    path = tmp_path / "proxies.txt"
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(SystemExit, match="--socks5: "):
        cli.build_net(parse("status", "--socks5", str(path)))


@pytest.fixture(name="failing")
def failing_fixture(monkeypatch):
    """Make the status command raise what a test says, to see how main() ends the run."""

    def make(error):
        """Install a `status` command that raises `error`."""

        def command(_net, _args):
            """Raise the scripted exception."""
            raise error

        monkeypatch.setitem(cli.COMMANDS, "status", command)

    return make


@pytest.mark.parametrize(
    ("error", "code", "words"),
    [
        (WaybackRateLimited(), 2, "rate-limiting us (HTTP 429)"),
        (ProxiesExhausted(), 2, "Every --socks5 proxy was dropped"),
        (LiveBlocked(), 2, "notebookcheck is blocking us (HTTP 429/403). Saved files are kept"),
        (LiveBlocked("the library index (no wayback capture)"), 2, "403): the library index"),
        (Offline("https://x.test/p"), 3, "--offline: stopped before requesting https://x.test/p"),
        (Unavailable("no source gave a valid file"), 1, "no source gave a valid file"),
        (KeyboardInterrupt(), 130, "Interrupted. Saved files are kept"),
    ],
)
def test_exit_statuses(failing, capsys, error, code, words):
    """Each ending of a run has its message and exit status (README, "Exit status")."""
    failing(error)
    with pytest.raises(SystemExit) as stop:
        cli.main(["status"])
    assert stop.value.code == code
    assert words in capsys.readouterr().err


def test_live_blocked_with_wayback_only_names_the_flag(failing, capsys):
    """With --wayback-only the message does not blame the site."""
    failing(LiveBlocked("the library index (no wayback capture)"))
    with pytest.raises(SystemExit) as stop:
        cli.main(["status", "--wayback-only"])
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert "--wayback-only: the library index" in err and "blocking us" not in err


def test_main_creates_the_data_folder_and_runs_the_command(data, capsys):
    """main() prepares library/, then runs status (files only)."""
    cli.main(["status"])
    assert data.library_dir.is_dir()
    assert "library index: not saved" in capsys.readouterr().err


def test_offline_discover_without_a_saved_page_exits_with_status_3(data, capsys):
    """End to end: --offline never requests; the missing page ends the run with status 3."""
    with pytest.raises(SystemExit) as stop:
        cli.main(["--offline", "discover"])
    assert stop.value.code == 3
    assert "requesting https://www.notebookcheck.net/Sorting-by-manufacturer" in (
        capsys.readouterr().err
    )
    assert not data.page.exists()


def test_the_command_receives_the_net_and_the_arguments(monkeypatch):
    """main() hands the built Net and the parsed arguments to the command."""
    seen = []
    monkeypatch.setitem(cli.COMMANDS, "discover", lambda net, args: seen.append((net, args)))
    cli.main(["discover", "--refresh", "--no-wayback"])
    net, args = seen[0]
    assert net.no_wayback and args.refresh and not isinstance(net.transport, FakeTransport)


def test_running_the_package_as_a_module_calls_main(monkeypatch, capsys):
    """python -m src.scraper status: __main__ runs the command line."""
    monkeypatch.setattr(sys, "argv", ["scraper", "status"])
    runpy.run_module("src.scraper", run_name="__main__")
    assert "library index" in capsys.readouterr().err


def test_pages_arguments_and_defaults():
    args = parse("pages", "a.tsv", "815767", "--limit", "5", "--refresh", "--offline")
    assert args.targets == ["a.tsv", "815767"] and args.limit == 5 and args.refresh is True
    assert args.offline is True
    assert parse("pages", "1").limit is None and parse("pages", "1").refresh is False
    with pytest.raises(SystemExit):  # a target is required: there is no default list
        parse("pages")


@pytest.mark.parametrize("value", ["-1", "0", "x"])
def test_limit_must_be_a_positive_number(value, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.build_parser().parse_args(["pages", "1", "--limit", value])
    assert stop.value.code == 2 and "--limit" in capsys.readouterr().err
    assert cli.build_parser().parse_args(["pages", "1", "--limit", "3"]).limit == 3


def test_a_file_that_cannot_be_written_ends_with_status_1(failing, capsys):
    failing(OSError("disk full"))
    with pytest.raises(SystemExit) as stop:
        cli.main(["status"])
    assert stop.value.code == 1 and "disk full" in capsys.readouterr().err
