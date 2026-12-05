"""The portal end to end, on a real socket: login, cookie, forward_auth, pages and static files."""

import http.client
import threading
import time
from urllib.parse import quote, urlencode

import bcrypt
import pytest

from portal import server
from portal.auth import Credentials, Throttle, safe_next

DOMAIN = "finders.test"
HASH = bcrypt.hashpw(b"secret", bcrypt.gensalt(rounds=4))


@pytest.fixture(scope="module")
def portal():
    instance = server.Portal(("127.0.0.1", 0), DOMAIN, Credentials("demo", HASH))
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()


def request(portal, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection(*portal.server_address[:2], timeout=5)
    conn.request(method, path, body=body, headers=headers or {})
    response = conn.getresponse()
    return response, response.read().decode(errors="replace")


def login(portal, user="demo", password="secret", nxt="", client="10.0.0.1"):
    form = urlencode({"user": user, "password": password, "next": nxt})
    headers = {"Content-Type": "application/x-www-form-urlencoded", "X-Forwarded-For": client}
    return request(portal, "POST", "/login", form, headers)


def session(portal):
    response, _ = login(portal)
    return response.getheader("Set-Cookie").split(";")[0]


# --- auth


def test_cookie_round_trip_and_expiry():
    creds = Credentials("demo", HASH)
    cookie = creds.issue(1000)
    assert creds.valid(cookie, 1001)
    assert not creds.valid(cookie, 1000 + 8 * 86400)
    assert not creds.valid(cookie.replace("demo", "eve", 1), 1001)
    assert not creds.valid(cookie[:-1] + ("0" if cookie[-1] != "0" else "1"), 1001)
    for junk in ("", "a.b", "demo.x.y", "démo.1.ü"):
        assert not creds.valid(junk, 1001)


def test_a_malformed_hash_fails_at_startup():
    with pytest.raises(ValueError):
        Credentials("demo", b"not-a-bcrypt-hash")


def test_safe_next_stays_on_the_site():
    assert safe_next(f"https://{DOMAIN}/x", DOMAIN)
    assert safe_next(f"https://phones.{DOMAIN}/?q=1", DOMAIN)
    for url in (
        f"http://phones.{DOMAIN}/",
        f"https://evil{DOMAIN}/",
        "https://evil.test/",
        "//evil.test",
        "https://[::1",
    ):
        assert safe_next(url, DOMAIN) is None


def test_throttle_blocks_then_forgets():
    throttle = Throttle(limit=2, window_s=10)
    throttle.fail("a", 0)
    throttle.fail("a", 1)
    assert throttle.blocked("a", 2)
    assert not throttle.blocked("b", 2)
    assert not throttle.blocked("a", 12)
    throttle.fail("b", 30)  # a's failures are past the window: dropped from the table
    assert "a" not in throttle._failures  # pylint: disable=protected-access


# --- HTTP


def test_healthz_answers_and_is_not_logged(portal, capsys):
    capsys.readouterr()
    response, body = request(portal, "GET", "/healthz")
    assert (response.status, body) == (200, "ok")
    request(portal, "GET", "/nope")
    logged = capsys.readouterr().out
    assert "/nope" in logged and "/healthz" not in logged


def test_login_page_then_wrong_password(portal, monkeypatch):
    monkeypatch.setattr(server.time, "sleep", lambda _: None)
    response, body = request(portal, "GET", "/")
    assert response.status == 200 and "<h1>Sign in</h1>" in body
    response, body = login(portal, password="nope", client="10.0.0.2")
    assert response.status == 401 and "Wrong user or password." in body
    assert response.getheader("Set-Cookie") is None


def test_login_sets_the_cookie_for_every_subdomain(portal):
    response, _ = login(portal)
    assert response.status == 303 and response.getheader("Location") == "/"
    cookie = response.getheader("Set-Cookie")
    assert cookie.startswith("pf_session=demo.")
    for attr in (f"Domain=.{DOMAIN}", "Secure", "HttpOnly", "SameSite=Lax"):
        assert attr in cookie


def test_login_goes_back_only_to_the_site(portal):
    response, _ = login(portal, nxt=f"https://phones.{DOMAIN}/x")
    assert response.getheader("Location") == f"https://phones.{DOMAIN}/x"
    response, _ = login(portal, nxt="https://evil.test/")
    assert response.getheader("Location") == "/"


def test_too_many_failures(portal, monkeypatch):
    monkeypatch.setattr(server.time, "sleep", lambda _: None)
    for _ in range(5):
        login(portal, password="nope", client="10.0.0.3")
    response, body = login(portal, client="10.0.0.3")  # even the right password
    assert response.status == 429 and "Too many attempts" in body


def test_pages_escape_what_they_show(portal):
    body = portal.render("landing.html", user="<b>x</b>").decode()
    assert "&lt;b&gt;x&lt;/b&gt;" in body and "<b>x</b>" not in body
    body = portal.render("login.html", next='"><script>', error="<i>").decode()
    assert "<script>" not in body.split("</head>")[1] and "&lt;i&gt;" in body


def test_landing_lists_the_apps_and_signs_out(portal):
    response, body = request(portal, "GET", "/", headers={"Cookie": session(portal)})
    assert response.status == 200
    assert f'href="https://phones.{DOMAIN}/"' in body and f'href="https://laptops.{DOMAIN}/"' in body
    assert 'action="/logout"' in body
    response, _ = request(portal, "POST", "/logout")
    assert response.status == 303 and "Max-Age=0" in response.getheader("Set-Cookie")


def test_signed_in_with_next_goes_straight_there(portal):
    target = quote(f"https://laptops.{DOMAIN}/a?b=c", safe="")
    response, _ = request(portal, "GET", f"/?next={target}", headers={"Cookie": session(portal)})
    assert response.status == 303 and response.getheader("Location") == f"https://laptops.{DOMAIN}/a?b=c"


def test_verify(portal):
    response, _ = request(portal, "GET", "/verify", headers={"Cookie": session(portal)})
    assert response.status == 200
    page = {"X-Forwarded-Method": "GET", "Accept": "text/html", "X-Forwarded-Host": f"phones.{DOMAIN}"}
    response, _ = request(portal, "GET", "/verify", headers={**page, "X-Forwarded-Uri": "/x?y=1"})
    assert response.status == 303
    assert response.getheader("Location") == f"https://{DOMAIN}/?next=" + quote(
        f"https://phones.{DOMAIN}/x?y=1", safe=""
    )
    response, _ = request(portal, "GET", "/verify", headers={"X-Forwarded-Method": "POST"})
    assert response.status == 401


def test_static_files_are_versioned_and_cached(portal):
    _, body = request(portal, "GET", "/")
    assert portal.static_url("portal.css") in body and portal.static_url("theme.js") in body
    response, css = request(portal, "GET", portal.static_url("portal.css"))
    assert response.status == 200 and response.getheader("Content-Type").startswith("text/css")
    assert "immutable" in response.getheader("Cache-Control") and "@font-face" in css
    for path in ("/static/portal.css", "/static/portal.css?v=old"):  # unversioned or stale: a day only
        assert request(portal, "GET", path)[0].getheader("Cache-Control") == "public, max-age=86400"
    for path in ("/static/../server.py", "/static/nope.css", "/nope"):
        assert request(portal, "GET", path)[0].status == 404


def test_pages_are_never_cached_and_head_has_no_body(portal):
    response, body = request(portal, "HEAD", "/")
    assert response.status == 200 and body == "" and response.getheader("Cache-Control") == "no-store"


def test_a_session_expires(portal, monkeypatch):
    cookie = session(portal)
    later = time.time() + 8 * 86400
    monkeypatch.setattr(server.time, "time", lambda: later)
    response, _ = request(portal, "GET", "/verify", headers={"Cookie": cookie})
    assert response.status == 401
