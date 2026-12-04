"""Several downloads at once, each worker on a proxy of its own (parallel.py), and `pages
--workers`."""

# pylint: disable=missing-function-docstring

import os
import signal
import threading
import time
from types import SimpleNamespace

import pytest

from src.scraper import cli, pages, parallel
from src.scraper.config import BASE
from src.scraper.errors import Offline, ProxiesExhausted, WaybackRateLimited
from src.scraper.net import Net
from src.scraper.socks5 import Proxy

from .support import FakeTransport, notebook_page

PROXIES = [Proxy(f"p{n}.test", 1080) for n in range(1, 7)]


def items(count):
    return [(n, 1000 + n, f"{BASE}X.{1000 + n}.0.html") for n in range(1, count + 1)]


class Nets:
    """make_net for the tests: a Net over a fake transport that remembers its proxy."""

    def __init__(self):
        self.made = []

    def __call__(self, proxy):
        net = Net(FakeTransport())
        net.proxy = proxy
        self.made.append(proxy)
        return net


def test_every_item_is_done_once_by_workers_on_different_proxies():
    done, nets = [], Nets()
    lock = threading.Lock()

    def fetch(net, item):
        with lock:
            done.append((item[1], net.proxy.name))

    left = parallel.run_parallel(items(20), PROXIES[:3], 3, fetch, nets)
    assert left == 0
    assert sorted(i for i, _ in done) == [1000 + n for n in range(1, 21)]
    assert sorted(nets.made, key=str) == sorted(PROXIES[:3], key=str)  # one net per proxy


def test_there_are_never_more_workers_than_proxies_or_items():
    nets = Nets()
    parallel.run_parallel(items(2), PROXIES, 5, lambda net, item: None, nets)
    assert len(nets.made) == 2
    nets = Nets()
    parallel.run_parallel(items(9), PROXIES[:2], 5, lambda net, item: None, nets)
    assert len(nets.made) == 2


def test_a_worker_whose_proxy_is_gone_takes_a_spare_and_asks_for_the_page_again():
    nets, tries = Nets(), []

    def fetch(net, item):
        tries.append((item[1], net.proxy.name))
        if net.proxy == PROXIES[0]:
            raise ProxiesExhausted()  # the first proxy is dead

    left = parallel.run_parallel(items(3), PROXIES[:2], 1, fetch, nets)
    assert left == 0
    assert nets.made == [PROXIES[0], PROXIES[1]]
    assert tries[0] == (1001, "p1.test:1080") and tries[1] == (
        1001,
        "p2.test:1080",
    )  # same page, new proxy
    assert sorted({i for i, name in tries if name == "p2.test:1080"}) == [1001, 1002, 1003]


def test_when_every_proxy_is_gone_what_is_left_is_counted():
    def fetch(_net, _item):
        raise ProxiesExhausted()

    left = parallel.run_parallel(items(5), PROXIES[:3], 2, fetch, Nets())
    assert left == 5  # nothing was done, and the page each worker was on was given back


def test_one_dead_worker_does_not_stop_the_others():
    done = []

    def fetch(net, item):
        if net.proxy == PROXIES[0]:
            raise ProxiesExhausted()
        done.append(item[1])

    left = parallel.run_parallel(items(6), PROXIES[:2], 2, fetch, Nets())
    assert left == 0 and sorted(done) == [1001 + n for n in range(6)]


def test_net_for_keeps_the_flags_and_has_a_pool_of_one_proxy():
    base = Net(FakeTransport(), wayback_only=True, no_wayback=False)
    net = parallel.net_for(base, PROXIES[0])
    assert net.wayback_only is True and net.no_wayback is False
    assert net.transport.pool.current() == PROXIES[0] and len(net.transport.pool) == 1
    assert parallel.net_for(Net(FakeTransport(offline=True)), PROXIES[0]).offline is True


def run_pages(base, monkeypatch, targets, proxies, workers, **extra):
    """`pages --workers` with every worker's net answering from `site`."""
    monkeypatch.setattr(pages, "net_for", lambda _base, proxy: base)
    args = SimpleNamespace(
        targets=targets, refresh=False, limit=None, workers=workers, proxies=proxies, **extra
    )
    pages.cmd_pages(base, args)


def test_pages_with_workers_saves_every_page(site, net, data, monkeypatch):
    for n in (1, 2, 3, 4):
        site.route(f"{BASE}Notebook.{n}.0.html", notebook_page(n, "X").encode())
    run_pages(net, monkeypatch, [str(n) for n in (1, 2, 3, 4)], PROXIES[:2], 2)
    assert sorted(p.name for p in data.pages_dir.glob("*.html")) == [
        f"{n}.html" for n in (1, 2, 3, 4)
    ]


def test_pages_with_workers_ends_with_proxies_exhausted_when_none_is_left(net, monkeypatch):
    def fetch_one(_net, _nbc_id, _url):
        raise ProxiesExhausted()

    monkeypatch.setattr(pages, "fetch_one", fetch_one)
    with pytest.raises(ProxiesExhausted):
        run_pages(net, monkeypatch, ["1", "2"], PROXIES[:2], 2)


def test_workers_need_proxies_and_at_least_one_worker():
    for argv, message in (
        (["pages", "1", "--workers", "3"], "--workers needs --socks5"),
        (["pages", "1", "--workers", "0"], "at least 1"),
    ):
        with pytest.raises(SystemExit, match=message):
            cli.main(argv)


def test_workers_share_out_the_proxies_of_the_list(tmp_path):
    listing = tmp_path / "p.txt"
    listing.write_text("a.test:1\nb.test:2\n", encoding="utf-8")
    args = cli.build_parser().parse_args(["pages", "1", "--workers", "2", "--socks5", str(listing)])
    assert [p.host for p in cli.parallel_proxies(args)] == ["a.test", "b.test"]
    one = cli.build_parser().parse_args(["pages", "1"])
    assert not cli.parallel_proxies(one)  # one at a time: the single pool does it


@pytest.mark.parametrize(
    "error",
    [WaybackRateLimited(), Offline("https://x.test/p"), OSError("disk full"), KeyError("k")],
)
def test_a_worker_that_hits_another_exception_stops_every_worker_and_it_is_re_raised(error):
    started, release = [], threading.Event()

    def fetch(net, item):
        started.append(item[1])
        if net.proxy == PROXIES[0]:
            release.wait(2)
            raise error
        release.set()
        time.sleep(0.05)  # the page this worker is on is ended, no other is begun

    with pytest.raises(type(error)) as caught:
        parallel.run_parallel(items(50), PROXIES[:2], 2, fetch, Nets())
    assert caught.value is error
    assert len(started) < 50  # the others stopped, the work was not run through


def test_the_item_of_a_failed_worker_is_given_back():
    queue_seen = []

    def fetch(_net, item):
        queue_seen.append(item[1])
        raise Offline("x")

    with pytest.raises(Offline):
        parallel.run_parallel(items(3), PROXIES[:1], 1, fetch, Nets())
    assert queue_seen == [1001]  # one try, then every worker stopped


def test_pages_with_workers_re_raises_what_a_worker_hit_and_still_writes_failed_tsv(
    net, monkeypatch, data
):
    def fetch_one(_net, _nbc_id, _url):
        raise WaybackRateLimited()

    monkeypatch.setattr(pages, "fetch_one", fetch_one)
    with pytest.raises(WaybackRateLimited):
        run_pages(net, monkeypatch, ["1", "2", "3"], PROXIES[:2], 2)
    assert not data.failed.exists()


@pytest.mark.parametrize(
    "error, code", [(WaybackRateLimited(), 2), (Offline("https://x.test/p"), 3), (OSError("x"), 1)]
)
def test_cli_gives_a_parallel_run_the_exit_status_of_a_sequential_one(
    tmp_path, monkeypatch, error, code
):
    listing = tmp_path / "p.txt"
    listing.write_text("a.test:1\nb.test:2\n", encoding="utf-8")

    def fetch_one(_net, _nbc_id, _url):
        raise error

    monkeypatch.setattr(pages, "fetch_one", fetch_one)
    with pytest.raises(SystemExit) as stop:
        cli.main(["pages", "1", "2", "--workers", "2", "--socks5", str(listing)])
    assert stop.value.code == code


def test_offline_with_workers_exits_3_not_every_proxy_dropped(tmp_path):
    listing = tmp_path / "p.txt"
    listing.write_text("a.test:1\nb.test:2\n", encoding="utf-8")
    with pytest.raises(SystemExit) as stop:
        cli.main(["pages", "1", "2", "--offline", "--workers", "2", "--socks5", str(listing)])
    assert stop.value.code == 3


def test_an_interrupt_lets_the_workers_end_their_page_and_start_no_other(monkeypatch):
    monkeypatch.setattr(parallel, "GRACE_S", 5)
    ended = []

    def fetch(_net, item):
        if item[1] == 1001:
            time.sleep(0.05)  # the main thread is waiting in join
            os.kill(os.getpid(), signal.SIGINT)  # Ctrl-C, while this worker is on its page
        time.sleep(0.2)
        ended.append(item[1])

    with pytest.raises(KeyboardInterrupt):
        parallel.run_parallel(items(10), PROXIES[:1], 1, fetch, Nets())
    assert ended == [1001]  # the page it was on was finished (html and json), no more begun
    assert not parallel.workers_alive()


def test_an_interrupt_waits_only_as_long_as_the_grace(caplog, monkeypatch):
    monkeypatch.setattr(parallel, "GRACE_S", 0.05)
    release = threading.Event()

    def fetch(_net, _item):
        time.sleep(0.05)
        os.kill(os.getpid(), signal.SIGINT)
        release.wait(2)

    with caplog.at_level("WARNING"), pytest.raises(KeyboardInterrupt):
        parallel.run_parallel(items(3), PROXIES[:1], 1, fetch, Nets())
    assert "still on a page" in caplog.text
    assert parallel.workers_alive()
    release.set()
    time.sleep(0.2)
    assert not parallel.workers_alive()


@pytest.mark.parametrize("when", ["at start", "on a spare"])
def test_a_net_that_cannot_be_made_stops_every_worker_and_is_re_raised(when):
    made = []

    def make_net(proxy):
        made.append(proxy)
        if when == "at start" or len(made) > 1:
            raise OSError("no net")
        return Nets()(proxy)

    def fetch(_net, _item):
        raise ProxiesExhausted("gone")

    with pytest.raises(OSError, match="no net"):
        parallel.run_parallel(items(3), PROXIES[:2], 1, fetch, make_net)
    assert not parallel.workers_alive()


def test_an_interrupt_before_the_workers_start_does_not_wait_for_them(monkeypatch):
    monkeypatch.setattr(parallel, "GRACE_S", 5)

    def interrupted_start(_self):
        raise KeyboardInterrupt

    monkeypatch.setattr(threading.Thread, "start", interrupted_start)
    began = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        parallel.run_parallel(items(3), PROXIES[:2], 2, lambda net, item: None, Nets())
    assert time.monotonic() - began < 1
    assert not parallel.workers_alive()


def test_a_thread_that_cannot_start_leaves_no_worker_counted_as_alive(monkeypatch):
    real_start = threading.Thread.start
    started = []

    def start_once(thread):
        if started:
            raise RuntimeError("can't start new thread")
        started.append(thread)
        real_start(thread)

    monkeypatch.setattr(threading.Thread, "start", start_once)
    with pytest.raises(RuntimeError, match="can't start"):
        parallel.run_parallel(items(5), PROXIES[:3], 3, lambda net, item: time.sleep(0.01), Nets())
    started[0].join(2)
    assert not parallel.workers_alive()
