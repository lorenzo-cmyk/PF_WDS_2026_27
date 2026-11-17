"""
The scraper: a local snapshot of the raw GSMArena datasheet page and main picture of every
phone announced in a year range. Standard library only (Python 3.10+). See README.md.

Run it with `python3 src/scraper/scrape.py COMMAND` or `python3 -m src.scraper COMMAND`
from Datasheets/.

    cli.py         arguments, wiring, exit statuses
    discover.py    `discover`: brand listings -> data/phones.tsv     (BrandReader)
    fetch.py       `fetch`: spec pages and pictures -> data/phones/, data/images/
    status.py      `status`: what is saved and missing
    combos.py      `combos`: the CA / EN-DC combos list -> data/combos/
    net.py         the sources and their policy: gsmarena, CDN, Wayback, other sites   (Net)
    transport.py   one request: pacing, retries, proxies                         (Transport)
    socks5.py      SOCKS5 client, proxy list and urllib handlers          (Proxy, ProxyPool)
    rules.py       the Wayback acceptance rule and its date arithmetic
    checks.py      what is a spec page / listing / picture / safe slug
    store.py       atomic writes, provenance sidecars, phones.tsv, failed.tsv
    config.py      endpoints, paths, delays, headers
    errors.py      the exceptions that end a run
    util.py        log, time, hash helpers

Layers, top to bottom: cli -> commands (discover, fetch, status, combos) -> Net ->
Transport -> ProxyPool. A layer only knows the ones below it.
"""
