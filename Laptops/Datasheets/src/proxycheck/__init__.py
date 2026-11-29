"""
proxycheck: keep only the proxies of a list that work end to end: they accept a TCP
connection, speak SOCKS5, reach notebookcheck and let a TLS handshake through with a
certificate that verifies.

A standalone helper for preparing the file given to `uv run python -m src.scraper --socks5`; it is
not part of the scraper (standard library only). It reuses only the scraper's reading of a
proxy line (`Proxy.parse`), so that both agree on what a proxy is; the SOCKS5 client is its
own, because it has to tell which step failed.

    uv run python -m src.proxycheck data/proxies.txt              # rewrite the file in place
    uv run python -m src.proxycheck data/proxies.txt -o alive.txt # ...or write another file
    uv run python -m src.proxycheck data/proxies.txt --tcp-only   # only the TCP connection
    uv run python -m src.proxycheck data/proxies.txt -t 1 -b 128  # 1 s, 128 at a time

The list has one `[user:pass@]host[:port]` per line (the port defaults to 1080; a `scheme://`
prefix, `[IPv6]` and `#` comments are understood; comments and blank lines are kept). The
distinct proxies are checked in batches (256 by default), the whole batch in parallel. Each
one goes through four steps, and is dropped at the first that fails:

    tcp       a TCP connection to the proxy is accepted
    socks5    the SOCKS5 handshake (with the user and password, if any) succeeds and the
              proxy opens a tunnel to the target (www.notebookcheck.net:443 by default)
    tls-cert  the TLS handshake through the tunnel completes with a certificate that
              verifies against the system's CAs and names the target: a proxy that
              intercepts HTTPS fails here, as the scraper would drop it
    ok        the proxy is kept

The first two steps must finish within `-t` seconds (2.5 by default, like the scraper's own),
the TLS handshake within `--tls-timeout` (10). Nothing else is sent, so a proxy may still
be blocked or rate-limited by notebookcheck. A malformed line is dropped too. The summary says
how many proxies stopped at each step. If none passes, nothing is written.

    check.py      reading the proxies of a list and running the steps
    socks5.py     the minimal SOCKS5 client the check needs
    __main__.py   the command line
"""
