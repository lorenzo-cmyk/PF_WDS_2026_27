"""`pages`: the page of each notebook asked for, from the site with Wayback as the fallback, saved
with its provenance; failures kept in failed.tsv."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import json
from types import SimpleNamespace

import pytest

from src.scraper import pages
from src.scraper.config import BASE, CAPTURE_TRIES, CDX
from src.scraper.errors import LiveBlocked, Offline, Unavailable
from src.scraper.net import Net
from src.scraper.store import read_failed
from src.scraper.util import sha256

from .support import FakeTransport, http_error, notebook_page

URL = f"{BASE}Acemagic-AX15.815767.0.html"
OTHER = f"{BASE}Asus-Zenbook.900001.0.html"
PAGE = notebook_page().encode()
WAYBACK = "https://web.archive.org/web/"
CAPTURES = json.dumps([["timestamp"], ["20260101000000"], ["20260723193754"]]).encode()
BLOCK = b"<html><title>Just a moment...</title></html>"


def run(net, *targets, refresh=False, limit=None):
    """Run `pages`."""
    pages.cmd_pages(net, SimpleNamespace(targets=list(targets), refresh=refresh, limit=limit))


def meta_of(data, nbc_id=815767):
    return json.loads((data.pages_dir / f"{nbc_id}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "item, expected",
    [
        (URL, (815767, URL)),
        ("815767", (815767, f"{BASE}Notebook.815767.0.html")),
        (" 815767 ", (815767, f"{BASE}Notebook.815767.0.html")),
        (f"{URL}#top", (815767, f"{URL}#top")),
        ("https://example.test/Acemagic-AX15.815767.0.html", None),  # not the site
        (f"{BASE}Sorting-by-manufacturer.html", None),
        ("nothing", None),
    ],
)
def test_url_of(item, expected):
    assert pages.url_of(item) == expected


def test_targets_come_from_addresses_numbers_and_lists(tmp_path):
    listing = tmp_path / "pages.tsv"
    listing.write_text(f"# url\tnbc_id\n{OTHER}\t900001\tmatched\n\n{URL}\t815767\t\n42\n")
    found = pages.targets_from_args([str(listing), "815767", "nonsense"])
    assert [i for i, _ in found] == [900001, 815767, 42]  # in order, none twice, the rubbish gone
    assert found[1][1] == URL  # the first address given for a page is the one used


def test_the_page_is_saved_as_received_with_its_provenance(site, net, data):
    site.route(URL, PAGE)
    run(net, URL)
    assert (data.pages_dir / "815767.html").read_bytes() == PAGE
    meta = meta_of(data)
    assert meta["source"] == "live" and meta["snapshot"] is None and meta["url"] == URL
    assert (meta["id"], meta["sha256"], meta["bytes"]) == (815767, sha256(PAGE), len(PAGE))
    assert meta["downloaded_at"].endswith("Z")
    assert not list(data.pages_dir.glob("*.part"))
    assert site.urls() == [URL]  # this page and no other


def test_a_number_is_asked_for_with_a_placeholder_name_the_site_corrects(site, net, data):
    site.route(f"{BASE}Notebook.815767.0.html", (PAGE, URL))
    run(net, "815767")
    assert (data.pages_dir / "815767.html").read_bytes() == PAGE


def test_a_saved_page_is_not_downloaded_again(site, net):
    site.route(URL, PAGE)
    run(net, URL)
    run(net, URL)
    assert site.urls() == [URL]


def test_a_page_without_its_provenance_is_downloaded_again(site, net, data):
    site.route(URL, PAGE)
    run(net, URL)
    (data.pages_dir / "815767.json").unlink()
    run(net, URL)
    assert len(site.urls()) == 2


def test_refresh_downloads_it_again_and_a_failed_refresh_keeps_the_old_page(site, net, data):
    newer = notebook_page().replace("Specifications", "Updated").encode()
    site.route(URL, PAGE, newer, http_error(500))
    run(net, URL)
    run(net, URL, refresh=True)
    assert (data.pages_dir / "815767.html").read_bytes() == newer
    site.route(f"{BASE}", http_error(500))
    site.route(CDX, b"[]")
    run(net, URL, refresh=True)  # fails and is named, the saved page stays
    assert (data.pages_dir / "815767.html").read_bytes() == newer
    assert 815767 in read_failed()


def test_limit_stops_after_that_many_pages(site, net, data):
    site.route(URL, PAGE)
    site.route(OTHER, notebook_page(900001, "Asus-Zenbook").encode())
    run(net, URL, OTHER, limit=1)
    assert [p.name for p in sorted(data.pages_dir.glob("*.html"))] == ["815767.html"]


def test_no_target_is_an_error(net):
    with pytest.raises(Unavailable, match="no page to download"):
        run(net, "nonsense")


SERVED = f"{WAYBACK}20260723193754id_/{URL}"
ANOTHER = notebook_page(900001, "Asus-Zenbook").encode()


def test_a_page_that_says_it_is_another_notebooks_is_not_saved(site, net, data):
    """The site redirects an address it no longer knows to another notebook's page."""
    site.route(URL, ANOTHER)
    site.route(CDX, b"[]")
    run(net, URL)  # the run goes on: the page is named in failed.tsv
    assert not (data.pages_dir / "815767.html").exists()
    assert "served the page of 900001" in read_failed()[815767]["reason"]


def test_a_page_that_is_not_a_notebook_page_is_not_saved(site, net, data):
    site.route(URL, b"<html><h1>Login</h1></html>")
    site.route(CDX, b"[]")
    run(net, URL)
    assert "not a notebook page" in read_failed()[815767]["reason"]
    assert not list(data.pages_dir.glob("*.html"))


@pytest.mark.parametrize("live", [http_error(429), http_error(403), BLOCK, http_error(503)])
def test_when_the_site_does_not_serve_the_page_wayback_does(site, net, data, live, capsys):
    site.route(URL, live)
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, (PAGE, SERVED))
    run(net, URL)
    assert (data.pages_dir / "815767.html").read_bytes() == PAGE
    meta = meta_of(data)
    assert meta["source"] == "wayback" and meta["snapshot"] == "2026-07-23T19:37:54Z"
    assert meta["snapshot_url"] == SERVED.replace("id_/", "/", 1) and meta["live_note"]
    assert "trying Wayback" in capsys.readouterr().err
    assert not read_failed()


def test_a_capture_of_another_notebooks_page_is_skipped_for_the_next(site, net, data):
    site.route(URL, http_error(429))
    site.route(CDX, json.dumps([["timestamp"], ["20250101000000"], ["20260101000000"]]).encode())
    site.route(
        WAYBACK,
        (ANOTHER, SERVED),
        (PAGE, f"{WAYBACK}20250101000000id_/{URL}"),
    )
    run(net, URL)
    meta = meta_of(data)
    assert meta["snapshot"] == "2025-01-01T00:00:00Z"
    assert len(meta["wayback_skipped"]) == 1 and "the page of 900001" in meta["wayback_skipped"][0]


def test_captures_are_asked_for_in_one_lookup(site, net):
    site.route(URL, http_error(429))
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, (PAGE, SERVED))
    run(net, URL)
    assert len(site.urls("cdx")) == 1 and f"limit=-{CAPTURE_TRIES}" in site.urls("cdx")[0]
    assert len(site.urls("wayback")) == 1


def test_a_blocked_site_and_no_capture_leave_the_page_for_later(site, net, data, capsys):
    site.route(URL, http_error(429))
    site.route(CDX, b"[]")
    with pytest.raises(LiveBlocked, match="1 page\\(s\\) left for later"):
        run(net, URL)
    assert not (data.pages_dir / "815767.html").exists()
    assert not read_failed()  # not a failure: a later run may get through
    assert "left for later" in capsys.readouterr().err


def test_one_failing_page_does_not_stop_the_others_and_a_later_success_clears_it(site, net, data):
    site.route(URL, http_error(404), PAGE)
    site.route(OTHER, ANOTHER)
    site.route(CDX, b"[]")
    run(net, URL, OTHER)
    assert set(read_failed()) == {815767} and (data.pages_dir / "900001.html").exists()
    assert data.failed.read_text(encoding="utf-8").startswith("failed_at\tid\treason")
    run(net, URL)
    assert not read_failed() and not data.failed.exists()


def test_no_wayback_never_asks_the_archive(site, data):
    site.route(URL, http_error(429))
    with pytest.raises(LiveBlocked):
        run(Net(site, no_wayback=True), URL)
    assert site.urls() == [URL] and not list(data.pages_dir.glob("*.html"))


def test_wayback_only_never_asks_the_site(site, data):
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, (PAGE, SERVED))
    run(Net(site, wayback_only=True), URL)
    assert URL not in site.urls()
    assert meta_of(data)["source"] == "wayback" and meta_of(data)["live_note"] == "--wayback-only"


def test_wayback_only_without_a_capture_is_a_failed_page(site):
    site.route(CDX, b"[]")
    run(Net(site, wayback_only=True), URL)
    assert read_failed()[815767]["reason"] == "no wayback capture"


def test_a_proxy_swap_gets_the_page_from_the_site_without_wayback(site, data):
    """With --socks5 a block swaps the proxy and the page comes from the site after all."""
    site.route(URL, http_error(429), PAGE)
    site.swap_answers = [True]
    run(Net(site), URL)
    assert meta_of(data)["source"] == "live" and not site.urls("cdx")


def test_offline_needs_the_saved_page():
    site = FakeTransport(offline=True)
    with pytest.raises(Offline):
        run(Net(site), URL)


def test_the_summary_counts_where_the_pages_came_from(site, net, capsys):
    site.route(URL, PAGE)
    site.route(OTHER, http_error(429))
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, (ANOTHER.replace(b"900001", b"900001"), SERVED))
    run(net, URL)
    assert "1 pages from the site, 0 from Wayback, 0 failed, 0 left for later" in (
        capsys.readouterr().err
    )


def test_a_number_is_a_page_even_when_a_file_of_that_name_exists(tmp_path, monkeypatch):
    (tmp_path / "815767").write_text(f"{OTHER}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert [i for i, _ in pages.targets_from_args(["815767"])] == [815767]


def test_finish_cleans_the_part_files_of_an_interrupted_write_and_snapshots_failures(data):
    data.pages_dir.mkdir(parents=True, exist_ok=True)
    (data.pages_dir / "5.html.part").write_bytes(b"half")
    state = pages.PagesRun()
    state.failed[5] = {"failed_at": "t", "id": 5, "reason": "r"}
    state.finish()
    assert not list(data.pages_dir.glob("*.part")) and set(read_failed()) == {5}


def test_finish_leaves_part_files_while_a_worker_is_still_writing(data, monkeypatch):
    data.pages_dir.mkdir(parents=True, exist_ok=True)
    (data.pages_dir / "5.html.part").write_bytes(b"half")
    monkeypatch.setattr(pages, "workers_alive", lambda: True)
    pages.PagesRun().finish()
    assert (data.pages_dir / "5.html.part").exists()


def test_finish_writes_failed_tsv_while_a_worker_records_failures(data):
    import threading  # pylint: disable=import-outside-toplevel

    state = pages.PagesRun()
    stop = threading.Event()

    def churn():
        n = 0
        while not stop.is_set():
            with state.lock:
                state.failed.pop(n - 100, None)
                state.failed[n] = {"failed_at": "t", "id": n, "reason": "r"}
            n += 1

    thread = threading.Thread(target=churn)
    thread.start()
    try:
        for _ in range(20):
            state.finish()  # iterating the live dict would raise "changed size during iteration"
    finally:
        stop.set()
        thread.join()
    assert data.failed.exists()
