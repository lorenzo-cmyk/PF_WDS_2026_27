# pylint: disable=protected-access  # the helpers are tested directly
"""The dataset build: joins, fills, flags, counts (made-up inputs: tests/synthetic.py)."""

import json

import pytest

from laptopfinder import build

from .synthetic import make_inputs


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("build")
    inputs = make_inputs(root)
    counts = build.build(
        inputs["prices_dir"], inputs["pages_file"], inputs["images_dir"], root / "out", inputs["library_file"]
    )
    rows = [json.loads(line) for line in (root / "out" / "laptops.jsonl").read_text().splitlines()]
    return counts, {r["id"]: r for r in rows}, root


def test_counts(built):
    counts, rows, root = built
    assert counts == {
        "snapshot": "2026-11-29", "products": 18, "laptops": 11, "skus": 14, "ambiguous": 1, "unmatched": 1,
        "no_page": 1, "no_offer": 1, "picture": 11, "vram_filled": 0,
    }  # fmt: skip
    assert set(rows) == {101, 102, 104, 105, 106, 107, 108, 111, 112, 113, 114}  # the pages with a product on sale
    assert sum(len(r["skus"]) for r in rows.values()) == counts["skus"]
    assert len(list((root / "out" / "images").glob("*.jpg"))) == 11


def test_a_laptop_is_a_page_with_the_products_matched_to_it(built):
    r = built[1][101]
    assert (
        r["slug"] == "acme-blaze-16-b16-101" and r["name"] == "Blaze 16 B16" and r["full_name"] == "Acme Blaze 16 B16"
    )
    assert [k["id"] for k in r["skus"]] == [17, 1, 18]  # cheapest first
    # the price is the cheapest product the matching is sure of: 17 is cheaper, but a medium match
    assert r["idealo"] == {"id": 1, "price": 1499.0, "offers": 12, "snapshot": "2026-11-29",
                           "url": "https://www.idealo.it/confronta-prezzi/1/x.html"}  # fmt: skip
    assert r["notebookcheck"]["url"] == "https://www.notebookcheck.net/P.101.0.html"
    assert r["_schema"] == "laptopfinder.laptop/1"


def test_brand_and_name_are_notebookchecks(built):
    rows = built[1]
    assert rows[104]["brand"] == "Beta" and rows[104]["name"] == "Work 15 W15"  # idealo writes it "BETA"
    assert rows[112]["brand"] == "Deltatech" and rows[112]["name"] == "Delta Old 15 O15"  # the library's manufacturer
    assert rows[114]["brand"] == "Delta"  # no structured brand, no library row: the title's first word


def test_every_technical_fact_is_the_pages(built):
    r = built[1][101]
    assert r["specs"]["cpu"] == {"name": "Intel Core i9-14900HX", "vendor": "Intel", "class": 4, "cores": 8,
                                 "threads": 16, "max_ghz": 5.1}  # fmt: skip
    assert r["specs"]["gpu"] == {"name": "NVIDIA GeForce RTX 4070", "kind": "dedicated", "class": 3, "vram_gb": 8}
    assert r["specs"]["ram"] == {"gb": 32, "type": "DDR5"} and r["specs"]["storage"] == {"gb": 1000, "kind": "SSD"}
    assert r["specs"]["display"]["panel"] == "IPS" and r["specs"]["battery"]["wh"] == 90
    assert not {"filled", "differs"} & set(r) and "ai" not in r["specs"]  # no merge with idealo's


def test_a_product_is_idealos_name_price_offers_and_how_sure_the_match_is(built):
    first, second, third = built[1][101]["skus"]
    assert first == {
        "id": 17, "name": "Acme Blaze 16 B16 Lite", "price": 1199.0, "offers": 4, "method": "algorithm",
        "confidence": "medium", "url": "https://www.idealo.it/confronta-prezzi/17/x.html",
        "config": {"ram_gb": 16, "storage_gb": 512, "storage_kind": "SSD"},
    }  # fmt: skip
    assert second["confidence"] == "high" and "specs" not in second and "category" not in second
    assert third["name"] == "Acme Blaze 16 B16 White"
    hand = built[1][105]["skus"][0]
    assert hand["method"] == "override" and "confidence" not in hand


def test_the_picture_is_the_cheapest_products_that_has_one(built):
    assert built[1][101]["image"] == "1.jpg"  # product 17 is the cheapest, and has none
    assert built[1][102]["image"] == "2.jpg"
    root = built[2]
    assert (root / "out" / "images" / "1.jpg").exists()


def test_a_page_without_a_picture(tmp_path):
    inputs = make_inputs(tmp_path)
    for f in inputs["images_dir"].glob("*.jpg"):
        f.unlink()
    counts = build.build(
        inputs["prices_dir"], inputs["pages_file"], inputs["images_dir"], tmp_path / "o", inputs["library_file"]
    )
    rows = [json.loads(line) for line in (tmp_path / "o" / "laptops.jsonl").read_text().splitlines()]
    assert counts["picture"] == 0 and all("image" not in r for r in rows)


def test_products_that_are_not_sure_or_not_on_a_page_are_left_out(built):
    ids = {k["id"] for r in built[1].values() for k in r["skus"]}
    assert 16 not in ids and 10 not in ids  # ambiguous, unmatched
    assert 9 not in ids and 15 not in ids  # a page we did not download; no offers
    assert ids == {1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 13, 14, 17, 18}


def test_uses_come_from_the_datasheet_and_notebookchecks_category(built):
    rows = built[1]
    assert rows[101]["use"] == ["gaming", "creator"]  # category Gaming, and a class 3 GPU
    assert rows[102]["use"] == ["creator", "ultraportable", "office"]  # Subnotebook
    assert rows[106]["use"] == ["ultraportable", "chromebook", "office"]  # a Chrome OS system
    assert rows[107]["use"] == ["ultraportable", "2in1", "office"]  # Convertible
    assert rows[111]["use"] == ["creator", "office"]  # Workstation
    assert rows[112]["use"] == ["office"] and rows[104]["use"] == ["office"]  # no category / Office
    assert rows[105]["use"] == ["creator", "office"] and rows[105]["os_family"] == "macOS"


def test_the_library_is_optional(tmp_path):
    inputs = make_inputs(tmp_path)
    build.build(inputs["prices_dir"], inputs["pages_file"], inputs["images_dir"], tmp_path / "o")
    rows = {
        json.loads(line)["id"]: json.loads(line) for line in (tmp_path / "o" / "laptops.jsonl").read_text().splitlines()
    }
    assert rows[101]["brand"] == "Acme" and rows[112]["brand"] == "Delta" and "2in1" not in rows[107]["use"]


def test_brand_of():
    page = {"title": "Acme Air", "structured_data": {"brand": "Acme Inc"}}
    assert build.brand_of(page, {"manufacturer": "M"}) == "Acme Inc"
    assert build.brand_of({"title": "Acme Air"}, {"manufacturer": "M"}) == "M"
    assert build.brand_of({"title": "Acme Air"}, None) == "Acme"


def test_nbc_block(built):
    nb = built[1][101]["notebookcheck"]
    assert nb["title"] == "Acme Blaze 16 B16" and nb["pros"] == ["Quiet"] and nb["score"]["average_percent"] == 84
    assert [r["label"] for r in nb["rows"]] == ["Connections", "Networking", "Camera"]


def test_units_and_systems(built):
    rows = built[1]
    assert "storage" not in rows[112]["specs"]  # the page gave no size
    assert rows[114]["specs"]["gpu"] == {"name": "NVIDIA RTX PRO 3000", "kind": "dedicated", "class": 4, "vram_gb": 12}
    assert rows[114]["specs"]["storage"]["gb"] == 2000  # the page's 2,048 GB is 2 TB
    assert rows[101]["os_family"] == "Windows"


def test_a_page_without_a_title_prefix_keeps_its_title():
    page = {"id": 1, "url": "u", "title": "Mystery 1", "specs": {}}
    sku = {"id": 5, "name": "Acme Mystery 1", "price": 1.0, "offers": 1}
    rec = build.build_record(page, [sku], "2026-11-29", {"manufacturer": "Acme"})
    assert rec["name"] == "Mystery 1" and rec["brand"] == "Acme" and rec["slug"] == "mystery-1-1"
    assert "url" not in rec["idealo"] and rec["use"] == ["office"] and "image" not in rec


def test_slug_and_helpers():
    assert build.slugify("Acer Nitro V 16 AI!") == "acer-nitro-v-16-ai"
    assert build._storage_gb(2048.0) == 2000.0 and build._storage_gb(None) is None
    assert build._clean_gpu("NVIDIA GeForce RTX 5070 Laptop GPU") == "NVIDIA GeForce RTX 5070"
    assert build._cpu("unknown") is None and build._gpu("", None) is None


def test_main_and_errors(tmp_path, capsys):
    inputs = make_inputs(tmp_path)
    out = tmp_path / "o"
    args = ["--prices-dir", str(inputs["prices_dir"]), "--pages", str(inputs["pages_file"]),
            "--images", str(inputs["images_dir"]), "--out", str(out),
            "--library", str(inputs["library_file"])]  # fmt: skip
    assert build.main(args) == 0
    assert json.loads(capsys.readouterr().out)["laptops"] == 11
    empty = tmp_path / "empty"
    empty.mkdir()
    assert build.main(["--prices-dir", str(empty), "--out", str(out)]) == 1
    assert "no snapshot" in capsys.readouterr().err
    assert build.latest_snapshot(empty) is None


def test_pretty_names_and_brands():
    assert build.pretty_name("15-fc0000") == "15-FC0000"
    assert build.pretty_name("Pavilion x360 14-dy0157ng") == "Pavilion x360 14-DY0157NG"
    assert build.pretty_name("ThinkBook 16p G4") == "ThinkBook 16p G4"  # a short suffix stays as written
    assert build.pretty_name("ThinkPad T14s G4 21F6005GGE") == "ThinkPad T14s G4 21F6005GGE"
    assert build.pretty_name("Inspiron 15, i5-1235U,") == "Inspiron 15, i5-1235U"
    assert build.pretty_name("XPS 13 (2026) - Reviews and Specs") == "XPS 13 (2026)"
    assert build.pretty_name("Flip 2-in-1 14") == "Flip 2-in-1 14"
    assert [build.pretty_brand(b) for b in ("Asus", "Msi", "Gigabyte", "Lenovo")] == [
        "ASUS",
        "MSI",
        "GIGABYTE",
        "Lenovo",
    ]


def test_sku_config_is_what_idealo_states():
    assert not build.sku_config({})
    both = build.sku_config(
        {
            "ram": {"amount": 16, "unit": "GB"},
            "ssd": {"amount": 1, "unit": "TB"},
            "hdd": {"amount": 500, "unit": "GB"},
            "os": "Windows 11 Home",
        }
    )
    assert both == {
        "ram_gb": 16,
        "storage_gb": 1000,
        "storage_kind": "SSD + HDD",
        "os": "Windows 11 Home",
        "os_family": "Windows",
    }
    assert build.sku_config({"hdd": {"amount": 1000, "unit": "GB"}}) == {"storage_gb": 1000, "storage_kind": "HDD"}
    assert build.sku_config({"os": "senza"})["os_family"] == "None"
    assert not build.sku_config({"ram": {"unit": "GB"}})


def test_a_value_that_cannot_be_right_is_dropped():
    out = build._plausible(  # pylint: disable=protected-access
        {"display": {"inches": 1.0, "ppi": 2264, "refresh_hz": 1650, "panel": "IPS"}, "ram": {"gb": 166}}
    )
    assert out == {"display": {"panel": "IPS"}}
    ok = {"display": {"inches": 16, "refresh_hz": 165}, "ram": {"gb": 32}}
    assert build._plausible(ok) == ok  # pylint: disable=protected-access
    assert not build._plausible({"display": {"inches": 30}})  # pylint: disable=protected-access
    assert build._storage_gb(8192) == 8000  # pylint: disable=protected-access


def test_vram_is_read_from_the_name_when_the_page_gives_none():
    assert build._gpu("NVIDIA GeForce RTX 3050 6GB", None)["vram_gb"] == 6  # pylint: disable=protected-access
    assert build._gpu("NVIDIA GeForce RTX 4070", None, 8)["vram_gb"] == 8  # pylint: disable=protected-access
    assert "vram_gb" not in build._gpu("NVIDIA GeForce RTX 4070", None)  # pylint: disable=protected-access


def test_pages_with_one_name_get_their_processor_added_and_the_slug_drops_the_reviews_suffix():
    a = {"full_name": "Acme Air", "name": "Air", "specs": {"cpu": {"name": "AMD Ryzen 7 8840HS"}}}
    b = {"full_name": "Acme Air", "name": "Air", "specs": {"cpu": {"name": "Intel Core Ultra 7 155H"}}}
    c = {"full_name": "Acme Solo", "name": "Solo", "specs": {}}
    build._tell_apart([a, b, c])  # pylint: disable=protected-access
    assert a["name"] == "Air (Ryzen 7 8840HS)" and b["full_name"] == "Acme Air (Core Ultra 7 155H)"
    assert c["name"] == "Solo"
    assert build.slugify(build.REVIEWS_SUFFIX.sub("", "Acme Air 14 - Reviews and Specs")) == "acme-air-14"


def test_a_missing_card_memory_is_filled_when_the_other_pages_agree():
    def rec(vram, name="NVIDIA GeForce RTX 4060"):
        return {"specs": {"gpu": {"name": name, "kind": "dedicated", **({"vram_gb": vram} if vram else {})}}}

    agree = [rec(8), rec(8), rec(8), rec(None)]
    assert build._fill_vram(agree) == 1 and agree[3]["specs"]["gpu"]["vram_gb"] == 8  # pylint: disable=protected-access
    split = [rec(8), rec(12), rec(8), rec(None)]
    assert (
        build._fill_vram(split) == 0 and "vram_gb" not in split[3]["specs"]["gpu"]
    )  # pylint: disable=protected-access
    few = [rec(8), rec(8), rec(None)]
    assert build._fill_vram(few) == 0  # pylint: disable=protected-access


def test_pictures_of_an_earlier_build_are_removed(tmp_path):
    inputs = make_inputs(tmp_path)
    out = tmp_path / "out"
    args = (inputs["prices_dir"], inputs["pages_file"], inputs["images_dir"], out, inputs["library_file"])
    counts = build.build(*args)
    stale = out / "images" / "99999999.jpg"
    stale.write_bytes(b"old")
    build.build(*args)
    assert not stale.exists() and len(list((out / "images").glob("*.jpg"))) == counts["picture"]
