"""The catalogue's search, facets and sort, and the datasheet text, on the real dataset."""

import copy
import datetime as dt
from dataclasses import replace
import re
from urllib.parse import unquote

import pytest

from phonefinder import catalogue as C
from phonefinder import format as fmt
from phonefinder import prices as P
from phonefinder.amazon import AmazonSku
from phonefinder.datasheet import datasheet_groups
from phonefinder.components import datasheet_rows, query_href


def names(cat, res):
    return [i["slug"] for i in res.get("items", [])]


def test_default_search_returns_everything_newest_first(catalogue):
    r = C.search(catalogue, C.Query())
    assert r["total"] == r["catalogueSize"] == len(catalogue.phones)
    assert r["pageCount"] == -(-r["total"] // r["perPage"]) and len(r["items"]) == r["perPage"]
    dates = [catalogue.by_slug[s].facts["date"] for s in names(catalogue, r)]
    assert dates == sorted(dates, reverse=True)


def test_filters_narrow_the_results(catalogue):
    q = C.Query(price=(100, 300), features=["5g"], battery=(5000, None))
    r = C.search(catalogue, q, with_items=False)
    want = [
        p
        for p in catalogue.phones
        if 100 <= (p.facts["price"] or -1) <= 300 and p.facts["5g"] and (p.facts["battery"] or 0) >= 5000
    ]
    assert r["total"] == len(want) > 0


def test_charging_chipset_and_oled_filters(catalogue):
    r = C.search(catalogue, C.Query(charging=65), with_items=False)
    assert r["total"] == sum(1 for p in catalogue.phones if (p.facts["charging"] or 0) >= 65) > 0
    # Each threshold counts the phones with at least that many watts, on the other filters in force.
    assert r["facets"]["charging"] == {
        str(t): sum(1 for p in catalogue.phones if (p.facts["charging"] or 0) >= t) for t in C.THRESHOLDS["charging"]
    }
    vendor = catalogue.vendors[0]
    r = C.search(catalogue, C.Query(vendor=[vendor]), with_items=False)
    assert r["total"] == sum(1 for p in catalogue.phones if p.facts["vendor"] == vendor) > 0
    counts = {o["value"]: o["count"] for o in r["facets"]["vendor"]}
    assert counts[vendor] == r["total"] and sum(counts.values()) <= len(catalogue.phones)
    # Names as a buyer knows them: Samsung Exynos, not Exynos.
    assert set(catalogue.vendors) <= {
        "Qualcomm",
        "MediaTek",
        "Unisoc",
        "Google Tensor",
        "Samsung Exynos",
        "Apple Silicon",
        "Huawei Kirin",
    }
    assert {"Google Tensor", "Samsung Exynos", "Apple Silicon", "Huawei Kirin"} <= set(catalogue.vendors)
    # The empty state names the control as the frontend does ("chip"), so its "Reset" button can clear it.
    r = C.search(catalogue, C.Query(vendor=["Apple Silicon"], features=["jack"]), with_items=False)
    assert r["total"] == 0 and {"chip", "jack"} <= set(r["relax"]) and "vendor" not in r["relax"]
    r = C.search(catalogue, C.Query(features=["oled"]), with_items=False)
    assert r["total"] == sum(1 for p in catalogue.phones if p.facts["oled"]) > 0
    assert r["facets"]["features"]["oled"] == r["total"]
    assert all("OLED" in (p.rec["display"]["type"]["technology"]).upper() for p in catalogue.phones if p.facts["oled"])


def test_facets_ignore_their_own_filter(catalogue):
    brand = catalogue.brands[0]
    r = C.search(catalogue, C.Query(brand=[brand]), with_items=False)
    counts = {b["value"]: b["count"] for b in r["facets"]["brand"]}
    assert counts[brand] == r["total"]
    assert sum(1 for c in counts.values() if c) > 1  # other brands still show what choosing them would give
    assert sum(counts.values()) == len(catalogue.phones)


def test_relax_says_what_removing_a_filter_brings_back(catalogue):
    q = C.Query(price=(100, 300), brand=["Samsung"], features=["5g"])
    r = C.search(catalogue, q, with_items=False)
    for n in r["relax"].values():
        assert n >= r["total"]
    without_brand = C.search(catalogue, C.Query(price=(100, 300), features=["5g"]), with_items=False)
    assert r["relax"]["brand"] == without_brand["total"]


def test_price_sort_leaves_out_unpriced_phones_and_counts_them(catalogue):
    """The catalogue holds only priced phones, so nothing is hidden; the rule still holds for one without a price."""
    r = C.search(catalogue, C.Query(sort="price", dir="asc"))
    assert r["hiddenBySort"] == 0 and r["total"] == len(catalogue.phones)
    prices = [catalogue.by_slug[s].facts["price"] for s in names(catalogue, r)]
    assert prices == sorted(prices)
    cat = copy.deepcopy(catalogue)
    for ph in cat.phones[:7]:
        ph.facts["price"] = None
    r = C.search(cat, C.Query(sort="price", dir="asc"))
    assert r["hiddenBySort"] == 7 and r["total"] == len(cat.phones) - 7


def test_sort_puts_phones_without_the_value_last(catalogue):
    r = C.search(
        catalogue,
        C.Query(sort="battery", dir="desc", page=C.search(catalogue, C.Query(), with_items=False)["pageCount"]),
    )
    vals = [catalogue.by_slug[s].facts["battery"] for s in names(catalogue, r)]
    seen_none = False
    for v in vals:
        seen_none = seen_none or v is None
        assert not (seen_none and v is not None)


def test_page_is_clamped(catalogue):
    assert C.search(catalogue, C.Query(page=-5), with_items=False)["page"] == 1
    r = C.search(catalogue, C.Query(page=10**9), with_items=False)
    assert r["page"] == r["pageCount"]


def test_search_is_tolerant_about_spaces_and_punctuation(catalogue):
    ph = next(
        p for p in catalogue.phones if p.rec["name"] == "Samsung Galaxy S25" or p.rec["name"].endswith("Galaxy S25")
    )
    for q in ("galaxy s25", "galaxy-s25", "galaxys25", "SAMSUNG GALAXY S25"):
        assert (
            ph.rec["slug"] in names(catalogue, C.search(catalogue, C.Query(q=q)))
            or C.search(catalogue, C.Query(q=q), with_items=False)["total"] > 24
        )


def test_did_you_mean_offers_the_real_count(catalogue):
    r = C.search(catalogue, C.Query(q="samsng"), with_items=False)
    assert r["total"] == 0 and r["didYouMean"]["q"] == "samsung"
    assert r["didYouMean"]["count"] == C.search(catalogue, C.Query(q="samsung"), with_items=False)["total"]


def test_parse_range():
    assert (
        C.parse_range("200-400") == (200, 400)
        and C.parse_range("200-") == (200, None)
        and C.parse_range("-400") == (None, 400)
    )
    assert (
        C.parse_range("abc") == (None, None)
        and C.parse_range("a-b") == (None, None)
        and C.parse_range(None) == (None, None)
    )


def test_query_href_uses_the_frontend_parameters():
    assert query_href(C.Query()) == "/"
    assert (
        query_href(C.Query(price=(100, 300), features=["5g"], sort="battery"))
        == "/?price=100-300&f=5g&sort=battery&dir=desc"
    )
    assert query_href(C.Query(price=(None, 300.5), weight=185)) == "/?price=-300.5&weight=185"


def test_query_href_keeps_every_filter(catalogue):
    """The "Show all N" link opens the catalogue on the same N phones: every filter the count used is in it."""
    q = C.Query(
        q="galaxy",
        brand=["Samsung"],
        year=(2025, None),
        ram=8,
        storage=256,
        refresh=120,
        charging=45,
        vendor=["Qualcomm", "MediaTek"],
        features=["5g", "oled"],
        battery=(4000, None),
    )
    href = query_href(q)
    assert href == (
        "/?q=galaxy&brand=Samsung&year=2025-&battery=4000-&chip=Qualcomm%2CMediaTek"
        "&refresh=120&charging=45&ram=8&storage=256&f=5g%2Coled"
    )
    params = {k: unquote(v) for k, v in (x.split("=", 1) for x in href[2:].split("&"))}
    back = C.Query(
        q=params["q"],
        brand=params["brand"].split(","),
        year=C.parse_range(params["year"]),
        battery=C.parse_range(params["battery"]),
        refresh=int(params["refresh"]),
        charging=int(params["charging"]),
        vendor=params["chip"].split(","),
        ram=int(params["ram"]),
        storage=int(params["storage"]),
        features=params["f"].split(","),
    )
    assert C.search(catalogue, back, with_items=False)["total"] == C.search(catalogue, q, with_items=False)["total"]


def test_datasheet_has_glance_and_groups(catalogue):
    keys = ("price", "battery", "screen", "weight", "charging", "ram")
    ph = next(p for p in catalogue.phones if all(p.facts[k] for k in keys))
    d = C.datasheet(catalogue, ph)
    assert [g["label"] for g in d["glance"]] == ["Price", "Battery", "Screen", "Weight", "Charging", "RAM"]
    assert d["groups"] and d["fullName"] == ph.rec["name"] and d["priceNote"].startswith("Lowest price on idealo.it")


def test_glance_is_three_meters_or_six(catalogue):
    """The page lays the meters out three to a row: a phone gets three, six, or none (fewer than three values)."""
    sizes = {len(C.glance(catalogue, p)) for p in catalogue.phones}
    assert sizes <= {0, 3, 6} and {3, 6} <= sizes
    for p in catalogue.phones:
        have = sum(1 for k in ("price", "battery", "screen", "weight", "charging", "ram") if p.facts[k])
        assert len(C.glance(catalogue, p)) == (6 if have >= 6 else 3 if have >= 3 else 0), p.rec["slug"]
    bare = copy.deepcopy(catalogue.phones[0])
    for k in ("battery", "screen", "weight", "charging", "ram"):
        bare.facts[k] = None
    assert C.glance(catalogue, bare) == []


# Odd strings the formatter must never produce, checked on every datasheet of the catalogue.
ODD = {
    "empty brackets": re.compile(r"\(\s*\)|\[\s*\]"),
    "trailing comma": re.compile(r",\s*$"),
    "double comma": re.compile(r",\s*,"),
    "placeholder": re.compile(r"\b(None|nan|NaN|null)\b"),
    "edge space": re.compile(r"^\s|\s$"),
    "empty": re.compile(r"^$"),
}


def test_every_datasheet_renders_without_odd_strings(catalogue):
    bad: dict[str, tuple] = {}
    for ph in catalogue.phones:
        for g in datasheet_groups(ph.rec):
            for r in g.get("rows", []):
                for name, pat in ODD.items():
                    if pat.search(r["value"]) or pat.search(r["label"]):
                        bad.setdefault(name, (ph.rec["slug"], r["label"], r["value"][:80]))
    assert not bad, bad


@pytest.mark.parametrize(
    "text,scope,want", [("Quad-core", "USA", "Quad-core (USA)"), ("", "INT", "(INT)"), ("Quad-core", None, "Quad-core")]
)
def test_scoped(text, scope, want):
    assert fmt.scoped(text, scope) == want


def test_the_datasheet_has_no_price_row_of_its_own(catalogue):
    """The only price on a datasheet is idealo's (the header and Versions): GSMArena's would contradict it."""
    for ph in catalogue.phones:
        labels = {r["label"] for g in datasheet_groups(ph.rec) for r in g.get("rows", [])}
        assert "Price" not in labels, ph.rec["slug"]


def test_new_means_released_in_the_last_three_months(catalogue):
    today = dt.date(2026, 11, 20)
    new = [p for p in catalogue.phones if C.is_new(p, today)]
    assert new
    for p in catalogue.phones:
        if p.released is None or p.released > today:
            assert not C.is_new(p, today), p.rec["slug"]  # no date, or not released yet
        else:
            assert C.is_new(p, today) == ((today - p.released).days <= C.NEW_DAYS)
    ph = new[0]
    assert C.card_of(ph, today)["new"] is True and "new" not in ph.card  # the stored card stays untouched
    old = next(p for p in catalogue.phones if p.released and (today - p.released).days > 400)
    assert "new" not in C.card_of(old, today)
    assert C.is_new(ph, ph.released + dt.timedelta(days=C.NEW_DAYS)) and not C.is_new(
        ph, ph.released + dt.timedelta(days=C.NEW_DAYS + 1)
    )


OPTIONAL_FIELDS = [
    ("launch", "status", "state"),
    ("display", "type", "technology"),
    ("network", "technologies"),
    ("sound", "loudspeaker", "present"),
]


def _without(rec, path):
    """A copy of the record without the field at `path` (nothing happens where the record lacks it)."""
    out = copy.deepcopy(rec)
    node = out
    for key in path[:-1]:
        node = node.get(key) if isinstance(node, dict) else None
        if node is None:
            return out
    if isinstance(node, dict):
        node.pop(path[-1], None)
    return out


def test_records_without_the_optional_schema_fields_still_render(catalogue):
    """The schema lets a record lack these fields; the app must read and render it all the same."""
    for ph in catalogue.phones:
        rec = ph.rec
        for path in OPTIONAL_FIELDS:
            rec = _without(rec, path)
        facts = C._facts(rec, ph.price)  # pylint: disable=protected-access
        assert fmt.card(rec)["slug"] == rec["slug"]
        assert fmt.table_cells(rec, facts)
        assert datasheet_groups(rec)


def test_the_catalogue_is_the_phones_with_a_price_and_the_price_is_idealos_lowest(catalogue):
    """facts, card, cells and the datasheet's note agree, and every phone has a price: one idealo has no offer for
    is not in the catalogue."""
    assert 500 < len(catalogue.phones) < 1000  # of about 2,300 datasheets
    for ph in catalogue.phones:
        assert ph.facts["price"] == ph.price.amount and ph.card["price"] == fmt.eur(ph.price.amount)
        assert ph.cells["price"] == ph.card["price"] and C.price_note(ph)
        assert C.datasheet(catalogue, ph)["priceNote"] == C.price_note(ph)
        assert C.datasheet(catalogue, ph).get("priceUrl") == ph.price.url  # absent when idealo gives no page


def test_the_datasheet_prices_every_configuration_and_the_card_does_not(catalogue):
    for ph in catalogue.phones:
        skus = ph.price.skus
        assert skus and skus[0].amount == ph.price.amount and skus[0].idealo_id == ph.price.idealo_id
        assert [k.amount for k in skus] == sorted(k.amount for k in skus)
        d = C.datasheet(catalogue, ph)
        vs = d["versions"]
        listed = [l for v in vs for l in v.get("listings", [])]
        assert sorted(l["name"] for l in listed) == sorted(k.name for k in skus)  # each one, once
        assert {l.get("href") for l in listed} == {k.url for k in skus}  # each with its own page
        assert d["price"] in {v.get("price") for v in vs}  # the phone's price is its cheapest line's
        assert [v.get("price") for v in vs if v.get("source")] == [d["price"]]  # one line holds it, marked
        assert [v["label"] for v in vs].count(C.OTHER_LISTINGS) <= 1 and C.PRICES_GROUP not in str(d["groups"])
        assert "versions" not in ph.card and "skus" not in ph.card


GB8, GB12 = {"amount": 8, "unit": "GB"}, {"amount": 12, "unit": "GB"}


def sku(name: str, amount: float, i: int, memory=None, url=None) -> P.Sku:
    return P.Sku(name, amount, 3 if i != 3 else 1, i, url, memory)


def listing(name: str, price: str, offers: str = "3 offers", href: str | None = None) -> dict:
    return {"name": name, "price": price, "offers": offers, **({"href": href} if href else {})}


def test_a_configuration_is_priced_by_its_cheapest_listing(catalogue):
    internal = [
        {"storage": {"amount": 256, "unit": "GB"}, "ram": GB8},
        {"storage": {"amount": 512, "unit": "GB"}, "ram": GB8},
        {"storage": {"amount": 1, "unit": "TB"}, "ram": GB12},
        {"storage": {"amount": 256, "unit": "GB"}, "ram": GB8},  # listed twice: one line
        {"ram": GB12},  # no storage: not a configuration
    ]
    skus = (
        sku("Acme One", 700, 1),  # idealo's listing of the model as a whole
        sku("Acme One 256GB Blue", 749, 2, (8, 256), "https://www.idealo.it/confronta-prezzi/2/a.html"),
        sku("Acme One 256GB Red", 760, 3, (8, 256)),
        sku("Acme One 1TB Black", 1100, 4, (12, 1024)),
        sku("Acme One 64GB", 1200, 5, (4, 64)),  # (never, Prices checks) not one of GSMArena's
    )
    ph = catalogue.phones[0]
    ph = replace(
        ph,
        rec={**ph.rec, "memory": {"internal": internal}},
        price=replace(ph.price, amount=700, idealo_id=1, skus=skus),
    )
    assert C.versions(ph) == [
        {
            "label": "256 GB · 8 GB RAM",
            "price": "€749",
            "detail": "2 listings on idealo.it",
            "listings": [
                listing("Acme One 256GB Blue", "€749", href="https://www.idealo.it/confronta-prezzi/2/a.html"),
                listing("Acme One 256GB Red", "€760", "1 offer"),
            ],
        },
        {"label": "512 GB · 8 GB RAM", "detail": "No listing matched"},  # it may be among the Other listings
        {
            "label": "1 TB · 12 GB RAM",
            "price": "€1,100",
            "detail": "1 listing on idealo.it",
            "listings": [listing("Acme One 1TB Black", "€1,100")],
        },
        {
            "label": "64 GB · 4 GB RAM",  # known to Prices, not on this datasheet: a line of its own
            "price": "€1,200",
            "detail": "1 listing on idealo.it",
            "listings": [listing("Acme One 64GB", "€1,200")],
        },
        {
            "label": C.OTHER_LISTINGS,
            "price": "€700",
            "detail": "1 listing, configuration unknown",
            "source": True,  # the phone's cheapest product: the price above
            "listings": [listing("Acme One", "€700")],
        },
    ]
    assert C.price_group(ph)["rows"][:2] == [
        {"label": "256 GB · 8 GB RAM", "value": "from €749, 2 listings on idealo.it"},
        {"label": "512 GB · 8 GB RAM", "value": "No listing matched"},
    ]
    placed = replace(ph, price=replace(ph.price, idealo_id=2, skus=skus[1:]))  # every configuration known
    assert [(v["detail"], v.get("source")) for v in C.versions(placed)] == [
        ("2 listings on idealo.it", True),
        ("Not on idealo.it", None),  # an empty one is unsold, even with a line not on the datasheet
        ("1 listing on idealo.it", None),
        ("1 listing on idealo.it", None),
    ]
    # a configuration GSMArena gives no RAM for is matched on its storage
    feature = replace(
        ph,
        rec={**ph.rec, "memory": {"internal": [{"storage": {"amount": 4, "unit": "MB"}}]}},
        price=replace(ph.price, skus=(sku("Acme 105", 20, 9, (None, 4 / 1024)),)),
    )
    assert C.versions(feature) == [
        {"label": "4 MB", "price": "€20", "detail": "1 listing on idealo.it", "listings": [listing("Acme 105", "€20")]}
    ]
    pair_label = C._pair_label  # pylint: disable=protected-access
    assert [pair_label(*p) for p in ((512, 4096), (12288, 1048576), (None, 512), (None, 4))] == [
        "4 GB · 512 MB RAM",
        "1 TB · 12 GB RAM",
        "512 MB",
        "4 MB",  # whole MB: never "4.096 MB"
    ]
    # Prices compares whole MB and writes no ram_gb for a RAM under 512 KB: the keys meet the same way here
    tiny = replace(
        ph,
        rec={
            **ph.rec,
            "memory": {"internal": [{"storage": {"amount": 4, "unit": "MB"}, "ram": {"amount": 256, "unit": "KB"}}]},
        },
        price=replace(ph.price, idealo_id=9, skus=(sku("Acme 105", 20, 9, (None, 4 / 1024)),)),
    )
    assert [(v["label"], v.get("price")) for v in C.versions(tiny)] == [("4 MB · 256 KB RAM", "€20")]
    assert C.versions(replace(ph, price=None))[0]["detail"] == "Not on idealo.it"
    assert C.price_group(replace(ph, price=None, rec={**ph.rec, "memory": {}})) is None


def test_the_assistants_datasheet_has_the_prices_too(catalogue):
    ph = max(catalogue.phones, key=lambda p: len(p.price.skus))
    got = datasheet_rows(catalogue, ph.rec["slug"], [C.PRICES_GROUP.upper()])
    assert list(got["groups"]) == [C.PRICES_GROUP] and got["available_groups"][0] == C.PRICES_GROUP
    assert list(got["groups"][C.PRICES_GROUP]) == [v["label"] for v in C.versions(ph)]


@pytest.mark.parametrize("amount,text", [(250.5, "€251"), (249.5, "€250"), (837.9, "€838"), (1158.49, "€1,158")])
def test_prices_round_halves_up_as_people_do(amount, text):
    assert fmt.eur(amount) == text


def test_versions_of_one_configuration(catalogue):
    internal = [
        {"storage": {"amount": 256, "unit": "GB"}, "ram": GB8},
        {"storage": {"amount": 1, "unit": "TB"}, "ram": GB12},
        {"storage": {"amount": 1, "unit": "TB"}, "ram": {"amount": 16, "unit": "GB"}},
    ]
    skus = (
        sku("Acme One", 700, 1),  # configuration unknown
        sku("Acme One 256GB Blue", 749, 2, (8, 256)),
        sku("Acme One 1TB Black", 1100, 4, (12, 1024)),
    )
    ph = catalogue.phones[0]
    ph = replace(ph, rec={**ph.rec, "memory": {"internal": internal}}, price=replace(ph.price, idealo_id=1, skus=skus))

    def labels(**k) -> list[str]:
        return [v["label"] for v in C.versions(ph, **k)]

    # what was asked has listings of its own: the unknown ones are another matter
    assert labels(storage_gb=256) == ["256 GB · 8 GB RAM"]
    assert labels(storage_gb=1024, ram_gb=12) == ["1 TB · 12 GB RAM"]
    # one asked for has none: it may be among the unknown ones, shown too
    assert labels(storage_gb=1024) == ["1 TB · 12 GB RAM", "1 TB · 16 GB RAM", C.OTHER_LISTINGS]
    assert C.versions(ph, storage_gb=1024, ram_gb=16)[0]["detail"] == "No listing matched"
    assert labels(ram_gb=8) == ["256 GB · 8 GB RAM"]
    with pytest.raises(C.UiError, match="Its configurations: 256 GB · 8 GB RAM, 1 TB · 12 GB RAM, 1 TB · 16 GB RAM"):
        C.versions(ph, storage_gb=512)
    bare = replace(ph, rec={**ph.rec, "memory": {}}, price=replace(ph.price, skus=skus[:1]))
    with pytest.raises(C.UiError, match="none listed"):
        C.versions(bare, storage_gb=256)


DAY = dt.date(2026, 11, 24)


def shop(title: str, amount: float, asin: str, memory=None) -> AmazonSku:
    return AmazonSku(title, amount, asin, f"https://www.amazon.it/dp/{asin}", DAY, memory)


def amazon_listing(title: str, price: str, asin: str) -> dict:
    return {"name": title, "price": price, "seen": "24 Nov 2026", "href": f"https://www.amazon.it/dp/{asin}"}


def acme(catalogue, amazon: tuple, idealo=True):
    """The first phone, with three configurations, idealo's products (the 256 GB, and one of unknown configuration)
    and the given Amazon.it listings."""
    internal = [
        {"storage": {"amount": 256, "unit": "GB"}, "ram": GB8},
        {"storage": {"amount": 512, "unit": "GB"}, "ram": GB8},
        {"storage": {"amount": 1, "unit": "TB"}, "ram": GB12},
    ]
    skus = (sku("Acme One", 700, 1), sku("Acme One 256GB Blue", 749, 2, (8, 256))) if idealo else ()
    ph = catalogue.phones[0]
    return replace(
        ph,
        rec={**ph.rec, "memory": {"internal": internal}},
        price=replace(ph.price, idealo_id=1, skus=skus),
        amazon=amazon,
    )


def test_amazon_listings_go_on_the_line_of_their_configuration(catalogue):
    ph = acme(
        catalogue,
        (
            shop("Acme One 256 GB Blue", 779, "B000000001", (8, 256)),
            shop("Acme One 256 GB Red", 799, "B000000002", (8, 256)),
            shop("Acme One 1 TB", 1199, "B000000003", (12, 1024)),  # idealo has none of this one
            shop("Acme One", 690, "B000000004"),  # configuration unknown
        ),
    )
    got = C.versions(ph)
    assert [v["label"] for v in got] == ["256 GB · 8 GB RAM", "512 GB · 8 GB RAM", "1 TB · 12 GB RAM", C.OTHER_LISTINGS]
    assert got[0]["price"] == "€749" and got[0]["detail"] == "1 listing on idealo.it"  # idealo's, as before
    assert got[0]["amazon"] == {
        "price": "€779",
        "detail": "2 listings on Amazon.it",
        "listings": [
            amazon_listing("Acme One 256 GB Blue", "€779", "B000000001"),
            amazon_listing("Acme One 256 GB Red", "€799", "B000000002"),
        ],
    }
    assert "amazon" not in got[1] and got[1]["detail"] == "No listing matched"  # silence: Amazon.it has few phones
    # sold on Amazon.it only: no idealo price, and the line says so
    assert got[2] == {
        "label": "1 TB · 12 GB RAM",
        "detail": "No listing matched",
        "amazon": {
            "price": "€1,199",
            "detail": "1 listing on Amazon.it",
            "listings": [amazon_listing("Acme One 1 TB", "€1,199", "B000000003")],
        },
    }
    assert got[3]["detail"] == "1 listing, configuration unknown" and got[3]["source"] is True
    assert got[3]["amazon"]["price"] == "€690"
    # idealo's price and its source line are idealo's alone, whatever Amazon.it asks
    assert [v["price"] for v in got if v.get("source")] == ["€700"]


def test_listings_on_amazon_it_alone_are_other_listings_and_new_configurations_get_a_line(catalogue):
    ph = acme(
        catalogue,
        (shop("Acme One", 690, "B000000004"), shop("Acme One 64 GB", 299, "B000000005", (4, 64))),
        idealo=False,
    )
    ph = replace(ph, price=replace(ph.price, skus=(sku("Acme One 256GB Blue", 749, 2, (8, 256)),)))  # none unknown
    got = C.versions(ph)
    assert [v["label"] for v in got] == [
        "256 GB · 8 GB RAM",
        "512 GB · 8 GB RAM",
        "1 TB · 12 GB RAM",
        "64 GB · 4 GB RAM",
        C.OTHER_LISTINGS,
    ]
    assert got[3]["detail"] == "Not on idealo.it" and got[3]["amazon"]["price"] == "€299"  # not on this datasheet
    other = got[4]
    assert other["detail"] == C.CONFIGURATION_UNKNOWN and "price" not in other and "source" not in other
    assert other["amazon"]["listings"] == [amazon_listing("Acme One", "€690", "B000000004")]


def test_amazon_listings_follow_the_configuration_asked_for(catalogue):
    ph = acme(
        catalogue,
        (shop("Acme One 256 GB", 779, "B000000001", (8, 256)), shop("Acme One", 690, "B000000004")),
    )

    def labels(**k) -> list[str]:
        return [v["label"] for v in C.versions(ph, **k)]

    # both shops have the 256 GB: the unplaced listings are another matter
    assert labels(storage_gb=256) == ["256 GB · 8 GB RAM"]
    # idealo has the 256 GB, Amazon.it has none: the one of unknown configuration may be it
    only_idealo = replace(ph, amazon=(shop("Acme One", 690, "B000000004"),))
    assert [v["label"] for v in C.versions(only_idealo, storage_gb=256)] == ["256 GB · 8 GB RAM", C.OTHER_LISTINGS]
    assert C.versions(only_idealo, storage_gb=256)[1]["detail"] == C.CONFIGURATION_UNKNOWN
    # with no listing of unknown configuration, Amazon.it says nothing of the lines it has none for
    assert "amazon" not in C.versions(replace(ph, amazon=()), storage_gb=256)[0]


def test_the_price_rows_name_both_shops_when_the_phone_has_both(catalogue):
    ph = acme(catalogue, (shop("Acme One 256 GB", 779, "B000000001", (8, 256)),))
    group = C.price_group(ph)
    assert group["title"] == C.PRICES_GROUP_BOTH == "Versions on idealo.it and Amazon.it"
    assert group["rows"][0] == {
        "label": "256 GB · 8 GB RAM",
        "value": "from €749, 1 listing on idealo.it · from €779, 1 listing on Amazon.it",
    }
    assert group["rows"][1]["value"] == "No listing matched"  # no word of Amazon.it where it has none
    assert C.price_group(replace(ph, amazon=()))["title"] == C.PRICES_GROUP
    # the group is found by either title, whichever the phone's is
    both = datasheet_rows(
        replace(catalogue, phones=[ph], by_slug={ph.rec["slug"]: ph}), ph.rec["slug"], [C.PRICES_GROUP]
    )
    assert list(both["groups"]) == [C.PRICES_GROUP_BOTH]
    assert C.datasheet(catalogue, replace(ph, amazon=()))["versions"] == C.versions(replace(ph, amazon=()))


def test_the_datasheet_has_the_listings_and_the_cards_do_not(amazon_catalogue):
    ph = amazon_catalogue.by_slug["apple_iphone_17-14050"]
    d = C.datasheet(amazon_catalogue, ph)
    assert d["versions"][0]["amazon"]["price"] == "€949"
    assert d["price"] == ph.card["price"] and "amazon" not in ph.card  # the catalogue's price is idealo's alone
    assert ph.facts["price"] == ph.price.amount
    assert [p.rec["slug"] for p in amazon_catalogue.phones if p.amazon] == ["apple_iphone_17-14050"]
