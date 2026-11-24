"""
Exceptions of the scraper. The command line (cli.py) turns each one into a message and an
exit status; the code in between lets them propagate.
"""


class WaybackRateLimited(Exception):
    """The Wayback Machine answered 429: stop the run (exit status 2)."""


class LiveBlocked(Exception):
    """gsmarena answered 429/403 or a block page (or --wayback-only): no more gsmarena
    requests this run. An optional message in args[0] says what was left for later."""


class Unavailable(Exception):
    """No source produced a valid file (the reason is in args[0])."""


class Offline(Exception):
    """--offline and the file is not on disk (the URL is in args[0])."""


class ProxiesExhausted(Exception):
    """Every --socks5 proxy was dropped: stop the run."""


class ProxyDead(OSError):
    """A --socks5 proxy is unreachable, refuses the handshake or fails CONNECT."""


class TargetUnreachable(OSError):
    """A --socks5 proxy works, but the site does not answer it: CONNECT replied network or host
    unreachable, connection refused or TTL expired. The site's failure, not the proxy's."""
