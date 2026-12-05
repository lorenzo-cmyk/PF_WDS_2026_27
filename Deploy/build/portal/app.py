"""Login and landing page for Phone Finder and Laptop Finder: one user, one signed cookie for every subdomain.

Caddy sends `<DOMAIN>` here, and asks `/verify` before it proxies `phones.<DOMAIN>` and `laptops.<DOMAIN>`
(forward_auth). The cookie is `user.expiry.signature`: HMAC-SHA256, keyed with the password hash, so changing the
password logs everybody out. Stdlib server plus bcrypt: the hash is the one `caddy hash-password` prints.
"""

import hashlib
import hmac
import html
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

import bcrypt

DOMAIN = os.environ["DOMAIN"].lower()
USER = os.environ["AUTH_USER"]
HASH = os.environ["AUTH_PASSWORD_HASH"].encode()
SESSION_DAYS = 7
COOKIE = "pf_session"
COOKIE_ATTRS = f"Domain=.{DOMAIN}; Path=/; Secure; HttpOnly; SameSite=Lax"
APPS = [
    ("Phone Finder", "Find a phone from a catalogue of datasheets and idealo.it prices.", "phones"),
    ("Laptop Finder", "Find a laptop from Notebookcheck datasheets and idealo.it prices.", "laptops"),
]
FAILURES: dict[str, list[float]] = {}  # client address -> times of its recent failed logins
MAX_FAILURES, WINDOW_S = 5, 300

FONTS = "".join(
    f'@font-face{{font-family:"Instrument Sans";font-weight:{w};font-display:swap;'
    f'src:url(/static/instrument-sans-latin-{w}-normal.woff2) format("woff2")}}'
    for w in (400, 500, 600)
)
# fmt: off
CSS = FONTS + """
:root{--font-sans:"Instrument Sans",var(--font-sans-fallback)}
body{min-height:100dvh;display:grid;place-items:center;padding:var(--space-4)}
main{width:100%;max-width:420px;display:flex;flex-direction:column;gap:var(--space-3)}
h1{margin:0;font-size:var(--type-title-size);line-height:var(--type-title-line);font-weight:var(--type-title-weight);letter-spacing:var(--type-title-tracking)}
.lead{margin:0;color:var(--ink-muted)}
form{display:flex;flex-direction:column;gap:var(--space-3)}
label{display:flex;flex-direction:column;gap:var(--space-1);font-size:var(--type-body-sm-size);color:var(--ink-muted)}
input{font:inherit;font-size:16px;min-height:var(--tap-min);padding:0 var(--space-3);border:1px solid var(--line-strong);border-radius:var(--radius-md);background:var(--surface-raised);color:var(--ink)}
input:focus{outline:0;border-color:var(--focus);box-shadow:0 0 0 1px var(--focus)}
a.pf-starter{text-decoration:none}
.pf-starter-label{font-weight:600}.pf-starter-hint{color:var(--ink-muted);font-size:var(--type-body-sm-size)}
.err{margin:0;padding:var(--space-3);border-radius:var(--radius-md);background:var(--danger-soft);color:var(--danger)}
.out{margin-top:var(--space-2)}
"""
# fmt: on
THEME = (
    "(function(){try{var m=matchMedia('(prefers-color-scheme: dark)');"
    "var s=function(){document.documentElement.setAttribute('data-theme',m.matches?'dark':'light')};"
    "s();m.addEventListener('change',s)}catch(e){}})()"
)
AVATAR = (
    '<span class="pf-avatar pf-avatar-lg" aria-hidden="true">'
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
    'stroke-linejoin="round"><rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M11 18.5h2"/></svg></span>'
)
STATIC = {
    "tokens.css": "text/css",
    "components.css": "text/css",
    **{f"instrument-sans-latin-{w}-normal.woff2": "font/woff2" for w in (400, 500, 600)},
}


def page(title: str, body: str) -> bytes:
    return (
        '<!doctype html><html lang="en" data-theme="light"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{html.escape(title)}</title>"
        '<link rel="stylesheet" href="/static/tokens.css"><link rel="stylesheet" href="/static/components.css">'
        f"<style>{CSS}</style><script>{THEME}</script><main>{body}</main></html>"
    ).encode()


def sign(user: str, expiry: int) -> str:
    msg = f"{user}.{expiry}".encode()
    return hmac.new(HASH, msg, hashlib.sha256).hexdigest()


def make_cookie() -> str:
    expiry = int(time.time()) + SESSION_DAYS * 86400
    return f"{USER}.{expiry}.{sign(USER, expiry)}"


def valid_cookie(value: str) -> bool:
    try:
        user, expiry, sig = value.rsplit(".", 2)
        return hmac.compare_digest(sig, sign(user, int(expiry))) and int(expiry) > time.time() and user == USER
    except ValueError:
        return False


def safe_next(url: str) -> str | None:
    """A return address only on this site: an https URL on DOMAIN or a subdomain, never somewhere else."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme == "https" and (host == DOMAIN or host.endswith("." + DOMAIN)):
        return url
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "portal"

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        # One line per request, without the client's cookie.
        print(self.address_string(), format % args)

    def cookie(self) -> str:
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE:
                return value
        return ""

    def client(self) -> str:
        return self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()

    def send(self, status: int, body: bytes = b"", headers: dict | None = None, kind: str = "text/html; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", (headers or {}).get("Cache-Control", "no-store"))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            if k != "Cache-Control":
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, to: str, headers: dict | None = None):
        self.send(303, b"", {"Location": to, **(headers or {})})

    def login_page(self, nxt: str = "", error: str = "") -> bytes:
        err = f'<p class="err" role="alert">{html.escape(error)}</p>' if error else ""
        return page(
            "Sign in",
            AVATAR
            + '<h1>Sign in</h1><p class="lead">Phone Finder and Laptop Finder.</p>'
            + err
            + '<form method="post" action="/login">'
            + f'<input type="hidden" name="next" value="{html.escape(nxt)}">'
            + '<label>User<input name="user" autocomplete="username" required autofocus></label>'
            + '<label>Password<input name="password" type="password" autocomplete="current-password" required></label>'
            + '<button class="pf-btn pf-btn-primary">Sign in</button></form>',
        )

    def landing_page(self) -> bytes:
        cards = "".join(
            f'<a class="pf-starter" href="https://{sub}.{html.escape(DOMAIN)}">'
            f'<span class="pf-starter-label">{name}</span><span class="pf-starter-hint">{blurb}</span></a>'
            for name, blurb, sub in APPS
        )
        return page(
            "Finders",
            AVATAR
            + '<h1>Choose a finder</h1><p class="lead">Signed in as '
            + html.escape(USER)
            + ".</p>"
            + cards
            + '<form class="out" method="post" action="/logout">'
            + '<button class="pf-btn pf-btn-ghost">Sign out</button></form>',
        )

    def verify(self):
        """Caddy's forward_auth: a 2xx lets the request through, anything else goes to the client."""
        if valid_cookie(self.cookie()):
            self.send(200, b"", kind="text/plain")
        elif self.headers.get("X-Forwarded-Method") == "GET" and "text/html" in self.headers.get("Accept", ""):
            host, uri = self.headers.get("X-Forwarded-Host", DOMAIN), self.headers.get("X-Forwarded-Uri", "/")
            self.redirect(f"https://{DOMAIN}/?next={quote(f'https://{host}{uri}', safe='')}")
        else:  # a script or a fetch: a redirect to the login page would be no use to it
            self.send(401, b"Sign in first.", kind="text/plain")

    def home(self, query: str):
        nxt = safe_next(parse_qs(query).get("next", [""])[0])
        if not valid_cookie(self.cookie()):
            self.send(200, self.login_page(nxt or ""))
        elif nxt:
            self.redirect(nxt)
        else:
            self.send(200, self.landing_page())

    def static(self, name: str):
        with open(os.path.join(os.path.dirname(__file__), "static", name), "rb") as f:
            self.send(200, f.read(), {"Cache-Control": "public, max-age=86400"}, STATIC[name])

    def do_GET(self):  # pylint: disable=invalid-name
        url = urlsplit(self.path)
        if url.path.startswith("/static/") and url.path[8:] in STATIC:
            self.static(url.path[8:])
        elif url.path == "/healthz":
            self.send(200, b"ok", kind="text/plain")
        elif url.path == "/verify":
            self.verify()
        elif url.path == "/":
            self.home(url.query)
        else:
            self.send(404, b"Not found", kind="text/plain")

    def login(self, form: dict):
        field = lambda k: form.get(k, [""])[0]  # pylint: disable=unnecessary-lambda-assignment
        nxt = safe_next(field("next")) or ""
        now, who = time.time(), self.client()
        recent = [t for t in FAILURES.get(who, []) if now - t < WINDOW_S]
        if len(recent) >= MAX_FAILURES:
            FAILURES[who] = recent
            self.send(429, self.login_page(nxt, "Too many attempts. Wait a few minutes."))
            return
        # `&`, not `and`: both checks always run, so the time taken does not say which one failed.
        ok = hmac.compare_digest(field("user").encode(), USER.encode()) & bcrypt.checkpw(
            field("password").encode(), HASH
        )
        if not ok:
            FAILURES[who] = recent + [now]
            time.sleep(1)
            self.send(401, self.login_page(nxt, "Wrong user or password."))
            return
        FAILURES.pop(who, None)
        cookie = f"{COOKIE}={make_cookie()}; {COOKIE_ATTRS}; Max-Age={SESSION_DAYS * 86400}"
        self.redirect(nxt or "/", {"Set-Cookie": cookie})

    def do_POST(self):  # pylint: disable=invalid-name
        path = urlsplit(self.path).path
        size = min(int(self.headers.get("Content-Length") or 0), 4096)
        form = parse_qs(self.rfile.read(size).decode(errors="replace"))
        if path == "/login":
            self.login(form)
        elif path == "/logout":
            self.redirect("/", {"Set-Cookie": f"{COOKIE}=; {COOKIE_ATTRS}; Max-Age=0"})
        else:
            self.send(404, b"Not found", kind="text/plain")


if __name__ == "__main__":
    print(f"portal for {DOMAIN}, user {USER!r}")
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
