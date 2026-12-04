"""
Several downloads at once, each worker on a proxy of its own.

A proxy is used at the site's pace (DELAYS: one request per 6 s), so one proxy alone is slow, and
free proxies die within a few hundred requests. N workers, each with its own `Net` over a
`Transport` over a `ProxyPool` of one proxy, make N times the requests from N different addresses;
when a worker's proxy is dropped (dead, or the site blocks it) it takes the next spare one and asks
again for the page it was on. The run ends when the work is done, or when every worker is out of
proxies; what is left is for a later run.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable

from .errors import ProxiesExhausted
from .net import Net
from .socks5 import Proxy, ProxyPool
from .transport import Transport

logger = logging.getLogger(__name__)

Item = tuple[int, int, str]  # (position in the run, page id, address)
WORKER = "worker"  # the name of a worker thread starts with this (see `workers_alive`)
GRACE_S = 60.0  # on Ctrl-C, how long the workers get to end the page they are on

# The workers now running, one event each, set when the worker ends. `workers_alive` reads these
# instead of `Thread.is_alive`: after Ctrl-C interrupts a join, CPython marks the thread stopped
# while it is still running (bpo-45274), so joins and `is_alive` lie from then on, on some versions.
_live: set[threading.Event] = set()
_live_lock = threading.Lock()


def workers_alive() -> bool:
    """Tell whether a download worker thread is still running."""
    with _live_lock:
        _live.intersection_update(e for e in _live if not e.is_set())
        return bool(_live)


def net_for(base: Net, proxy: Proxy) -> Net:
    """A Net like `base` (same flags) that sends everything through `proxy` alone."""
    return Net(
        Transport(offline=base.offline, pool=ProxyPool([proxy])),
        wayback_only=base.wayback_only,
        no_wayback=base.no_wayback,
    )


def run_parallel(  # pylint: disable=too-many-locals,too-many-statements
    todo: list[Item],
    proxies: list[Proxy],
    workers: int,
    fetch: Callable[[Net, Item], None],
    make_net: Callable[[Proxy], Net],
) -> int:
    """Download `todo` with up to `workers` workers, the first proxies each taking one and the
    rest kept as spares. `fetch(net, item)` does one item and lets ProxiesExhausted through.

    Returns how many items were not done (every worker ran out of proxies). Any other exception
    of a worker stops all the workers (each ends the page it is on), gives the item back, and is
    re-raised here, so that the caller sees what a sequential run would have seen. On Ctrl-C the
    workers are asked to stop and given GRACE_S seconds to end the page they are on."""
    workers = min(workers, len(proxies), len(todo)) or 1
    queue, spare = deque(todo), deque(proxies[workers:])
    lock, stop = threading.Lock(), threading.Event()
    errors: list[BaseException] = []

    def take() -> Item | None:
        with lock:
            return queue.popleft() if queue and not stop.is_set() else None

    def fail(name: str, item: Item | None, error: Exception) -> None:
        with lock:
            if item is not None:
                queue.appendleft(item)  # not done: a later run has it
            errors.append(error)
        stop.set()  # the others end the page they are on, then stop
        logger.error("%s: stopping every worker: %r", name, error)

    def worker(name: str, proxy: Proxy, finished: threading.Event) -> None:
        item: Item | None = None
        try:
            net = make_net(proxy)
            while not stop.is_set():
                item = take()
                if item is None:
                    return
                try:
                    fetch(net, item)
                except ProxiesExhausted:
                    with lock:
                        queue.appendleft(item)  # the page was not got: another worker may do it
                        proxy = spare.popleft() if spare else None
                    item = None  # given back already
                    if proxy is None:
                        logger.warning("%s: out of proxies, stopping", name)
                        return
                    logger.info(
                        "%s: its proxy is gone, on %s now (%d spare)", name, proxy.name, len(spare)
                    )
                    net = make_net(proxy)
                else:
                    item = None
        except Exception as error:  # pylint: disable=broad-exception-caught
            fail(name, item, error)  # from fetch, or from make_net (no item then)
        finally:
            finished.set()

    # One event per worker, made and registered here, before its thread starts: a Ctrl-C at any
    # point after this sees every worker of the run as running until it has really ended.
    mine = [threading.Event() for _ in proxies[:workers]]
    with _live_lock:
        _live.update(mine)

    def some_live() -> bool:
        return any(not e.is_set() for e in mine)

    def release_unstarted() -> None:
        """Set the event of every worker whose thread never started: it has nothing to end."""
        for finished, thread in zip(mine, threads + [None] * len(mine)):
            if thread is None or not thread.ident:
                finished.set()

    threads: list[threading.Thread] = []
    logger.info("%d workers on %d proxies (%d spare)", workers, len(proxies), len(spare))
    try:
        threads = [
            threading.Thread(
                target=worker,
                args=(f"{WORKER} {n}", proxy, finished),
                daemon=True,
                name=f"{WORKER} {n}",
            )
            for n, (proxy, finished) in enumerate(zip(proxies[:workers], mine), 1)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    except KeyboardInterrupt:
        stop.set()  # each worker ends after the page it is on
        release_unstarted()
        deadline = time.monotonic() + GRACE_S
        while time.monotonic() < deadline and some_live():
            time.sleep(0.01)  # a join here would lie: the interrupted one marked threads stopped
        if some_live():
            logger.warning("some workers are still on a page; leaving them")
        raise
    except (
        BaseException
    ):  # a thread that could not be made or started: the others stop, nothing waits on it
        stop.set()
        release_unstarted()
        raise
    if errors:
        raise errors[0]
    return len(queue)
