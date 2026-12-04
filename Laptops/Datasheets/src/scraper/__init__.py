"""
The scraper: a local snapshot of the raw Notebookcheck pages. Standard library only
(Python 3.10+). See README.md. It downloads the Notebook Library index and the page of each notebook asked for.

Run it as a module, from Datasheets/: `uv run python -m src.scraper COMMAND`.

    cli.py         arguments, wiring, exit statuses
    discover.py    `discover`: the library index -> data/library/
    pages.py       `pages`: the page of each notebook asked for -> data/pages/
    parallel.py    `pages --workers N`: one proxy per worker
    status.py      `status`: what is saved
    net.py         the sources and their policy: the site, Wayback, other sites      (Net)
    transport.py   one request: pacing, retries, proxies                         (Transport)
    socks5.py      SOCKS5 client, proxy list and urllib handlers          (Proxy, ProxyPool)
    rules.py       the Wayback acceptance rule
    checks.py      what is the library index / a block page
    store.py       atomic writes, provenance sidecars
    config.py      endpoints, paths, delays, headers
    errors.py      the exceptions that end a run
    util.py        log, time, hash helpers

Layers, top to bottom: cli -> commands (discover, pages, status) -> Net -> Transport -> ProxyPool.
A layer only knows the ones below it.
"""
