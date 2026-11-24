"""--socks5 values: reading one proxy, reading a list or a file, and the pool that uses them
one at a time."""

from pathlib import Path

import pytest

from src.scraper.config import SOCKS_FAILS
from src.scraper.socks5 import DEFAULT_PORT, Proxy, ProxyPool, load_proxies


@pytest.mark.parametrize(
    ("line", "host", "port", "auth"),
    [
        ("proxy.test", "proxy.test", DEFAULT_PORT, ""),
        ("proxy.test:9050", "proxy.test", 9050, ""),
        ("203.0.113.7:1", "203.0.113.7", 1, ""),
        ("bob:secret@proxy.test:9050", "proxy.test", 9050, "bob:secret"),
        ("bob:@proxy.test", "proxy.test", DEFAULT_PORT, "bob:"),
        ("bob:p@ss@proxy.test", "proxy.test", DEFAULT_PORT, "bob:p@ss"),
        ("[::1]:1081", "::1", 1081, ""),
        ("[2001:db8::2]", "2001:db8::2", DEFAULT_PORT, ""),
        ("2001:db8::3", "2001:db8::3", DEFAULT_PORT, ""),  # a bare IPv6 address has no port
        ("a_b.c-d.test:65535", "a_b.c-d.test", 65535, ""),
        ("proxy.test.:80", "proxy.test.", 80, ""),
    ],
)
def test_parse_proxy(line, host, port, auth):
    """`[user:pass@]host[:port]` in all its forms; the port defaults to 1080."""
    assert Proxy.parse(line) == Proxy(host, port, auth)


@pytest.mark.parametrize(
    "line",
    [
        "",
        "proxy.test:0",
        "proxy.test:65536",
        "proxy.test:http",
        "proxy.test:",
        "bad host:1080",
        "a..b:1080",
        "-lead.test:1080",
        "no/slash:1080",
        "[::1]:x",
        "[::1",  # unbalanced bracket
        "[proxy.test]:9",  # brackets are for IPv6 addresses
        "[1.2.3.4]:9",
        ("x" * 64) + ".test",  # a 64-character label
        "a." * 130 + "b",  # a name over 253 characters
        "u" * 256 + ":p@proxy.test",
        "u:" + "p" * 256 + "@proxy.test",
        "h" * 255 + ":1",
    ],
)
def test_parse_rejects_what_is_not_a_proxy(line):
    """Malformed hosts, ports and over-long fields raise ValueError."""
    with pytest.raises(ValueError):
        Proxy.parse(line)


def test_parse_accepts_fields_of_exactly_255_bytes():
    """The one-byte length of SOCKS5 allows 255."""
    proxy = Proxy.parse("u" * 255 + ":" + "p" * 255 + "@proxy.test")
    assert proxy.credentials == ("u" * 255, "p" * 255)


def test_proxy_name_and_credentials():
    """Messages name the proxy host:port (IPv6 in brackets); credentials split at one colon."""
    assert Proxy("proxy.test", 9).name == "proxy.test:9"
    assert Proxy("::1", 9).name == "[::1]:9"
    assert Proxy("h", 1, "bob:se:cret").credentials == ("bob", "se:cret")
    assert Proxy("h", 1).credentials == ("", "")


def test_load_from_a_file_with_comments_blank_lines_and_schemes(tmp_path):
    """One proxy per line; comments, blanks and a scheme:// prefix are tolerated."""
    path = tmp_path / "proxies.txt"
    path.write_text(
        "# my proxies\n\n  a.test:1\nsocks5://b.test:2\n   # indented comment\n"
        "socks5h://u:p@c.test\n",
        encoding="utf-8",
    )
    assert load_proxies(str(path)) == [
        Proxy("a.test", 1),
        Proxy("b.test", 2),
        Proxy("c.test", DEFAULT_PORT, "u:p"),
    ]


def test_a_scheme_in_capitals_is_ignored_too():
    """'SOCKS5://' (an exported list) is a scheme like 'socks5://', not a malformed proxy."""
    assert load_proxies("SOCKS5://b.test:2, Socks5h://u:p@c.test") == [
        Proxy("b.test", 2),
        Proxy("c.test", DEFAULT_PORT, "u:p"),
    ]


@pytest.mark.parametrize("separator", [",", " ", ", ", "\n", " ,  "])
def test_load_from_a_list(separator):
    """A comma/space-separated list works, whatever the spacing."""
    spec = separator.join(["a.test:1", "[::1]:2", "c.test"])
    assert load_proxies(spec) == [Proxy("a.test", 1), Proxy("::1", 2), Proxy("c.test")]


def test_a_lone_word_is_a_host_name():
    """`--socks5 localhost` is a proxy, not a missing file."""
    assert load_proxies("localhost") == [Proxy("localhost")]
    assert load_proxies("socks5://proxy.test:9") == [Proxy("proxy.test", 9)]


@pytest.mark.parametrize("spec", ["proxies.txt", "./proxies", "dir/list", "LIST.TXT", "p.csv"])
def test_a_lone_missing_file_is_reported_as_such(spec):
    """A single word that looks like a path or ends like a list file is a missing file."""
    with pytest.raises(ValueError, match="file not found"):
        load_proxies(spec)


def test_no_proxy_found(tmp_path):
    """An empty value, or a file with only comments, is an error."""
    path = tmp_path / "empty.txt"
    path.write_text("# nothing here\n\n", encoding="utf-8")
    for spec in ("", "  ", str(path)):
        with pytest.raises(ValueError, match="no proxy found"):
            load_proxies(spec)


def test_a_malformed_proxy_fails_the_whole_list():
    """One bad entry is an error, not skipped."""
    with pytest.raises(ValueError, match="not a"):
        load_proxies("a.test:1,b.test:notaport")


def test_a_path_check_that_fails_means_it_is_not_a_file(monkeypatch):
    """Older Pythons raise OSError for a name too long for the file system: not a file."""

    def refuse(_self):
        """Fail like is_file() does on a name that is too long."""
        raise OSError("File name too long")

    monkeypatch.setattr(Path, "is_file", refuse)
    assert load_proxies("a.test:1 b.test:2") == [Proxy("a.test", 1), Proxy("b.test", 2)]


def test_a_very_long_list_is_not_mistaken_for_a_file_name():
    """A list longer than any file name (the OS refuses it as a path) is still a list."""
    spec = ",".join(f"p{n}.test:1" for n in range(600))
    assert len(load_proxies(spec)) == 600


def test_pool_uses_the_first_proxy_until_it_is_dropped():
    """The proxies are used in order; a dropped one is gone for good."""
    a, b = Proxy("a.test"), Proxy("b.test")
    pool = ProxyPool([a, b])
    assert pool.current() == a and len(pool) == 2
    pool.drop("dead")
    assert pool.current() == b and len(pool) == 1
    pool.drop("dead")
    assert pool.current() is None and len(pool) == 0


def test_dropping_an_empty_pool_does_nothing(capsys):
    """No proxy left, no crash, no message."""
    pool = ProxyPool([Proxy("a.test")])
    pool.drop("one")
    capsys.readouterr()
    pool.drop("two")
    assert pool.current() is None
    assert capsys.readouterr().err == ""


def test_drop_says_which_proxy_and_how_many_are_left(capsys):
    """The log names the proxy, the reason and what remains."""
    pool = ProxyPool([Proxy("a.test", 1), Proxy("b.test", 2)])
    pool.drop("it was rude")
    pool.drop("it was late")
    lines = capsys.readouterr().err.splitlines()
    assert lines[0].endswith("dropping a.test:1 (it was rude), 1 left")
    assert lines[1].endswith("dropping b.test:2 (it was late), none left")


def test_a_proxy_is_dropped_after_consecutive_failures_only(capsys):
    """SOCKS_FAILS failures in a row drop the proxy; a success in between resets the count."""
    pool = ProxyPool([Proxy("a.test"), Proxy("b.test")])
    for _ in range(SOCKS_FAILS - 1):
        pool.fail("timeout")
    pool.ok()
    for _ in range(SOCKS_FAILS - 1):
        pool.fail("timeout")
    assert pool.current() == Proxy("a.test")
    pool.fail("timeout")
    assert pool.current() == Proxy("b.test")
    assert f"{SOCKS_FAILS} requests failed in a row (timeout)" in capsys.readouterr().err


def test_the_next_proxy_starts_with_a_clean_count():
    """Failures charged to a dropped proxy are not held against its successor."""
    pool = ProxyPool([Proxy("a.test"), Proxy("b.test")])
    pool.fail("x")
    pool.drop("manual")
    pool.fail("x")
    assert pool.current() == Proxy("b.test")
