"""Reading gsmarena's brand index and listing pages: what a device is, when it was announced,
and the saved copies of the pages."""

import pytest

from src.scraper import discover
from src.scraper.config import BASE
from src.scraper.errors import Offline, Unavailable
from src.scraper.discover import Scope

from .support import brand_index, device, listing_page, spec_page


def test_brands_from_index_sorted_by_name_with_counts():
    """Each brand has its slug, id, name, link and declared device count, sorted by name."""
    html = brand_index(("zeta", 2, "Zeta", 10), ("acme", 1, "ACME &amp; Co", 1472))
    assert discover.brands_from_index(html) == [
        {
            "brand": "acme",
            "id": "1",
            "name": "ACME & Co",
            "url": "acme-phones-1.php",
            "devices": 1472,
        },
        {"brand": "zeta", "id": "2", "name": "Zeta", "url": "zeta-phones-2.php", "devices": 10},
    ]


def test_a_brand_linked_twice_is_one_brand_and_the_count_comes_from_the_table():
    """The same id under two spellings (table and menu) is one brand; the count is kept."""
    menu = '<a href="ulefone_-phones-124.php">Ulefone</a>'
    html = menu + brand_index(("ulefone", 124, "Ulefone", 98))
    (brand,) = discover.brands_from_index(html)
    assert brand["brand"] == "ulefone_" and brand["devices"] == 98


def test_a_brand_with_no_count_has_none():
    """A brand only in the menu has no device count."""
    (brand,) = discover.brands_from_index("<a href=oppo-phones-82.php>Oppo</a>")
    assert brand["devices"] is None


@pytest.mark.parametrize(
    ("blurb", "name", "expected"),
    [
        (
            "Realme C01 Android smartphone. Announced Oct 2026. Features",
            "",
            ("phone", "smartphone"),
        ),
        ("Nokia 110 4G (2024) phone. Announced 2024.", "", ("phone", "phone")),
        ("Acme Pad Android tablet. Announced 2025.", "", ("tablet", "tablet")),
        ("Acme Watch 3 smartwatch. Announced 2025.", "", ("watch", "watch")),
        ("Huawei Watch Fit 4 phone. Announced 2024.", "Huawei Watch Fit 4", ("watch", "watch")),
        ("Acme Band 8 phone. Announced 2024.", "Acme Band 8", ("watch", "watch")),
        ("Acme Bandit phone. Announced 2024.", "Acme Bandit", ("phone", "phone")),
        ("Acme One phone", "", ("phone", "phone")),
        ("", "Acme One", ("phone", "")),
    ],
)
def test_classify(blurb, name, expected):
    """The type is the last word of the blurb's first sentence; watch names override it."""
    assert discover.classify(blurb, name) == expected


def listing_html(*devices):
    """A listing page of the given devices with a page bar up to page 3."""
    return listing_page(devices, last_page=3)


def test_phones_from_listing_reads_every_announcement_form():
    """'Mar 2025', 'Q4 2024', '2023', odd spacing and rumors all give a year and a label."""
    html = (
        '<li><a href="a-1.php"><img src="x" title="A phone. Announced Mar 2025. F"><strong>'
        "<span>A<br>One</span></strong></a></li>"
        '<li><a href="b-2.php"><img src="x" title="B phone. Announced Q4 2024. F"><strong>'
        "<span>B</span></strong></a></li>"
        '<li><a href="c-3.php"><img src="x" title="C phone. Announced  2023."><strong>'
        "<span>C</span></strong></a></li>"
        '<li><a href="d-4.php"><img src="x" title="D phone. Not announced yet."><strong>'
        "<span>D</span></strong></a></li>"
        '<li><a href="e-5.php"><img src="x"><strong><span>E</span></strong></a></li>'
    )
    phones, pages = discover.phones_from_listing(html)
    assert [(p["slug"], p["year"], p["announced"]) for p in phones] == [
        ("a-1", 2025, "2025 Mar"),
        ("b-2", 2024, "2024 Q4"),
        ("c-3", 2023, "2023"),
        ("d-4", None, ""),
        ("e-5", None, ""),
    ]
    assert pages == 1  # no page bar


def test_phones_from_listing_unescapes_slugs_and_blurbs():
    """HTML entities in links and titles are decoded; the name's tags are stripped."""
    html = (
        '<li><a href="samsung_ch&#64;t_333-5634.php"><img src="x" title="Chat &amp; Go phone. '
        'Announced 2024."><strong><span>Chat <b>Go</b></span></strong></a></li>'
    )
    (phone,), _ = discover.phones_from_listing(html)
    assert phone["slug"] == "samsung_ch@t_333-5634"
    assert phone["kind"] == "phone" and phone["year"] == 2024


def test_phones_from_listing_skips_unsafe_links(capsys):
    """A link that is not a safe slug is skipped with a message, the rest is kept."""
    html = listing_html(device("../evil-1", "Evil"), device("good-2", "Good"))
    phones, _ = discover.phones_from_listing(html)
    assert [p["slug"] for p in phones] == ["good-2"]
    assert "skipping unexpected listing link: '../evil-1'" in capsys.readouterr().err


def test_phones_from_listing_reports_the_highest_linked_page():
    """The page bar's highest -pN link is the last page it links."""
    assert discover.phones_from_listing(listing_html(device("a-1", "A")))[1] == 3
    assert discover.phones_from_listing(listing_page((), last_page=1))[1] == 1


def test_slugs_of_ignores_the_rest_of_the_page():
    """Two copies of a page list the same devices whatever else changed in them."""
    one = listing_html(device("a-1", "A"), device("b-2", "B")) + "<p>visitor from IT</p>"
    two = listing_html(device("a-1", "A"), device("b-2", "B")) + "<p>visitor from FR</p>"
    assert discover.slugs_of(one) == discover.slugs_of(two) == ["a-1", "b-2"]
    assert discover.slugs_of(listing_html(device("b-2", "B"))) != discover.slugs_of(one)


def test_in_year_range_is_inclusive_and_skips_rumors():
    """Both ends of the range count; undated devices never do."""
    phones = [{"slug": str(y), "year": y} for y in (2022, 2023, 2026, 2027)]
    phones.append({"slug": "rumor", "year": None})
    kept = discover.in_year_range(phones, Scope(2023, 2026))
    assert [p["slug"] for p in kept] == ["2023", "2026"]


def test_page_path():
    """Page 1 is the brand's own link; later pages follow gsmarena's -f-ID-0-pN pattern."""
    brand = {"brand": "acme", "id": "1", "url": "acme-phones-1.php"}
    assert discover.page_path(brand, 1) == "acme-phones-1.php"
    assert discover.page_path(brand, 3) == "acme-phones-f-1-0-p3.php"


# --- the saved copies ---


def test_listing_downloads_saves_bytes_and_provenance(site, net, data):
    """A listing is saved byte for byte with a sidecar naming URL, source, time and hash."""
    html = listing_page((device("a-1", "A"),)).encode()
    site.route(BASE + "acme-phones-1.php", html)
    assert discover.listing(net, "acme-phones-1.php", "acme-p1", refresh=False) == html.decode()
    assert (data.listings_dir / "acme-p1.html").read_bytes() == html
    meta = (data.listings_dir / "acme-p1.json").read_text(encoding="utf-8")
    assert f'"url": "{BASE}acme-phones-1.php"' in meta and '"source": "live"' in meta
    assert '"sha256"' in meta and '"downloaded_at"' in meta


def test_listing_reuses_the_saved_file_unless_refreshed(site, net, data):
    """A saved page is never downloaded again, except with refresh."""
    saved = data.listings_dir / "acme-p1.html"
    saved.parent.mkdir(parents=True)
    saved.write_bytes(listing_page().encode())
    assert discover.listing(net, "acme-phones-1.php", "acme-p1", refresh=False)
    assert not site.calls
    site.route(BASE + "acme-phones-1.php", listing_page((device("n-9", "New"),)).encode())
    assert "n-9" in discover.listing(net, "acme-phones-1.php", "acme-p1", refresh=True)
    assert "n-9" in saved.read_text(encoding="utf-8")


def test_listing_refuses_and_does_not_save_pages_that_are_not_listings(site, net, data):
    """A page of another kind is Unavailable and leaves nothing on disk."""
    site.route(BASE + "acme-phones-1.php", spec_page().encode())
    with pytest.raises(Unavailable, match="unexpected page"):
        discover.listing(net, "acme-phones-1.php", "acme-p1", refresh=False)
    assert not (data.listings_dir / "acme-p1.html").exists()


def test_listing_offline_without_the_file_raises_offline(net, data):
    """--offline and not saved: Offline (the command turns it into exit status 3)."""
    assert not data.listings_dir.exists()
    net.transport.offline = True
    with pytest.raises(Offline):
        discover.listing(net, "acme-phones-1.php", "acme-p1", refresh=False)
