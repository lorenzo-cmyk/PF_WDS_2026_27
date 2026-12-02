"""The catalogue's search, facets and sort, and the datasheet text, on the made-up dataset (tests/synthetic.py)."""

import dataclasses

from laptopfinder import catalogue as C
from laptopfinder.datasheet import datasheet_groups

BLAZE, AIR, WORK = "acme-blaze-16-b16-101", "acme-air-14-a14-102", "beta-work-15-w15-104"
MAC, CHROME = "apple-macbook-pro-14-m4-pro-105", "beta-chromebook-14-c14-106"
STUDIO, OLD, NITRO = "delta-studio-16-s16-111", "delta-old-15-o15-112", "acme-nitro-15-n15-113"
PRO17 = "delta-pro-17-p17-114"
N = 11  # the laptops of the dataset


def slugs(res):
    return [i["slug"] for i in res.get("items", [])]


def total(cat, **kw):
    return C.search(cat, C.Query(**kw), with_items=False)["total"]


def without(cat, slug, **facts):
    """A copy of the catalogue where one laptop's facts are replaced (None: not listed)."""
    lp = cat.by_slug[slug]
    changed = dataclasses.replace(lp, facts={**lp.facts, **facts})
    return dataclasses.replace(
        cat,
        laptops=[changed if p is lp else p for p in cat.laptops],
        by_slug={**cat.by_slug, slug: changed},
    )


def test_the_catalogue_is_every_datasheet(catalogue):
    assert len(catalogue.laptops) == N and set(catalogue.by_slug) == {lp.rec["slug"] for lp in catalogue.laptops}
    # brands are Notebookcheck's ("Beta", where idealo writes "BETA"; "Deltatech" from the library)
    assert catalogue.brands == ["Acme", "Apple", "Beta", "Delta", "Deltatech", "Gamma"]
    assert catalogue.vendors == ["AMD", "Apple", "Intel", "Qualcomm"]
    assert catalogue.systems == ["ChromeOS", "macOS", "Windows"] and catalogue.snapshot == "2026-11-29"


def test_default_search_is_most_offers_first_and_everything(catalogue):
    r = C.search(catalogue, C.Query())
    assert r["total"] == r["catalogueSize"] == N and r["pageCount"] == 1 and r["perPage"] == 24
    offers = [catalogue.by_slug[s].rec["idealo"]["offers"] for s in slugs(r)]
    assert offers == sorted(offers, reverse=True) and r["didYouMean"] is None
    cheapest = C.search(catalogue, C.Query(sort="price", dir="asc"))
    assert cheapest["items"][0]["cells"]["price"] == "€299"


def test_each_filter_narrows(catalogue):
    pairs = {
        "price": (C.Query(price=(500, 1100)), lambda f: 500 <= f["price"] <= 1100),
        "brand": (C.Query(brand=["Acme", "Apple"]), lambda f: f["brand"] in ("Acme", "Apple")),
        "vendor": (C.Query(vendor=["AMD"]), lambda f: f["vendor"] == "AMD"),
        "use": (C.Query(use=["gaming", "2in1"]), lambda f: bool(f["use"] & {"gaming", "2in1"})),
        "screen": (C.Query(screen=(15, None)), lambda f: (f["screen"] or 0) >= 15),
        "weight": (C.Query(weight=1.4), lambda f: f["weight"] is not None and f["weight"] <= 1.4),
        "battery": (C.Query(battery=(70, None)), lambda f: (f["battery"] or 0) >= 70),
        "refresh": (C.Query(refresh=120), lambda f: (f["refresh"] or 0) >= 120),
        "ram": (C.Query(ram=32), lambda f: (f["ram"] or 0) >= 32),
        "storage": (C.Query(storage=1000), lambda f: (f["storage"] or 0) >= 1000),
        "cpu": (C.Query(cpu=3), lambda f: (f["cpu"] or 0) >= 3),
        "gpu": (C.Query(gpu=2), lambda f: (f["gpu"] or 0) >= 2),
        "oled": (C.Query(features=["oled"]), lambda f: f["oled"]),
        "dgpu": (C.Query(features=["dgpu", "bogus"]), lambda f: f["dgpu"]),
    }
    for key, (q, ok) in pairs.items():
        want = {p.rec["slug"] for p in catalogue.laptops if ok(p.facts)}
        got = set(slugs(C.search(catalogue, q)))
        assert got == want and 0 < len(want) < N, key
    assert slugs(C.search(catalogue, C.Query(os=["macOS"]))) == [MAC]
    assert total(catalogue, os=["Windows"], brand=["Beta"]) == 2 and total(catalogue, os=["Windows", "macOS"]) == N - 1


def test_specific_facts(catalogue):
    f = {s: catalogue.by_slug[s].facts for s in catalogue.by_slug}
    assert f[BLAZE]["perf"] == 7 and f[AIR]["perf"] == 4 and f[PRO17]["perf"] == 8  # cpu class + gpu class
    assert f[BLAZE]["dgpu"] and not f[AIR]["dgpu"] and f[AIR]["oled"] and f[STUDIO]["oled"]
    assert f[BLAZE]["usb4"] and f[PRO17]["usb4"] and f[BLAZE]["hdmi"] and f[BLAZE]["card"] and not f[BLAZE]["wifi7"]
    assert f[AIR]["wifi7"] and not f[NITRO]["card"]
    # the price and offers of the cheapest product the matching is sure of (17 is cheaper, but a medium match);
    # `ram` and `storage` are the datasheet's alone (the page gave no storage size)
    assert f[BLAZE]["price"] == 1499 and f[BLAZE]["offers"] == 12 and f[OLD]["storage"] is None
    assert f[BLAZE]["ram"] == 32 and f[BLAZE]["storage"] == 1000
    assert f[BLAZE]["use"] == {"gaming", "creator"} and f[MAC]["vendor"] == "Apple"


def test_switch_counts(catalogue):
    r = C.search(catalogue, C.Query(), with_items=False)["facets"]["features"]
    assert set(r) == set(C.SWITCHES) and "ai" not in r
    assert (r["dgpu"], r["oled"], r["usb4"], r["wifi7"], r["hdmi"], r["card"]) == (4, 2, 2, 1, N, N - 1)


def test_facets_ignore_their_own_filter(catalogue):
    q = C.Query(brand=["Acme"], ram=16)
    r = C.search(catalogue, q, with_items=False)
    brands = {o["value"]: o["count"] for o in r["facets"]["brand"]}
    # brand counts apply the RAM filter but not the brand one
    assert brands["Acme"] == total(catalogue, brand=["Acme"], ram=16)
    assert brands["Beta"] == total(catalogue, brand=["Beta"], ram=16)
    thresholds = r["facets"]["ram"]
    assert thresholds["32"] == total(catalogue, brand=["Acme"], ram=32)  # the RAM facet drops its own filter
    assert thresholds["8"] >= thresholds["16"] >= thresholds["32"] >= thresholds["64"]
    assert r["facets"]["cpu"].keys() == {"2", "3", "4"} and r["facets"]["gpu"].keys() == {"2", "3", "4"}


def test_option_facets(catalogue):
    r = C.search(catalogue, C.Query(), with_items=False)["facets"]
    use = {o["value"]: o["count"] for o in r["use"]}
    assert use["gaming"] == 2 and use["chromebook"] == 1 and use["2in1"] == 1 and use["ultraportable"] == 3
    assert set(use) == set(C.classes.USE_CASES)
    assert {o["value"]: o["label"] for o in r["use"]}["2in1"] == "2-in-1"
    assert [o["count"] for o in r["use"]] == sorted((o["count"] for o in r["use"]), reverse=True)
    assert [(o["value"], o["count"]) for o in r["os"]] == [("Windows", N - 2), ("ChromeOS", 1), ("macOS", 1)]
    assert {o["value"]: o["count"] for o in r["vendor"]}["Apple"] == 1
    assert sum(o["count"] for o in r["brand"]) == N


def test_histograms_cover_the_laptops_with_the_value(catalogue):
    r = C.search(catalogue, C.Query(), with_items=False)["facets"]
    assert sum(r["price"]["bins"]) == N and r["price"]["stops"] == C.SCALES["price"]
    assert len(r["price"]["bins"]) == (len(C.SCALES["price"]) - 1) * C.BINS_PER_SEGMENT
    assert sum(r["battery"]["bins"]) == N and r["missing"]["price"] == 0 and r["missing"]["battery"] == 0
    cat = without(catalogue, BLAZE, battery=None, cpu=None)
    r = C.search(cat, C.Query(), with_items=False)["facets"]
    assert sum(r["battery"]["bins"]) == N - 1 and r["missing"]["battery"] == 1 and r["missing"]["cpu"] == 1


def test_an_unknown_processor_or_graphics_class_is_kept_by_the_class_filters(catalogue):
    cat = without(catalogue, BLAZE, cpu=None, gpu=None)
    top = C.search(cat, C.Query(cpu=4, gpu=4), with_items=False)
    assert BLAZE in slugs(C.search(cat, C.Query(cpu=4, gpu=4)))  # no class is not a class below the minimum
    assert top["facets"]["missing"]["cpu"] == 1 and top["facets"]["cpu"]["4"] >= 1
    assert BLAZE not in slugs(C.search(cat, C.Query(ram=64)))  # the other thresholds still leave it out when unknown


def test_the_storage_filter_matches_the_datasheet_or_any_product(catalogue):
    """A datasheet with no size is kept when one of its products states enough; an HDD alone does not count."""
    bare = without(catalogue, BLAZE, storage=None, storage_any=None)
    assert BLAZE not in slugs(C.search(bare, C.Query(storage=500)))
    rec = catalogue.by_slug[BLAZE].rec
    assert C.storage_any({**rec, "specs": {**rec["specs"], "storage": {}}, "skus": []}) is None  # nothing stated
    one = {"id": 1, "config": {"storage_gb": 2000, "storage_kind": "SSD"}}
    assert C.storage_any({**rec, "specs": {}, "skus": [one]}) == 2000
    hdd = {"id": 2, "config": {"storage_gb": 4000, "storage_kind": "HDD"}}
    assert C.storage_any({**rec, "specs": {}, "skus": [hdd]}) is None
    assert C.storage_any({**rec, "specs": {"storage": {"gb": 512}}, "skus": [one, hdd]}) == 2000


def test_ram_and_system_filters_read_the_products_when_the_datasheet_is_silent(catalogue):
    rec = catalogue.by_slug[BLAZE].rec
    win = {"id": 1, "config": {"ram_gb": 64, "os": "Windows 11 Home", "os_family": "Windows"}}
    dos = {"id": 2, "config": {"ram_gb": 8, "os": "Free DOS", "os_family": "None"}}
    assert C.ram_any({**rec, "specs": {}, "skus": [win, dos]}) == 64
    assert C.ram_any({**rec, "specs": {"ram": {"gb": 128}}, "skus": [win]}) == 128 and C.ram_any({**rec, "skus": []})
    silent = {**rec, "os_family": None, "skus": [win, dos]}
    assert C.os_any(silent) == {"Windows", "None"} and C.os_any({**rec, "os_family": "macOS", "skus": [win]}) == {
        "macOS"
    }
    assert C.os_any({**rec, "os_family": None, "skus": []}) == set()


def test_relax_says_what_removing_a_filter_brings_back(catalogue):
    r = C.search(catalogue, C.Query(brand=["Acme"], ram=64))
    assert r["total"] == 0 and r["items"] == []
    assert r["relax"] == {"ram": total(catalogue, brand=["Acme"]), "brand": total(catalogue, ram=64)}
    assert r["relax"] == {"ram": 3, "brand": 1}
    assert C.search(catalogue, C.Query(brand=["Acme"], ram=64, price=(None, 100)))["relax"] == {}


def test_sort_puts_laptops_without_the_value_last(catalogue):
    cat = without(catalogue, AIR, weight=None, perf=None)
    r = C.search(cat, C.Query(sort="weight", dir="asc"))
    got = [cat.by_slug[s].facts["weight"] for s in slugs(r)]
    have = [w for w in got if w is not None]
    assert have == sorted(have) and got[: len(have)] == have and got[-1] is None and have[0] == 1.3
    desc = C.search(cat, C.Query(sort="perf", dir="desc"))
    perfs = [cat.by_slug[s].facts["perf"] for s in slugs(desc)]
    assert perfs[-1] is None and perfs[:-1] == sorted(perfs[:-1], reverse=True)
    assert slugs(desc)[0] == PRO17  # cpu 4 + gpu 4
    assert slugs(C.search(catalogue, C.Query(sort="offers", dir="desc")))[0] == MAC
    for key in C.SORTS:
        assert C.search(catalogue, C.Query(sort=key))["total"] == N
    assert C.search(catalogue, C.Query(sort="bogus"))["total"] == N  # falls back to price


def test_page_is_clamped(catalogue, monkeypatch):
    monkeypatch.setattr(C, "PER_PAGE", 5)
    r = C.search(catalogue, C.Query(page=99))
    assert r["page"] == r["pageCount"] == 3 and len(r["items"]) == 1
    assert C.search(catalogue, C.Query(page=-3))["page"] == 1


def test_search_is_tolerant_and_reads_processor_and_graphics(catalogue):
    assert slugs(C.search(catalogue, C.Query(q="blaze16"))) == [BLAZE]
    assert slugs(C.search(catalogue, C.Query(q="Blaze-16 b16"))) == [BLAZE]
    assert slugs(C.search(catalogue, C.Query(q="rtx 4070"))) == [BLAZE]
    assert slugs(C.search(catalogue, C.Query(q="rtx4050"))) == [STUDIO]
    assert set(slugs(C.search(catalogue, C.Query(q="core ultra")))) == {AIR, PRO17}
    assert slugs(C.search(catalogue, C.Query(q="apple m4"))) == [MAC]
    assert total(catalogue, q="zzzz") == 0


def test_did_you_mean_offers_the_real_count(catalogue):
    r = C.search(catalogue, C.Query(q="blze"))
    assert r["total"] == 0 and r["didYouMean"] == {"q": "blaze", "count": 1}
    assert C.search(catalogue, C.Query(q="zzzzzz"))["didYouMean"] is None
    assert C.search(catalogue, C.Query(q="blze", brand=["Beta"]))["didYouMean"] is None  # nothing with the filters
    assert C.search(catalogue, C.Query(q="blaze"))["didYouMean"] is None


def test_parse_range():
    assert C.parse_range("200-400") == (200, 400) and C.parse_range("200-") == (200, None)
    assert C.parse_range("-400") == (None, 400) and C.parse_range("") == (None, None)
    assert C.parse_range(None) == (None, None) and C.parse_range("a-b") == (None, None)
    assert C.parse_range("5") == (None, None)


# ---------------------------------------------------------------- datasheet


def sheet(cat, slug):
    return C.datasheet(cat, cat.by_slug[slug])


def test_a_datasheet(catalogue):
    d = sheet(catalogue, BLAZE)
    assert d["reviewUrl"].endswith("P.101.0.html") and d["image"] == "/images/1.jpg"
    assert d["priceNote"] == "Lowest price on idealo.it, 29 Nov 2026 · 12 offers" and d["price"] == "€1,499"
    assert d["fullName"] == "Acme Blaze 16 B16" and d["catalogueSize"] == "11" and d["use"] == ["gaming", "creator"]
    assert d["priceUrl"] == "https://www.idealo.it/confronta-prezzi/1/x.html" and d["name"] == "Blaze 16 B16"
    assert {"match", "matchNote", "notices", "candidates"}.isdisjoint(d)
    assert [g["title"] for g in d["groups"]] == [
        "Processor", "Graphics", "Memory and storage", "Display", "Body and system",
        "Connectivity (Notebookcheck)", "Notebookcheck's review",
    ]  # fmt: skip
    assert [v["label"] for v in d["versions"]] == [v["label"] for v in C.versions(catalogue.by_slug[BLAZE].rec)]


def test_a_datasheet_without_an_idealo_url(catalogue):
    lp = catalogue.by_slug[BLAZE]
    rec = {**lp.rec, "idealo": {k: v for k, v in lp.rec["idealo"].items() if k != "url"}}
    assert "priceUrl" not in C.datasheet(catalogue, dataclasses.replace(lp, rec=rec))


# ---------------------------------------------------------------- versions


def test_versions_are_the_products_cheapest_first(catalogue):
    v = C.versions(catalogue.by_slug[BLAZE].rec)
    assert [(x["label"], x["price"]) for x in v] == [  # idealo's names for them: it states nothing technical
        ("Acme Blaze 16 B16 Lite", "€1,199"),
        ("Acme Blaze 16 B16", "€1,499"),
        ("Acme Blaze 16 B16 White", "€1,549"),
    ]
    assert [x.get("source") for x in v] == [None, True, None]  # the price above comes from the first sure match
    assert [x["detail"] for x in v][:2] == [  # what idealo states of each product, then its offers
        "16 GB RAM · 512 GB SSD · 4 offers on idealo.it",
        "32 GB RAM · 1 TB SSD · Windows 11 Home · 12 offers on idealo.it",
    ]
    assert v[2]["detail"].endswith("2 offers on idealo.it")
    assert all(len(x["listings"]) == 1 and x["listings"][0]["name"] == x["label"] for x in v)
    assert "configuration" not in " ".join(x["detail"] for x in v) and "tested" not in str(v)


def test_a_listing_says_its_offers_page_and_how_sure_the_match_is(catalogue):
    versions = C.versions(catalogue.by_slug[BLAZE].rec)
    first, second = versions[0], versions[1]
    assert first["listings"] == [
        {
            "name": "Acme Blaze 16 B16 Lite",
            "price": "€1,199",
            "offers": "4 offers",
            "href": "https://www.idealo.it/confronta-prezzi/17/x.html",
            "note": "Medium-confidence match to this datasheet",
        }
    ]
    assert "note" not in second["listings"][0]  # a high-confidence match
    assert C.versions(catalogue.by_slug[PRO17].rec)[0]["listings"][0]["offers"] == "3 offers"
    assert C.versions(catalogue.by_slug[MAC].rec)[0]["listings"][0]["price"] == "€2,199"


def test_one_line_per_product_with_its_own_note(catalogue):
    v = C.versions(catalogue.by_slug[AIR].rec)  # two products, the second a medium match
    assert [x["price"] for x in v] == ["€1,099", "€1,299"] and v[0]["source"] is True and "source" not in v[1]
    assert "note" not in v[0]["listings"][0] and v[1]["listings"][0]["note"].startswith("Medium")


def test_the_versions_as_rows_for_the_assistant(catalogue):
    g = C.price_group(catalogue.by_slug[BLAZE].rec)
    assert g["title"] == C.VERSIONS_GROUP == "Versions on idealo.it"
    assert g["rows"][0] == {
        "label": "Acme Blaze 16 B16 Lite",
        "value": "from €1,199, 16 GB RAM · 512 GB SSD · 4 offers on idealo.it",
    }
    assert len(g["rows"]) == 3


# ---------------------------------------------------------------- groups


def test_group_rows(catalogue):
    groups = {g["title"]: {r["label"]: r["value"] for r in g["rows"]} for g in sheet(catalogue, BLAZE)["groups"]}
    assert groups["Processor"] == {
        "Model": "Intel Core i9-14900HX",
        "Maker": "Intel",
        "Class": "Top (4 of 4)",
        "Cores": "8 cores, 16 threads",
        "Max clock": "5.1 GHz",
    }
    assert groups["Graphics"] == {
        "Model": "NVIDIA GeForce RTX 4070",
        "Type": "Dedicated",
        "Class": "Mid dedicated (3 of 4)",
        "Video memory": "8 GB",
    }
    assert groups["Memory and storage"] == {"RAM": "32 GB", "RAM type": "DDR5", "Storage": "1 TB SSD"}
    d = groups["Display"]
    assert d["Size"] == '16"' and d["Resolution"] == "1920 × 1200" and d["Surface"] == "Matte"
    assert d["Refresh rate"] == "165 Hz" and d["Pixel density"] == "150 ppi" and d["Panel"] == "IPS"
    b = groups["Body and system"]
    assert b["Weight"] == "2.4 kg" and b["Dimensions"] == "350 × 240 × 20 mm (W × D × H)"
    assert b["Battery"] == "90 Wh, Lithium-Ion" and "AI" not in b and "Battery life" not in b
    assert groups["Connectivity (Notebookcheck)"]["Camera"] == "Webcam: FHD"
    assert "Links" not in groups["Connectivity (Notebookcheck)"]
    rev = groups["Notebookcheck's review"]
    assert rev["Score"] == "84% (good)" and rev["Based on"] == "4 reviews" and rev["Pros"] == "Quiet"
    assert rev["Ratings"] == "price 80%" and rev["Cons"] == "Glossy"


def test_group_rows_of_other_shapes(catalogue):
    mac = {g["title"]: {r["label"]: r["value"] for r in g["rows"]} for g in sheet(catalogue, MAC)["groups"]}
    assert mac["Graphics"]["Type"] == "Integrated" and mac["Processor"]["Maker"] == "Apple"
    air = {g["title"]: {r["label"]: r["value"] for r in g["rows"]} for g in sheet(catalogue, AIR)["groups"]}
    assert air["Processor"]["Max clock"] == "5.1 GHz" and air["Processor"]["Cores"] == "8 cores, 16 threads"
    assert air["Memory and storage"]["RAM type"] == "DDR5" and air["Display"]["Panel"] == "OLED"
    one = {"specs": {"ram": {"gb": 8}}}
    assert datasheet_groups(one) == [{"title": "Memory and storage", "rows": [{"label": "RAM", "value": "8 GB"}]}]
    one["notebookcheck"] = {"score": {"reviews": 1, "average_percent": 70, "label": "ok"}}
    assert datasheet_groups(one)[1]["rows"][1] == {"label": "Based on", "value": "1 review"}
    glossy = datasheet_groups({"specs": {"display": {"glossy": True}}})
    assert glossy[0]["rows"] == [{"label": "Surface", "value": "Glossy"}]


# ---------------------------------------------------------------- glance


def test_glance_is_three_meters_or_six(catalogue):
    full = sheet(catalogue, BLAZE)["glance"]
    assert [m["label"] for m in full] == ["Price", "Weight", "Screen", "Battery", "RAM", "Storage"]
    price = full[0]
    assert price["value"] == "€1,499" and price["at"] == 1499 and sum(price["bins"]) == N and len(price["bins"]) == 24
    assert price["sentence"] == "More expensive than 64% of laptops"  # 7 of 11 cost less, 3 more: the larger share
    assert full[4]["min"] == 0 and full[4]["max"] == 64 and full[4]["value"] == "32 GB"
    cat = without(catalogue, BLAZE, battery=None, ram=None, storage=None)
    three = sheet(cat, BLAZE)["glance"]
    assert [m["label"] for m in three] == ["Price", "Weight", "Screen"]
    assert sheet(without(cat, BLAZE, weight=None), BLAZE)["glance"] == []  # a price and a screen are not a glance
    partial = without(catalogue, AIR, battery=None)
    assert "the 10 laptops with a listed battery" in sheet(partial, BLAZE)["glance"][3]["sentence"]


def test_glance_sentence_states_the_larger_share(catalogue):
    cheap = sheet(catalogue, CHROME)["glance"][0]
    assert cheap["sentence"] == "Cheaper than 91% of laptops" and cheap["at"] == 299
    dear = sheet(catalogue, PRO17)["glance"][0]
    assert dear["sentence"] == "More expensive than 91% of laptops"


def test_price_note_pluralises():
    rec = {"idealo": {"snapshot": "2026-01-05", "offers": 1}}
    assert C.price_note(rec) == "Lowest price on idealo.it, 5 Jan 2026 · 1 offer"


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def test_every_datasheet_renders_without_odd_strings(catalogue):
    for lp in catalogue.laptops:
        d = C.datasheet(catalogue, lp)
        for text in _strings(d):
            assert "None" not in text and "nan" not in text.split() and text.strip() == text, (lp.rec["slug"], text)
        assert all(g["rows"] for g in d["groups"]) and d["versions"]


def test_the_loaded_catalogue_skips_blank_lines(tmp_path, data_dir):
    (tmp_path / "laptops.jsonl").write_text("\n" + (data_dir / "laptops.jsonl").read_text() + "\n\n")
    assert len(C.load(tmp_path).laptops) == N


def test_ui_error_is_a_value_error():
    assert issubclass(C.UiError, ValueError)


def test_an_unknown_sort_falls_back_to_the_default_sort(catalogue):
    default = C.search(catalogue, C.Query(), with_items=False)
    odd = C.search(catalogue, C.Query(sort="nonsense"))
    offers = [catalogue.by_slug[s].rec["idealo"]["offers"] for s in slugs(odd)]
    assert offers == sorted(offers, reverse=True) and odd["total"] == default["total"]


def test_parse_range_ignores_non_finite_ends():
    assert C.parse_range("nan-5") == (None, None) and C.parse_range("1-inf") == (None, None)
