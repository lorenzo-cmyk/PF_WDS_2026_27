"""
pingfilter: keep only the hosts of a proxy list that answer a ping.

A standalone helper for preparing the file given to `python3 -m src.scraper --socks5`; it is not part
of the scraper and shares no code with it (standard library only, needs the `ping` command).

    python3 -m src.pingfilter data/proxies.txt              # rewrite the file in place
    python3 -m src.pingfilter data/proxies.txt -o alive.txt # ...or write another file

The list has one `[user:pass@]host[:port]` per line (a `scheme://` prefix, `[IPv6]` and `#`
comments are understood; comments and blank lines are kept). The distinct hosts are pinged
in batches of 256, the 256 of a batch in parallel with one ICMP echo each; a host that does
not reply within 1 second is dropped, together with every line that names it. A host that
blocks ping is dropped too, even if its proxy works. If no host at all replies (no network,
or ICMP blocked) nothing is written.

    ping.py       reading the hosts of a list and pinging them
    __main__.py   the command line
"""
