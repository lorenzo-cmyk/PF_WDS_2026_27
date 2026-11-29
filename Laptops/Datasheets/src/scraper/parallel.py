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
from collections import deque
from collections.abc import Callable

from .errors import ProxiesExhausted
from .net import Net
from .socks5 import Proxy, ProxyPool
from .transport import Transport

logger = logging.getLogger(__name__)

Item = tuple[int, int, str]  # (position in the run, page id, address)


def net_for(base: Net, proxy: Proxy) -> Net:
    """A Net like `base` (same flags) that sends everything through `proxy` alone."""
    return Net(
        Transport(offline=base.offline, pool=ProxyPool([proxy])),
        wayback_only=base.wayback_only,
        no_wayback=base.no_wayback,
    )


def run_parallel(  # pylint: disable=too-many-locals
    todo: list[Item],
    proxies: list[Proxy],
    workers: int,
    fetch: Callable[[Net, Item], None],
    make_net: Callable[[Proxy], Net],
) -> int:
    """Download `todo` with up to `workers` workers, the first proxies each taking one and the
    rest kept as spares. `fetch(net, item)` does one item and lets ProxiesExhausted through.
    Returns how many items were not done (every worker ran out of proxies, or was interrupted)."""
    workers = min(workers, len(proxies), len(todo)) or 1
    queue, spare = deque(todo), deque(proxies[workers:])
    lock, stop = threading.Lock(), threading.Event()

    def take() -> Item | None:
        with lock:
            return queue.popleft() if queue else None

    def worker(name: str, proxy: Proxy) -> None:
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
                if proxy is None:
                    logger.warning("%s: out of proxies, stopping", name)
                    return
                logger.info(
                    "%s: its proxy is gone, on %s now (%d spare)", name, proxy.name, len(spare)
                )
                net = make_net(proxy)

    threads = [
        threading.Thread(target=worker, args=(f"worker {n}", proxy), daemon=True)
        for n, proxy in enumerate(proxies[:workers], 1)
    ]
    logger.info("%d workers on %d proxies (%d spare)", workers, len(proxies), len(spare))
    for thread in threads:
        thread.start()
    try:
        for thread in threads:
            thread.join()
    except KeyboardInterrupt:
        stop.set()  # each worker ends after the page it is on
        raise
    return len(queue)
