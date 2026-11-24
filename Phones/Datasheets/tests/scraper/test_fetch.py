"""`fetch`: which source a phone's page comes from, saving page, provenance and picture, what
is complete, and how a run reports failures and phones left for later."""

import json
from types import SimpleNamespace
from urllib.parse import quote

import pytest

from src.scraper import fetch
from src.scraper.config import BASE, CDX
from src.scraper.errors import LiveBlocked, Unavailable
from src.scraper.net import Net
from src.scraper.store import read_failed, read_meta

from .support import JPEG, PNG, http_error, spec_page

SLUG = "acme_one-1"
URL = f"{BASE}{SLUG}.php"
TS = "20250601000000"
ARCHIVE = "https://web.archive.org/web/"


def picture_of(slug):
    """The URL of a phone's picture in these tests."""
    return f"https://fdn2.gsmarena.com/vv/bigpic/{slug}.jpg"


def phone_page(slug=SLUG, **kwargs):
    """The spec page of `slug` with its own picture."""
    kwargs.setdefault("picture", picture_of(slug))
    return spec_page(**kwargs)


def serve_wayback(site, slug, html, ts=TS, final_ts=None):
    """Serve a capture of the phone's spec page: the index entry and the archived page."""
    url = f"{BASE}{slug}.php"
    index = json.dumps([["timestamp"], [ts]]).encode()
    site.route(f"{CDX}?url={quote(url, safe='')}", index)
    served = final_ts or ts
    final = f"{ARCHIVE}{served}id_/{url}"
    site.route(f"{ARCHIVE}{ts}id_/{url}", (html.encode(), final))


def serve_no_capture(site, slug):
    """The Wayback index knows no capture of the phone."""
    site.route(f"{CDX}?url={quote(BASE + slug + '.php', safe='')}", b"[]")


def serve_live(site, slug, html):
    """gsmarena serves the phone's page."""
    site.route(f"{BASE}{slug}.php", html.encode() if isinstance(html, str) else html)


def serve_picture(site, slug, data=JPEG):
    """The picture CDN serves the phone's picture."""
    site.route(picture_of(slug), data)


def args(**changes):
    """The parsed arguments of `fetch`."""
    base = {"targets": [], "brand": None, "limit": None, "refresh": False}
    return SimpleNamespace(**{**base, **changes})


def write_tsv(data, *rows):
    """Write phones.tsv from (slug, brand, kind, announced) tuples."""
    lines = ["slug\tbrand\tkind\tannounced"] + ["\t".join(r) for r in rows]
    data.phones_tsv.parent.mkdir(parents=True, exist_ok=True)
    data.phones_tsv.write_text("\n".join(lines) + "\n", encoding="utf-8")


def meta_of(data, slug=SLUG):
    """The provenance file of a saved phone."""
    return read_meta(data.phones_dir / f"{slug}.json")


# --- from_wayback ---


def test_wayback_is_not_asked_with_no_wayback(site):
    """--no-wayback: nothing is requested and the reason is given."""
    net = Net(site, no_wayback=True)
    assert fetch.from_wayback(net, URL, "") == (None, "wayback skipped (--no-wayback)")
    assert not site.calls


def test_wayback_without_a_capture(site, net):
    """No capture in the index: gsmarena will have to do."""
    serve_no_capture(site, SLUG)
    assert fetch.from_wayback(net, URL, "2025 Jan") == (None, "no wayback capture")


def test_a_capture_too_soon_after_the_announcement_is_not_even_downloaded(site, net):
    """Under a month after the announcement: rejected from the index alone."""
    serve_wayback(site, SLUG, phone_page(), ts="20250320000000")
    page, why = fetch.from_wayback(net, URL, "2025 Mar")
    assert page is None
    assert why == "newest wayback capture (2025-03-20T00:00:00Z) is < 1 month after announcement"
    assert [kind for kind, *_ in site.calls] == ["cdx"]


def test_an_acceptable_capture_is_used_with_its_provenance(site, net):
    """Taken more than a month after release: used, and the provenance says why."""
    serve_wayback(site, SLUG, phone_page())
    page, meta = fetch.from_wayback(net, URL, "2025 Feb")
    assert page == phone_page().encode()
    assert meta == {
        "url": URL,
        "source": "wayback",
        "snapshot": "2025-06-01T00:00:00Z",
        "snapshot_url": f"{ARCHIVE}{TS}/{URL}",
        "accepted_because": "capture taken >= 1 month after release (Released 2025, February 07)",
    }


def test_the_capture_actually_served_is_the_one_checked(site, net):
    """Wayback may serve a neighbour of the capture asked for; the rule applies to that one."""
    serve_wayback(site, SLUG, phone_page(), ts="20260101000000", final_ts="20250301000000")
    page, why = fetch.from_wayback(net, URL, "2025 Feb")
    assert page is None
    assert why == "wayback capture 2025-03-01T00:00:00Z is < 1 month after release"


def test_a_served_capture_that_passes_is_recorded_under_its_own_date(site, net):
    """The snapshot date in the provenance is the one served."""
    serve_wayback(site, SLUG, phone_page(), ts="20260101000000", final_ts="20250701000000")
    _, meta = fetch.from_wayback(net, URL, "")
    assert meta["snapshot"] == "2025-07-01T00:00:00Z"


def test_a_final_url_without_a_timestamp_keeps_the_requested_one(site, net):
    """If the final URL has no capture date, the index's date is used."""
    site.route(f"{CDX}?url=", json.dumps([["timestamp"], [TS]]).encode())
    site.route(f"{ARCHIVE}{TS}id_/", (phone_page().encode(), "https://elsewhere.test/"))
    _, meta = fetch.from_wayback(net, URL, "")
    assert meta["snapshot"] == "2025-06-01T00:00:00Z"


@pytest.mark.parametrize(
    ("html", "problem"),
    [
        ("<html>a redirect page</html>", "not a spec page"),
        (spec_page(status="Coming soon"), "gives no release date"),
        (spec_page(status="Released 2025, May 20"), "< 1 month after release"),
    ],
)
def test_captures_that_fail_the_rule_are_refused(site, net, html, problem):
    """Not a spec page, no release date, or too fresh: the page is not used."""
    serve_wayback(site, SLUG, html)
    page, why = fetch.from_wayback(net, URL, "")
    assert page is None and problem in why


def test_a_download_failure_from_wayback_is_a_reason_not_an_error(site, net):
    """When the archive cannot serve the capture the caller moves on to gsmarena."""
    site.route(f"{CDX}?url=", json.dumps([["timestamp"], [TS]]).encode())
    site.route(f"{ARCHIVE}{TS}id_/", http_error(404))
    assert fetch.from_wayback(net, URL, "") == (None, "wayback HTTP 404")


# --- fetch_page ---


def test_fetch_page_prefers_an_acceptable_capture(site, net):
    """When Wayback has a good capture gsmarena is not contacted."""
    serve_wayback(site, SLUG, phone_page())
    data, meta = fetch.fetch_page(net, SLUG, "2025 Feb")
    assert data == phone_page().encode() and meta["source"] == "wayback"
    assert not site.urls("live")


def test_fetch_page_falls_back_to_gsmarena_and_says_why(site, net):
    """No acceptable capture: the live page, with the reason recorded."""
    serve_no_capture(site, SLUG)
    serve_live(site, SLUG, phone_page())
    data, meta = fetch.fetch_page(net, SLUG, "")
    assert data == phone_page().encode()
    assert meta == {
        "url": URL,
        "source": "live",
        "snapshot": None,
        "wayback_note": "no wayback capture",
    }


def test_fetch_page_refuses_a_live_page_that_is_not_a_spec_page(site, net):
    """Whatever gsmarena (or a proxy) returns must be a spec page to be kept."""
    serve_no_capture(site, SLUG)
    serve_live(site, SLUG, "<html>maintenance</html>")
    with pytest.raises(
        Unavailable, match="no wayback capture; gsmarena returned something that is not"
    ):
        fetch.fetch_page(net, SLUG, "")


def test_fetch_page_with_gsmarena_blocking_us_raises_live_blocked(site, net):
    """A block ends the gsmarena requests; the caller defers the phone."""
    serve_no_capture(site, SLUG)
    site.route(URL, http_error(429))
    with pytest.raises(LiveBlocked):
        fetch.fetch_page(net, SLUG, "")


# --- ensure_picture ---


def test_picture_is_downloaded_once_under_its_original_name(site, net, data):
    """The picture is saved with its provenance; the phone's meta points to it."""
    serve_picture(site, SLUG)
    meta = {}
    status = fetch.ensure_picture(net, SLUG, phone_page(), meta)
    assert status == "picture 0 KB (cdn)"
    assert (data.images_dir / f"{SLUG}.jpg").read_bytes() == JPEG
    sidecar = json.loads((data.images_dir / f"{SLUG}.jpg.json").read_text(encoding="utf-8"))
    assert sidecar["source"] == "cdn" and sidecar["bytes"] == len(JPEG)
    assert sidecar["url"] == picture_of(SLUG)
    assert meta["picture"] == {"url": picture_of(SLUG), "file": f"images/{SLUG}.jpg"}


def test_a_saved_picture_is_not_downloaded_again(site, net, data):
    """Variants of a phone share a picture: if the file exists no request is made."""
    data.images_dir.mkdir(parents=True)
    (data.images_dir / f"{SLUG}.jpg").write_bytes(b"old")
    meta = {}
    assert fetch.ensure_picture(net, SLUG, phone_page(), meta) == "picture already saved"
    assert not site.calls
    assert (data.images_dir / f"{SLUG}.jpg").read_bytes() == b"old"
    assert meta["picture"]["file"] == f"images/{SLUG}.jpg"


def test_a_page_without_a_picture_is_noted(site, net):
    """No picture on the page: recorded as such, nothing requested."""
    meta = {}
    assert fetch.ensure_picture(net, SLUG, phone_page(picture=None), meta) == "no picture on page"
    assert meta == {"picture": None} and not site.calls


@pytest.mark.parametrize("name", [".hidden", "..", "a%5Cb"])
def test_an_unsafe_picture_name_is_replaced_by_the_slug(site, net, name):
    """A name that is not safe as a file name becomes <slug>.jpg."""
    url = f"https://fdn2.gsmarena.com/vv/bigpic/{name}"
    serve_picture(site, SLUG)
    site.route(url, PNG)
    html = phone_page(picture=url)
    meta = {}
    fetch.ensure_picture(net, SLUG, html, meta)
    expected = SLUG + ".jpg" if name in (".hidden", "..") else name
    assert meta["picture"]["file"] == f"images/{expected}"


def test_the_picture_can_come_from_wayback(site, net, data):
    """When the CDN fails the Wayback copy is saved, and the sidecar says so."""
    site.route(picture_of(SLUG), http_error(404))
    site.route(ARCHIVE, PNG)
    status = fetch.ensure_picture(net, SLUG, phone_page(), {})
    assert status.endswith("(wayback)")
    assert (
        json.loads((data.images_dir / f"{SLUG}.jpg.json").read_text(encoding="utf-8"))["source"]
        == "wayback"
    )


# --- fetch_one and is_complete ---


def test_is_complete_needs_page_provenance_and_a_picture_note(data):
    """A phone is complete with its page, its provenance and 'picture' in it (even None)."""
    assert not fetch.is_complete(SLUG)
    data.phones_dir.mkdir(parents=True)
    (data.phones_dir / f"{SLUG}.html").write_text("<html>")
    assert not fetch.is_complete(SLUG)
    (data.phones_dir / f"{SLUG}.json").write_text('{"source": "live"}')
    assert not fetch.is_complete(SLUG)
    (data.phones_dir / f"{SLUG}.json").write_text('{"source": "live", "picture": null}')
    assert fetch.is_complete(SLUG)
    (data.phones_dir / f"{SLUG}.json").write_text("{broken")
    assert not fetch.is_complete(SLUG)


def test_fetch_one_saves_page_provenance_and_picture(site, net, data):
    """The raw bytes of the page are saved as they came, with a sidecar describing them."""
    serve_wayback(site, SLUG, phone_page())
    serve_picture(site, SLUG)
    source, message = fetch.fetch_one(net, SLUG, "2025 Feb", refresh=False)
    assert source == "wayback"
    assert message == "wayback 2025-06-01, picture 0 KB (cdn)"
    assert (data.phones_dir / f"{SLUG}.html").read_bytes() == phone_page().encode()
    meta = meta_of(data)
    assert meta["source"] == "wayback" and meta["bytes"] == len(phone_page().encode())
    assert len(meta["sha256"]) == 64 and meta["downloaded_at"].endswith("Z")
    assert meta["picture"]["file"] == f"images/{SLUG}.jpg"
    assert fetch.is_complete(SLUG)


def test_fetch_one_live_page_is_reported_as_gsmarena(site, net, data):
    """A live page's source word is 'gsmarena' in the log and 'live' in the provenance."""
    serve_no_capture(site, SLUG)
    serve_live(site, SLUG, phone_page())
    serve_picture(site, SLUG)
    source, message = fetch.fetch_one(net, SLUG, "", refresh=False)
    assert source == "live" and message.startswith("gsmarena, picture")
    assert meta_of(data)["wayback_note"] == "no wayback capture"


def test_fetch_one_does_not_download_a_saved_page_again(site, net, data):
    """A saved page with its provenance is kept; only the missing picture is fetched."""
    data.phones_dir.mkdir(parents=True)
    (data.phones_dir / f"{SLUG}.html").write_bytes(phone_page().encode())
    (data.phones_dir / f"{SLUG}.json").write_text('{"source": "live"}')
    serve_picture(site, SLUG)
    source, message = fetch.fetch_one(net, SLUG, "", refresh=False)
    assert source is None and message.startswith("page already saved, picture")
    assert site.urls() == [picture_of(SLUG)]
    assert meta_of(data)["picture"]["file"] == f"images/{SLUG}.jpg"


def test_a_page_whose_picture_fails_is_kept_but_not_complete(site, net, data):
    """The page comes first: it stays on disk when the picture cannot be had."""
    serve_wayback(site, SLUG, phone_page())
    site.route(picture_of(SLUG), http_error(404))
    site.route(ARCHIVE + "29991231000000", http_error(404))
    with pytest.raises(Unavailable, match="picture not available"):
        fetch.fetch_one(net, SLUG, "2025 Feb", refresh=False)
    assert (data.phones_dir / f"{SLUG}.html").exists()
    assert "picture" not in meta_of(data)
    assert not fetch.is_complete(SLUG)


def test_refresh_replaces_the_page_only_when_the_download_succeeds(site, net, data):
    """A failed re-download leaves the old page and provenance as they were."""
    data.phones_dir.mkdir(parents=True)
    old = phone_page(name="Old").encode()
    (data.phones_dir / f"{SLUG}.html").write_bytes(old)
    (data.phones_dir / f"{SLUG}.json").write_text('{"source": "live", "picture": null}')
    serve_no_capture(site, SLUG)
    serve_live(site, SLUG, "<html>maintenance</html>")
    with pytest.raises(Unavailable):
        fetch.fetch_one(net, SLUG, "", refresh=True)
    assert (data.phones_dir / f"{SLUG}.html").read_bytes() == old
    assert meta_of(data) == {"source": "live", "picture": None}


def test_refresh_downloads_the_page_again_but_keeps_the_picture(site, net, data):
    """--refresh: a new page, no new picture request when the file exists."""
    serve_no_capture(site, SLUG)
    serve_live(site, SLUG, phone_page())
    serve_picture(site, SLUG)
    fetch.fetch_one(net, SLUG, "", refresh=False)
    site.calls.clear()
    serve_live(site, SLUG, phone_page(name="Acme One v2"))
    source, message = fetch.fetch_one(net, SLUG, "", refresh=True)
    assert source == "live" and "picture already saved" in message
    assert picture_of(SLUG) not in site.urls()
    assert b"Acme One v2" in (data.phones_dir / f"{SLUG}.html").read_bytes()


# --- choosing what to fetch ---


def test_targets_are_slugs_urls_and_files_without_duplicates(tmp_path, capsys):
    """Slugs, spec page URLs and files (comments, blanks, tabs) are all accepted."""
    listing = tmp_path / "list.txt"
    listing.write_text(
        "# my phones\nb_two-2\tacme\tphone\n\n" + URL + "\nnot a phone\n", encoding="utf-8"
    )
    items = [SLUG, f"{BASE}c_three-3.php", str(listing), "makers.php3"]
    assert fetch.targets_from_args(items) == [SLUG, "c_three-3", "b_two-2"]
    err = capsys.readouterr().err
    assert "skipping (not a phone page): 'not a phone'" in err
    assert "skipping (not a phone page): 'makers.php3'" in err


def known_phones():
    """A phones.tsv as dicts: two Acme phones (2024, 2023), a tablet, a Zeta phone."""
    rows = [
        ("a_new-1", "acme", "phone", "2024 Q1"),
        ("a_old-2", "acme", "phone", "2023 Mar"),
        ("a_pad-3", "acme", "tablet", "2023"),
        ("z_one-4", "sony_ericsson", "phone", "2025"),
        ("u_x-5", "acme", "phone", ""),
    ]
    return {
        s: dict(zip(("slug", "brand", "kind", "announced"), (s, b, k, a))) for s, b, k, a in rows
    }


def test_select_slugs_phones_only_oldest_announcement_first():
    """Tablets and watches are never fetched; undated ones go last."""
    assert fetch.select_slugs(args(), known_phones()) == ["a_old-2", "a_new-1", "z_one-4", "u_x-5"]


def test_select_slugs_by_brand_slug_or_name():
    """--brand takes slugs or names, repeated."""
    assert fetch.select_slugs(args(brand=["Sony Ericsson"]), known_phones()) == ["z_one-4"]
    assert fetch.select_slugs(args(brand=["sony_ericsson", "acme"]), known_phones())[-1] == "u_x-5"


def test_select_slugs_targets_replace_phones_tsv():
    """Targets given on the command line are used instead of phones.tsv."""
    assert fetch.select_slugs(args(targets=["x_y-9"]), {}) == ["x_y-9"]


def test_select_slugs_rejects_brand_with_targets():
    """The two selections cannot be mixed."""
    with pytest.raises(SystemExit, match="can't be combined with targets"):
        fetch.select_slugs(args(targets=["x_y-9"], brand=["acme"]), known_phones())


def test_select_slugs_without_phones_tsv_says_what_to_do():
    """An empty phones.tsv asks for `discover` first."""
    with pytest.raises(SystemExit, match="run `uv run python -m src.scraper discover`"):
        fetch.select_slugs(args(), {})


def test_rows_without_a_kind_count_as_phones():
    """Older phones.tsv files have no kind column."""
    assert fetch.select_slugs(args(), {"a-1": {"slug": "a-1", "brand": "x"}}) == ["a-1"]


# --- the command ---


@pytest.fixture(name="shop")
def shop_fixture(site, data):
    """Three phones in phones.tsv: a Wayback one, a live one and a tablet (never fetched)."""
    write_tsv(
        data,
        ("w_one-1", "acme", "phone", "2024"),
        ("l_two-2", "zeta", "phone", "2025"),
        ("t_pad-3", "acme", "tablet", "2024"),
    )
    serve_wayback(site, "w_one-1", phone_page("w_one-1", status="Released 2024, March 05"))
    serve_picture(site, "w_one-1")
    serve_no_capture(site, "l_two-2")
    serve_live(site, "l_two-2", phone_page("l_two-2"))
    serve_picture(site, "l_two-2")
    return site


def test_fetch_downloads_the_pending_phones(shop, net, data, capsys):
    """Every phone is fetched, oldest announcement first; the summary counts the sources."""
    fetch.cmd_fetch(net, args())
    assert fetch.is_complete("w_one-1") and fetch.is_complete("l_two-2")
    assert not (data.phones_dir / "t_pad-3.html").exists()
    assert shop.urls("live") == [f"{BASE}l_two-2.php"]
    err = capsys.readouterr().err
    assert "2 phones, 0 complete, 2 pending, working on 2" in err
    assert "[1/2] w_one-1: wayback 2025-06-01, picture 0 KB (cdn)" in err
    assert "this run: 1 pages from Wayback, 1 from gsmarena, 0 failed, 0 left for later" in err
    assert not data.failed_tsv.exists()


def test_a_second_run_has_nothing_to_do(shop, net, capsys):
    """Complete phones are skipped: no request at all."""
    fetch.cmd_fetch(net, args())
    shop.calls.clear()
    fetch.cmd_fetch(net, args())
    assert not shop.calls
    assert "2 complete, 0 pending, working on 0" in capsys.readouterr().err


@pytest.mark.usefixtures("shop")
def test_limit_caps_the_phones_worked_on(net, capsys):
    """--limit N: at most N pending phones."""
    fetch.cmd_fetch(net, args(limit=1))
    assert fetch.is_complete("w_one-1") and not fetch.is_complete("l_two-2")
    assert "2 pending, working on 1" in capsys.readouterr().err


def test_refresh_downloads_pages_of_complete_phones_again(shop, net):
    """--refresh makes every phone pending again."""
    fetch.cmd_fetch(net, args())
    shop.calls.clear()
    fetch.cmd_fetch(net, args(refresh=True))
    assert len(shop.urls("live")) == 1 and len(shop.urls("cdx")) == 2


def test_targets_are_fetched_even_without_phones_tsv(site, net):
    """Slugs given on the command line need no phones.tsv; the announcement is then unknown."""
    serve_no_capture(site, SLUG)
    serve_live(site, SLUG, phone_page())
    serve_picture(site, SLUG)
    fetch.cmd_fetch(net, args(targets=[URL]))
    assert fetch.is_complete(SLUG)


def test_failures_are_listed_and_retried_until_they_succeed(shop, net, data, capsys):
    """A phone that fails is recorded in failed.tsv with its reason; the others carry on.
    Once it succeeds on a later run it is removed from the list, and the file with it."""
    serve_live(shop, "l_two-2", "<html>maintenance</html>")
    fetch.cmd_fetch(net, args())
    assert fetch.is_complete("w_one-1") and not fetch.is_complete("l_two-2")
    failed = read_failed()
    assert list(failed) == ["l_two-2"]
    assert "not a spec page" in failed["l_two-2"]["reason"]
    err = capsys.readouterr().err
    assert "l_two-2: FAILED (" in err and "1 phone(s) failing, see data/failed.tsv" in err
    serve_live(shop, "l_two-2", phone_page("l_two-2"))
    fetch.cmd_fetch(net, args())
    assert not data.failed_tsv.exists()


@pytest.mark.usefixtures("shop")
def test_old_failures_of_other_phones_are_kept(net, data):
    """failed.tsv keeps the entries of phones this run did not touch."""
    data.failed_tsv.write_text(
        "failed_at\tslug\treason\n2026-01-01T00:00:00Z\tx_old-9\tearlier\n", encoding="utf-8"
    )
    fetch.cmd_fetch(net, args())
    assert list(read_failed()) == ["x_old-9"]


def test_a_blocked_gsmarena_defers_the_phones_that_need_it(shop, net, data, capsys):
    """Phones with an acceptable capture are done; the rest wait, and the run ends with
    LiveBlocked (exit status 2) naming how many are left."""
    shop.route(f"{BASE}l_two-2.php", http_error(429))
    with pytest.raises(LiveBlocked, match="1 phone.s. left for later"):
        fetch.cmd_fetch(net, args())
    assert fetch.is_complete("w_one-1")
    err = capsys.readouterr().err
    assert "left for later: no acceptable wayback capture, gsmarena is blocking us" in err
    assert "1 left for later (needed gsmarena)" in err
    assert not data.failed_tsv.exists()  # deferring is not failing


def test_wayback_only_defers_without_touching_gsmarena(shop, capsys):
    """--wayback-only: phones without an acceptable capture are left for later."""
    net = Net(shop, wayback_only=True)
    shop.route(ARCHIVE + "29991231000000", PNG)  # pictures come from the archive too
    with pytest.raises(LiveBlocked):
        fetch.cmd_fetch(net, args())
    assert not shop.urls("live") and not shop.urls("cdn")
    assert fetch.is_complete("w_one-1")
    assert "no acceptable wayback capture (--wayback-only)" in capsys.readouterr().err


def test_an_interrupted_run_still_saves_failed_tsv(shop, net):
    """Ctrl-C in the second phone: the first phone's failure is already on disk."""
    serve_live(shop, "w_one-1", "<html>unused</html>")
    serve_no_capture(shop, "w_one-1")  # the first phone fails (junk page) ...
    shop.route(f"{BASE}l_two-2.php", KeyboardInterrupt())  # ... the second is interrupted
    with pytest.raises(KeyboardInterrupt):
        fetch.cmd_fetch(net, args())
    assert list(read_failed()) == ["w_one-1"]


def test_only_known_phones_have_an_announcement_to_apply(shop, net, data):
    """The announcement from phones.tsv feeds the 'too early' rule: a capture taken within a
    month of it is not downloaded."""
    write_tsv(data, ("w_one-1", "acme", "phone", "2025 Jun"))
    serve_wayback(shop, "w_one-1", phone_page("w_one-1"), ts="20250610000000")
    serve_live(shop, "w_one-1", phone_page("w_one-1"))
    fetch.cmd_fetch(net, args(targets=["w_one-1"]))
    assert not any(u.startswith(ARCHIVE) for u in shop.urls())
    assert read_meta(data.phones_dir / "w_one-1.json")["source"] == "live"


def test_a_phone_with_a_page_but_no_picture_is_completed_without_counting_a_download(
    site, net, data
):
    """The page saved by an earlier run is not counted as downloaded now; the picture is."""
    data.phones_dir.mkdir(parents=True)
    (data.phones_dir / f"{SLUG}.html").write_bytes(phone_page().encode())
    (data.phones_dir / f"{SLUG}.json").write_text('{"source": "live"}')
    serve_picture(site, SLUG)
    fetch.cmd_fetch(net, args(targets=[SLUG]))
    assert fetch.is_complete(SLUG)


# --- the page is the phone's ---


def test_a_capture_of_another_phones_page_is_refused_for_the_live_one(site, net):
    """Wayback served (after a redirect) another phone's page: refused, gsmarena asked."""
    serve_wayback(site, SLUG, phone_page(canonical="acme_two-2"))
    serve_live(site, SLUG, phone_page(canonical=SLUG))
    data, meta = fetch.fetch_page(net, SLUG, "2025 Feb")
    assert meta["source"] == "live" and data == phone_page(canonical=SLUG).encode()
    assert meta["wayback_note"] == "the capture is the page of acme_two-2"


def test_a_live_page_of_another_phone_is_refused(site, net):
    """gsmarena redirected to another phone's page: not saved under this slug."""
    serve_no_capture(site, SLUG)
    serve_live(site, SLUG, phone_page(canonical="acme_two-2"))
    with pytest.raises(Unavailable, match="gsmarena served the page of acme_two-2"):
        fetch.fetch_page(net, SLUG, "")


def test_a_page_without_a_canonical_link_is_kept(site, net):
    """An old page with no canonical link cannot be checked: it is kept, as before."""
    serve_no_capture(site, SLUG)
    serve_live(site, SLUG, phone_page())
    assert fetch.fetch_page(net, SLUG, "")[1]["source"] == "live"
