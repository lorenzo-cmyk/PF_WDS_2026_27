"""The one user, the session cookie and the guards on the login.

The cookie is `user.expiry.signature`: HMAC-SHA256 keyed with the password hash, so changing the password signs
everybody out. The hash is bcrypt, the one `caddy hash-password` prints.
"""

import hashlib
import hmac
import threading
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import bcrypt

SESSION_S = 7 * 86400


@dataclass(frozen=True)
class Credentials:
    user: str
    password_hash: bytes

    def __post_init__(self):
        # A malformed hash fails here, at startup, not at the first login.
        bcrypt.checkpw(b"", self.password_hash)

    def check(self, user: str, password: str) -> bool:
        # `&`, not `and`: both checks always run, so the time taken does not say which one failed.
        same_user = hmac.compare_digest(user.encode(), self.user.encode())
        return same_user & bcrypt.checkpw(password.encode(), self.password_hash)

    def _sign(self, user: str, expiry: int) -> str:
        return hmac.new(self.password_hash, f"{user}.{expiry}".encode(), hashlib.sha256).hexdigest()

    def issue(self, now: float) -> str:
        expiry = int(now) + SESSION_S
        return f"{self.user}.{expiry}.{self._sign(self.user, expiry)}"

    def valid(self, cookie: str, now: float) -> bool:
        try:
            user, expiry, sig = cookie.rsplit(".", 2)
            good = hmac.compare_digest(sig.encode(), self._sign(user, int(expiry)).encode())
        except ValueError:  # not three parts, or the expiry not a number
            return False
        return good and user == self.user and int(expiry) > now


@dataclass
class Throttle:
    """At most `limit` failed logins per client in `window_s` seconds."""

    limit: int = 5
    window_s: float = 300
    _failures: dict[str, list[float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def blocked(self, client: str, now: float) -> bool:
        with self._lock:
            return len(self._recent(client, now)) >= self.limit

    def fail(self, client: str, now: float) -> None:
        with self._lock:
            self._failures[client] = self._recent(client, now) + [now]
            # Forget the clients whose failures are all past the window, so the table cannot grow forever.
            for other in [c for c, times in self._failures.items() if now - times[-1] >= self.window_s]:
                del self._failures[other]

    def forget(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)

    def _recent(self, client: str, now: float) -> list[float]:
        return [t for t in self._failures.get(client, []) if now - t < self.window_s]


def safe_next(url: str, domain: str) -> str | None:
    """A return address only on this site: an https URL on `domain` or a subdomain, never anywhere else."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:  # e.g. an unclosed IPv6 bracket
        return None
    if parts.scheme == "https" and (host == domain or host.endswith("." + domain)):
        return url
    return None
