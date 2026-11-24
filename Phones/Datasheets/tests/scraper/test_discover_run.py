"""`discover`: brands read page by page, kept in phones.tsv, resumed from disk, topped up with
--new, and what is reported when pages are missing or fail."""

from types import SimpleNamespace

import pytest

from src.scraper import discover
from src.scraper.config import BASE
from src.scraper.discover import Scope
from src.scraper.errors import Offline, Unavailable
from src.scraper.net import Net
from src.scraper.store import read_tsv, write_tsv

from .support import FakeTransport, brand_index, device, http_error, listing_page

ACME = {"brand": "acme", "id": "1", "name": "Acme", "url": "acme-phones-1.php", "devices": None}


def args(**changes):
    """The parsed arguments of `discover`, defaults overridden by `changes`."""
    base = {
        "from_year": 2023,
        "to_year": 2026,
        "brand": None,
        "refresh": False,
        "new": False,
        "heuristic": False,
    }
    return SimpleNamespace(**{**base, **changes})


def page_url(slug, bid, page):
    """The URL of a brand's listing page `page`."""
    if page == 1:
        return f"{BASE}{slug}-phones-{bid}.php"
    return f"{BASE}{slug}-phones-f-{bid}-0-p{page}.php"


def serve_brand(site, slug, bid, pages, linked=None):
    """Serve a brand's listing pages (lists of devices); the page bar links `linked` pages."""
    for number, devices in enumerate(pages, 1):
        html = listing_page(devices, linked or len(pages), slug, bid)
        site.route(page_url(slug, bid, number), html.encode())


def serve_index(site, *brands):
    """Serve makers.php3 with the given (slug, id, name, count) brands."""
    site.route(BASE + "makers.php3", brand_index(*brands).encode())


def serve_watches(site, slug, bid, devices):
    """Serve the brand's smartwatch filter page."""
    html = listing_page(devices, 1, slug, bid)
    site.route(f"{BASE}{slug}-phones-f-{bid}-20.php", html.encode())


def save(data, name, html):
    """Save a listing page as an earlier run would have."""
    (data.listings_dir).mkdir(parents=True, exist_ok=True)
    (data.listings_dir / f"{name}.html").write_text(html, encoding="utf-8")


def rows(data):
    """phones.tsv as {slug: (brand, kind, announced)}."""
    return {
        s: (r["brand"], r["kind"], r["announced"]) for s, r in read_tsv(data.phones_tsv).items()
    }


@pytest.fixture(name="acme")
def acme_fixture(site):
    """A brand of six devices over two pages: a phone, a tablet, a rumor, an old phone, a
    watch, and a plain 'phone' that the brand's smartwatch filter reveals as a watch."""
    serve_index(site, ("acme", 1, "Acme", 6))
    serve_brand(
        site,
        "acme",
        1,
        [
            [
                device("acme_one-1", "Acme One", when="Mar 2025"),
                device("acme_pad-2", "Acme Pad", "Android tablet", "2025"),
                device("acme_rumor-3", "Acme Rumor", when=""),
                device("acme_old-4", "Acme Old", when="Jan 2019"),
            ],
            [
                device("acme_watch-5", "Acme Watch S", "smartwatch", "Q2 2024"),
                device("acme_gear-6", "Acme Gear", "phone", "2024"),
            ],
        ],
    )
    serve_watches(site, "acme", 1, [device("acme_gear-6", "Acme Gear", "phone", "2024")])
    return site


@pytest.mark.usefixtures("acme")
def test_discover_keeps_devices_in_range_and_marks_watches(net, data, capsys):
    """The default run reads every page, keeps in-range devices (rumors and old ones are
    skipped) with their kind, and recognises a watch hidden behind a 'phone' blurb."""
    discover.cmd_discover(net, args())
    assert rows(data) == {
        "acme_gear-6": ("acme", "watch", "2024"),
        "acme_one-1": ("acme", "phone", "2025 Mar"),
        "acme_pad-2": ("acme", "tablet", "2025"),
        "acme_watch-5": ("acme", "watch", "2024 Q2"),
    }
    err = capsys.readouterr().err
    assert (
        "Acme: 1 phones, 1 tablets, 2 watches in range; 6 devices read; pages read: 2 of 2" in err
    )
    assert "data/phones.tsv: 4 devices in range, 1 phones" in err


@pytest.mark.usefixtures("acme")
def test_discover_saves_every_page_and_a_marker_for_the_brand(net, data):
    """Index, pages and the smartwatch filter are saved with provenance; the marker records
    that the brand was read in one pass."""
    discover.cmd_discover(net, args())
    saved = sorted(p.name for p in data.listings_dir.iterdir())
    assert saved == [
        "acme-p1.html",
        "acme-p1.json",
        "acme-p2.html",
        "acme-p2.json",
        "acme-watches-p1.html",
        "acme-watches-p1.json",
        "acme.done",
        "makers.html",
        "makers.json",
    ]
    assert "pages read: 2 of 2" in (data.listings_dir / "acme.done").read_text(encoding="utf-8")


def test_a_second_run_reads_everything_from_disk(acme, net, data):
    """A brand with its marker is not downloaded again: no request, same phones.tsv."""
    discover.cmd_discover(net, args())
    first = data.phones_tsv.read_bytes()
    acme.calls.clear()
    acme.routes.clear()  # any request would now fail the test
    discover.cmd_discover(net, args())
    assert not acme.calls
    assert data.phones_tsv.read_bytes() == first


def test_refresh_downloads_everything_again(acme, net):
    """--refresh downloads the index and all pages again, in one pass, replacing the rows."""
    discover.cmd_discover(net, args())
    count = len(acme.calls)
    discover.cmd_discover(net, args(refresh=True))
    assert len(acme.calls) == 2 * count


def test_an_interrupted_pass_is_redone_entirely(acme, net, data):
    """Pages without the brand's marker are mixed-moment pages: all are downloaded again."""
    discover.cmd_discover(net, args())
    (data.listings_dir / "acme.done").unlink()
    acme.calls.clear()
    discover.cmd_discover(net, args())
    assert page_url("acme", 1, 2) in acme.urls()


def test_the_refresh_drops_the_marker_before_downloading(acme, net, data):
    """If a refresh fails half way the old marker is gone, so nothing mixed counts as done."""
    discover.cmd_discover(net, args())
    acme.routes = [r for r in acme.routes if "-p2" not in r[0]]
    acme.route(page_url("acme", 1, 2), http_error(500))
    with pytest.raises(Unavailable, match="could not be read"):
        discover.cmd_discover(net, args(refresh=True))
    assert not (data.listings_dir / "acme.done").exists()


@pytest.mark.usefixtures("acme")
def test_year_range_option(net, data):
    """--from/--to choose the years kept."""
    discover.cmd_discover(net, args(from_year=2025, to_year=2025))
    assert set(rows(data)) == {"acme_one-1", "acme_pad-2"}


def test_brand_option_by_slug_or_name(site, net, data):
    """--brand picks brands by slug or by name, in any case."""
    serve_index(site, ("acme", 1, "Acme", 1), ("zeta_co", 2, "Zeta Co", 1))
    serve_brand(site, "acme", 1, [[device("acme_one-1", "Acme One")]])
    serve_brand(site, "zeta_co", 2, [[device("zeta_one-9", "Zeta One")]])
    discover.cmd_discover(net, args(brand=["ZETA co"]))
    assert set(rows(data)) == {"zeta_one-9"}
    discover.cmd_discover(net, args(brand=["acme"]))
    assert set(rows(data)) == {"zeta_one-9", "acme_one-1"}  # other brands' rows are kept


def test_unknown_brand_is_an_error(site, net):
    """No such brand: the run stops with a message."""
    serve_index(site, ("acme", 1, "Acme", 1))
    with pytest.raises(SystemExit, match="no such brand"):
        discover.cmd_discover(net, args(brand=["nokia", "bogus"]))


@pytest.mark.parametrize("flag", ["refresh", "heuristic"])
def test_new_cannot_be_combined(net, flag):
    """--new needs the network and cannot go with --refresh or --heuristic."""
    with pytest.raises(SystemExit, match="--new needs the network"):
        discover.cmd_discover(net, args(new=True, **{flag: True}))


def test_new_cannot_be_offline():
    """--new with --offline is refused, before anything is read."""
    offline = Net(FakeTransport(offline=True))
    with pytest.raises(SystemExit, match="--new needs the network"):
        discover.cmd_discover(offline, args(new=True))


@pytest.mark.usefixtures("acme")
def test_rereading_a_brand_replaces_its_rows(net, data):
    """Devices that left the listing do not linger in phones.tsv; other brands are untouched."""
    data.phones_tsv.parent.mkdir(parents=True)
    data.phones_tsv.write_text(
        "slug\tbrand\tkind\tannounced\nacme_gone-9\tacme\tphone\t2024\n"
        "zeta_a-1\tzeta\tphone\t2024\n",
        encoding="utf-8",
    )
    discover.cmd_discover(net, args())
    assert "acme_gone-9" not in rows(data) and "zeta_a-1" in rows(data)


def test_a_count_shortfall_is_reported(site, net, capsys):
    """Fewer devices read than the brand index declares is named at the end."""
    serve_index(site, ("acme", 1, "Acme", 7))
    serve_brand(site, "acme", 1, [[device("acme_one-1", "Acme One")]])
    discover.cmd_discover(net, args())
    assert "devices read differ from the brand index count: Acme 1/7" in capsys.readouterr().err


def test_the_unlinked_last_page_is_found_from_the_index_total(site, net, data, capsys):
    """The page bar links 2 pages but the index total (120) means a 3rd exists: it is read."""
    serve_index(site, ("acme", 1, "Acme", 120))
    serve_brand(site, "acme", 1, [[device("a-1", "A")], [device("b-2", "B")]], linked=2)
    site.route(page_url("acme", 1, 3), listing_page([device("c-3", "C")], 2, "acme", 1).encode())
    discover.cmd_discover(net, args())
    assert set(rows(data)) == {"a-1", "b-2", "c-3"}
    assert "pages read: 3 of 3 (p3-p3 not linked by gsmarena)" in capsys.readouterr().err


def test_an_index_total_that_is_too_high_is_tolerated(site, net, data, capsys):
    """If the unlinked page does not exist (404) the brand simply has the linked pages."""
    serve_index(site, ("acme", 1, "Acme", 120))
    serve_brand(site, "acme", 1, [[device("a-1", "A")], [device("b-2", "B")]], linked=2)
    site.route(page_url("acme", 1, 3), http_error(404))
    discover.cmd_discover(net, args())
    assert set(rows(data)) == {"a-1", "b-2"}
    assert "pages read: 2 of 2" in capsys.readouterr().err


def test_a_missing_linked_page_fails_the_brand(site, net):
    """A page the bar does link must exist: its failure is the brand's failure."""
    serve_index(site, ("acme", 1, "Acme", 2))
    serve_brand(site, "acme", 1, [[device("a-1", "A")], []], linked=2)
    site.route(page_url("acme", 1, 2), http_error(404))
    with pytest.raises(Unavailable, match="1 brand"):
        discover.cmd_discover(net, args())


def test_one_failing_brand_does_not_stop_the_others(site, net, data, capsys):
    """The other brands are read and kept; the run then fails, naming the brand to retry."""
    serve_index(site, ("acme", 1, "Acme", 1), ("zeta", 2, "Zeta", 1))
    site.route(page_url("acme", 1, 1), b"<html>junk from a proxy</html>")
    serve_brand(site, "zeta", 2, [[device("zeta_one-9", "Zeta One")]])
    with pytest.raises(Unavailable, match="1 brand.* could not be read, run it again: Acme"):
        discover.cmd_discover(net, args())
    assert set(rows(data)) == {"zeta_one-9"}
    assert "Acme: FAILED" in capsys.readouterr().err


def test_heuristic_reads_the_head_and_the_tail_only(site, net, data):
    """Paging stops once two pages hold only older devices; the tail is then read backwards
    until a page has nothing in range, because stragglers collect on the last page."""
    old = [device("o-1", "Old", when="2019")]
    serve_index(site, ("acme", 1, "Acme", 1))
    serve_brand(
        site,
        "acme",
        1,
        [
            [device("new-1", "New", when="2025")],  # p1
            old,  # p2
            old,  # p3
            old,  # p4 (never read)
            old,  # p5
            old + [device("late-2", "Straggler", when="2024")],  # p6
        ],
    )
    discover.cmd_discover(net, args(heuristic=True))
    read = [u.rsplit("-", 1)[-1] for u in site.urls() if "-phones-" in u]
    assert read == ["1.php", "p2.php", "p3.php", "p6.php", "p5.php"]
    assert set(rows(data)) == {"new-1", "late-2"}
    marker = (data.listings_dir / "acme.done").read_text(encoding="utf-8")
    assert "pages read: 3 of 6, tail p5-p6" in marker


def test_heuristic_does_not_report_count_shortfalls(site, net, capsys):
    """Reading fewer pages on purpose is not a shortfall."""
    serve_index(site, ("acme", 1, "Acme", 40))
    serve_brand(site, "acme", 1, [[device("new-1", "New")]])
    discover.cmd_discover(net, args(heuristic=True))
    assert "differ from the brand index" not in capsys.readouterr().err


# --- smartwatch filter ---


def test_smartwatch_slugs_follow_the_filters_next_buttons(site, net, data):
    """Every page of the brand's smartwatch filter is read."""
    first = listing_page([device("w-1", "W1", "phone")], 1, "acme", 1)
    first += '<a href="acme-phones-f-1-20-p2.php" class="prevnextbutton" title="Next page">'
    second = listing_page([device("w-2", "W2", "phone")], 1, "acme", 1)
    site.route(f"{BASE}acme-phones-f-1-20.php", first.encode())
    site.route(f"{BASE}acme-phones-f-1-20-p2.php", second.encode())
    assert discover.smartwatch_slugs(net, ACME, refresh=False) == {"w-1", "w-2"}
    assert (data.listings_dir / "acme-watches-p2.html").exists()


def test_smartwatch_slugs_unavailable_offline(data):
    """Offline and not saved: None, so the caller can say the filter is missing."""
    offline = Net(FakeTransport(offline=True))
    assert discover.smartwatch_slugs(offline, ACME, refresh=False) is None
    assert not data.listings_dir.exists()


def test_only_plain_phones_on_the_filter_become_watches(site, net):
    """A phone listed on the smartwatch filter turns into a watch; tablets stay tablets."""
    serve_watches(site, "acme", 1, [device("p-1", "P", "phone"), device("t-2", "T", "tablet")])
    devices = [
        {"slug": "p-1", "kind": "phone", "type": "phone"},
        {"slug": "t-2", "kind": "tablet", "type": "tablet"},
        {"slug": "q-3", "kind": "phone", "type": "phone"},
    ]
    assert discover.mark_smartwatches(net, ACME, devices, refresh=False) is True
    assert [d["kind"] for d in devices] == ["watch", "tablet", "phone"]
    assert devices[0]["type"] == "watch"


def test_smartwatch_filter_is_only_asked_for_plain_phones_in_range(site, net):
    """No in-range device whose blurb says just 'phone': no extra request."""
    serve_index(site, ("acme", 1, "Acme", 2))
    serve_brand(
        site,
        "acme",
        1,
        [[device("a-1", "A", "Android smartphone"), device("f-2", "Feature", "phone", "2015")]],
    )
    discover.cmd_discover(net, args())
    assert not [u for u in site.urls() if "-20.php" in u]


# --- offline ---


def offline_net():
    """A Net that never requests anything."""
    return Net(FakeTransport(offline=True))


def test_offline_without_the_index_stops():
    """The index must be saved: otherwise Offline propagates (exit status 3)."""
    with pytest.raises(Offline):
        discover.cmd_discover(offline_net(), args(offline=True))


def test_offline_skips_a_brand_whose_first_page_is_not_saved(data, capsys):
    """The brand is named as needing the network; the run itself succeeds."""
    save(data, "makers", brand_index(("acme", 1, "Acme", 1)))
    discover.cmd_discover(offline_net(), args())
    err = capsys.readouterr().err
    assert "Acme: skipped, page 1 not saved locally" in err
    assert f"1 item(s) need the network:\n  Acme: {page_url('acme', 1, 1)}" in err


def test_offline_rebuilds_phones_from_saved_pages_and_reports_what_is_missing(data, capsys):
    """Saved page 1 is used; the missing page 2 and the smartwatch filter are reported."""
    save(data, "makers", brand_index(("acme", 1, "Acme", 2)))
    save(data, "acme-p1", listing_page([device("a-1", "A", "phone")], 2, "acme", 1))
    discover.cmd_discover(offline_net(), args())
    assert set(rows(data)) == {"a-1"}
    err = capsys.readouterr().err
    assert "INCOMPLETE, not saved locally: " + page_url("acme", 1, 2) in err
    assert "Acme: smartwatch filter page missing offline" in err
    assert not (data.listings_dir / "acme.done").exists()  # nothing was downloaded in a pass


def test_offline_heuristic_tail_missing(data, capsys):
    """With --heuristic, a tail page that is not saved is reported and the head is kept."""
    old = [device("o-1", "Old", when="2019")]
    save(data, "makers", brand_index(("acme", 1, "Acme", 1)))
    for number, devices in enumerate([[device("n-1", "N", "Android smartphone")], old, old], 1):
        save(data, f"acme-p{number}", listing_page(devices, 4, "acme", 1))  # p4, the tail, is not
    discover.cmd_discover(offline_net(), args(heuristic=True))
    assert set(rows(data)) == {"n-1"}
    assert "pages read: 3 of 4; INCOMPLETE, not saved locally: " + page_url("acme", 1, 4) in (
        capsys.readouterr().err
    )


# --- discover --new ---


@pytest.fixture(name="known")
def known_fixture(site, data):
    """Acme as an earlier run left it: pages 1 and 2 saved, a marker, two rows in phones.tsv."""
    save(data, "acme-p1", listing_page([device("one-1", "One")], 2, "acme", 1))
    save(data, "acme-p2", listing_page([device("two-2", "Two", when="2024")], 2, "acme", 1))
    (data.listings_dir / "acme.done").write_text("2026-01-01T00:00:00Z\tpages read: 2 of 2\n")
    data.phones_tsv.write_text(
        "slug\tbrand\tkind\tannounced\n"
        "one-1\tacme\tphone\t2025 Mar\ntwo-2\tacme\tphone\t2024 (kept as is)\n",
        encoding="utf-8",
    )
    serve_index(site, ("acme", 1, "Acme", 2))
    return site


def test_new_adds_the_new_devices_and_flags_the_brand_as_mixed(known, net, data, capsys):
    """A new device on page 1 shifts the others: it is added, existing rows are untouched,
    the marker goes (a plain `discover` re-reads the brand) and the brand is named."""
    serve_brand(
        known,
        "acme",
        1,
        [
            [device("new-9", "New", when="Oct 2026"), device("one-1", "One")],
            [device("two-2", "Two")],
        ],
    )
    discover.cmd_discover(net, args(new=True))
    table = read_tsv(data.phones_tsv)
    assert table["new-9"]["announced"] == "2026 Oct"
    assert table["two-2"]["announced"] == "2024 (kept as is)"
    assert not (data.listings_dir / "acme.done").exists()
    err = capsys.readouterr().err
    assert "Acme: 1 new phones, 0 tablets, 0 watches; pages read: 2 of 2" in err
    assert "listing pages changed for 1 brand(s)" in err and err.rstrip().endswith("Acme")


def test_new_with_nothing_new_reads_one_page_and_keeps_the_marker(known, net, data, capsys):
    """Same devices on page 1: one request, nothing changes, nothing to re-read."""
    serve_brand(known, "acme", 1, [[device("one-1", "One")], [device("two-2", "Two")]])
    before = data.phones_tsv.read_bytes()
    discover.cmd_discover(net, args(new=True))
    assert (data.listings_dir / "acme.done").exists()
    assert data.phones_tsv.read_bytes() == before
    assert [u for u in known.urls() if "-phones-" in u] == [page_url("acme", 1, 1)]
    err = capsys.readouterr().err
    assert "pages read: 1 of 2" in err and "listing pages changed" not in err


def test_new_ignores_a_page_whose_boilerplate_changed(known, net, data):
    """Only the list of devices matters: other changes on the page (visitor's country...)."""
    html = listing_page([device("one-1", "One")], 2, "acme", 1) + "<p>visitor from FR</p>"
    known.route(page_url("acme", 1, 1), html.encode())
    discover.cmd_discover(net, args(new=True))
    assert (data.listings_dir / "acme.done").exists()


def test_new_finds_a_hidden_watch_among_new_devices(known, net, data):
    """A new plain-'phone' device is checked against the smartwatch filter too."""
    serve_brand(known, "acme", 1, [[device("w-7", "Gear", "phone", "2026")], []])
    serve_watches(known, "acme", 1, [device("w-7", "Gear", "phone", "2026")])
    discover.cmd_discover(net, args(new=True))
    assert read_tsv(data.phones_tsv)["w-7"]["kind"] == "watch"


def test_new_stops_when_the_next_page_does_not_exist(site, net, data):
    """Beyond the linked pages a 404 just ends the read (the index total was generous)."""
    serve_index(site, ("acme", 1, "Acme", 120))
    serve_brand(site, "acme", 1, [[device("n-1", "New")]], linked=1)
    site.route(page_url("acme", 1, 2), http_error(404))
    discover.cmd_discover(net, args(new=True))
    assert "n-1" in rows(data)


def test_new_failure_of_a_linked_page_fails_the_brand(known, net):
    """A linked page that cannot be read is the brand's failure, like in a full read."""
    serve_brand(known, "acme", 1, [[device("new-9", "New")], []])
    known.route(page_url("acme", 1, 2), http_error(404))
    with pytest.raises(Unavailable, match="could not be read"):
        discover.cmd_discover(net, args(new=True))


def test_scope_defaults_to_reading_every_page():
    """The scope's heuristic flag is off unless asked."""
    assert not Scope(2023, 2026).heuristic


def test_heuristic_tail_pages_that_do_not_exist_are_skipped(site, net, data):
    """The index total promises pages 5-6 that gsmarena does not have: they are passed over
    and the tail is read back from the last page that exists."""
    old = [device("o-1", "Old", when="2019")]
    serve_index(site, ("acme", 1, "Acme", 300))
    serve_brand(site, "acme", 1, [[device("new-1", "New")], old, old, old], linked=4)
    for page in (5, 6):
        site.route(page_url("acme", 1, page), http_error(404))
    discover.cmd_discover(net, args(heuristic=True))
    marker = (data.listings_dir / "acme.done").read_text(encoding="utf-8")
    assert "pages read: 3 of 6, tail p4-p6 (p5-p6 not linked by gsmarena)" in marker


def test_new_reads_every_page_when_each_has_new_devices(site, net, capsys):
    """If even the last page of the brand still has new devices the read simply ends there."""
    serve_index(site, ("acme", 1, "Acme", 1))
    serve_brand(site, "acme", 1, [[device("new-1", "New")]])
    discover.cmd_discover(net, args(new=True))
    assert "pages read: 1 of 1" in capsys.readouterr().err


def test_offline_with_a_page_missing_keeps_the_brands_other_rows(data, capsys):
    """phones.tsv already lists the brand from an online run; offline, page 2 is not saved.
    The phones only on page 2 are not seen, but stay: the brand was not read in full."""
    write_tsv(
        {
            "a-1": {"slug": "a-1", "brand": "acme", "kind": "phone", "announced": "2025-03"},
            "b-2": {"slug": "b-2", "brand": "acme", "kind": "phone", "announced": "2024-01"},
        },
        data.phones_tsv,
    )
    save(data, "makers", brand_index(("acme", 1, "Acme", 2)))
    save(data, "acme-p1", listing_page([device("a-1", "A", "phone")], 2, "acme", 1))
    discover.cmd_discover(offline_net(), args())
    assert set(rows(data)) == {"a-1", "b-2"}
    assert "INCOMPLETE, not saved locally: " + page_url("acme", 1, 2) in capsys.readouterr().err
