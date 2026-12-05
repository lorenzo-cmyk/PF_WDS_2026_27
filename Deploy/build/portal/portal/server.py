"""The HTTP side: Caddy sends `<DOMAIN>` here, and asks `/verify` before it proxies `phones.<DOMAIN>` and
`laptops.<DOMAIN>`. Configured by the environment (Deploy/config/proxy.env): DOMAIN, AUTH_USER, AUTH_PASSWORD_HASH.

The pages are Jinja templates (templates/), the files under /static/ come from static/: the portal's own stylesheet
and script, plus the design system's tokens, components and fonts, which the image build puts there.
"""

import hashlib
import os
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .auth import SESSION_S, Credentials, Throttle, safe_next

HERE = Path(__file__).parent
COOKIE = "pf_session"
MAX_FORM = 4096
TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2"}


@dataclass(frozen=True)
class Asset:
    body: bytes
    kind: str
    version: str


def load_assets(folder: Path) -> dict[str, Asset]:
    """Every servable file under `folder`, read once; the version (a content hash) busts the browser's cache."""
    assets = {}
    for f in sorted(folder.iterdir()):
        if f.suffix in TYPES:
            body = f.read_bytes()
            assets[f.name] = Asset(body, TYPES[f.suffix], hashlib.sha256(body).hexdigest()[:12])
    return assets


class Portal(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], domain: str, credentials: Credentials):
        super().__init__(address, Handler)
        self.domain = domain.lower()
        self.credentials = credentials
        self.throttle = Throttle()
        self.assets = load_assets(HERE / "static")
        self.templates = Environment(
            loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape(), trim_blocks=True
        )
        self.templates.globals.update(domain=self.domain, static=self.static_url)
        self.cookie_attrs = f"Domain=.{self.domain}; Path=/; Secure; HttpOnly; SameSite=Lax"

    def static_url(self, name: str) -> str:
        asset = self.assets.get(name)
        return f"/static/{name}?v={asset.version}" if asset else f"/static/{name}"

    def render(self, template: str, **context) -> bytes:
        return self.templates.get_template(template).render(**context).encode()


class Handler(BaseHTTPRequestHandler):
    server: Portal
    server_version = "portal"
    sys_version = ""

    # --- request and response helpers

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        # One line per request: the client Caddy saw, never its cookie. Not the healthcheck's, every 15 seconds.
        if urlsplit(self.path).path != "/healthz":
            print(self.client(), format % args, flush=True)

    def client(self) -> str:
        # Only Caddy reaches the portal, and Caddy sets X-Forwarded-For to the address it was connected from.
        return self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()

    def cookie(self) -> str:
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE:
                return value
        return ""

    def signed_in(self) -> bool:
        return self.server.credentials.valid(self.cookie(), time.time())

    def send(self, status: int, body: bytes = b"", kind: str = "text/html; charset=utf-8", **headers: str):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", headers.pop("cache", "no-store"))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def text(self, status: int, message: str):
        self.send(status, message.encode(), "text/plain; charset=utf-8")

    def redirect(self, to: str, **headers: str):
        self.send(303, Location=to, **headers)

    def login_page(self, status: int, nxt: str = "", error: str = ""):
        self.send(status, self.server.render("login.html", next=nxt, error=error))

    # --- routes

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path.startswith("/static/"):
            self.static(url.path.removeprefix("/static/"), url.query)
        elif url.path == "/healthz":
            self.text(200, "ok")
        elif url.path == "/verify":
            self.verify()
        elif url.path == "/":
            self.home(url.query)
        else:
            self.text(404, "Not found")

    do_HEAD = do_GET

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/login":
            self.login(self.form())
        elif path == "/logout":
            self.redirect("/", Set_Cookie=f"{COOKIE}=; {self.server.cookie_attrs}; Max-Age=0")
        else:
            self.text(404, "Not found")

    def static(self, name: str, query: str):
        asset = self.server.assets.get(name)
        if asset is None:
            self.text(404, "Not found")
            return
        # Forever only under the URL of this very content (?v=, from static()); a day under any other, like the
        # fonts' URLs in portal.css, so a new build reaches the browser by the next day.
        versioned = parse_qs(query).get("v") == [asset.version]
        cache = "public, max-age=31536000, immutable" if versioned else "public, max-age=86400"
        self.send(200, asset.body, asset.kind, cache=cache)

    def verify(self):
        """Caddy's forward_auth: a 2xx lets the request through, anything else goes back to the client."""
        if self.signed_in():
            self.text(200, "ok")
        elif self.headers.get("X-Forwarded-Method") == "GET" and "text/html" in self.headers.get("Accept", ""):
            domain = self.server.domain
            back = f"https://{self.headers.get('X-Forwarded-Host', domain)}{self.headers.get('X-Forwarded-Uri', '/')}"
            self.redirect(f"https://{domain}/?next={quote(back, safe='')}")
        else:  # a fetch or a script: a redirect to a login page would be of no use to it
            self.text(401, "Sign in first.")

    def home(self, query: str):
        nxt = safe_next(parse_qs(query).get("next", [""])[0], self.server.domain) or ""
        if not self.signed_in():
            self.login_page(200, nxt)
        elif nxt:
            self.redirect(nxt)
        else:
            self.send(200, self.server.render("landing.html", user=self.server.credentials.user))

    def form(self) -> dict[str, str]:
        try:
            size = min(int(self.headers.get("Content-Length") or 0), MAX_FORM)
        except ValueError:
            size = 0
        fields = parse_qs(self.rfile.read(size).decode(errors="replace"))
        return {name: values[0] for name, values in fields.items()}

    def login(self, form: dict[str, str]):
        portal, now, who = self.server, time.time(), self.client()
        nxt = safe_next(form.get("next", ""), portal.domain) or ""
        if portal.throttle.blocked(who, now):
            self.login_page(429, nxt, "Too many attempts. Wait a few minutes.")
        elif not portal.credentials.check(form.get("user", ""), form.get("password", "")):
            portal.throttle.fail(who, now)
            time.sleep(1)
            self.login_page(401, nxt, "Wrong user or password.")
        else:
            portal.throttle.forget(who)
            cookie = f"{COOKIE}={portal.credentials.issue(now)}; {portal.cookie_attrs}; Max-Age={SESSION_S}"
            self.redirect(nxt or "/", Set_Cookie=cookie)


def main():
    domain = os.environ["DOMAIN"]
    credentials = Credentials(os.environ["AUTH_USER"], os.environ["AUTH_PASSWORD_HASH"].encode())
    portal = Portal(("0.0.0.0", 8000), domain, credentials)
    print(f"portal for {domain}, user {credentials.user!r}, on :8000", flush=True)
    try:
        portal.serve_forever()
    except KeyboardInterrupt:
        pass
