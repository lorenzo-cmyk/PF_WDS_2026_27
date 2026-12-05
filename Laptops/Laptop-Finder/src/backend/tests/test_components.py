"""The assistant's UI builders: filters, links, questions, datasheet rows, compare."""

import copy
from dataclasses import replace

import pytest

from laptopfinder import catalogue as C
from laptopfinder import components as ui


def test_filters_become_a_query_and_a_link_the_frontend_reads(catalogue):
    f = ui.Filters(
        q="rtx", price_min=500, price_max=1500.5, brands=["Acme"], cpu_makers=["Intel"], uses=["gaming"],
        systems=["Windows"], screen_min=14, screen_max=16, weight_max=2.5, battery_min=50, battery_max=90,
        refresh_min=120, ram_min=16, storage_min=512, cpu_class_min=3, gpu_class_min=2, features=["oled"],
        sort="perf", dir="desc",
    )  # fmt: skip
    q = f.to_query()
    assert q.cpu == 3 and q.gpu == 2 and q.use == ["gaming"] and q.vendor == ["Intel"] and q.os == ["Windows"]
    href = ui.query_href(q)
    for part in (
        "q=rtx", "price=500-1500.5", "brand=Acme", "chip=Intel", "use=gaming", "os=Windows", "screen=14-16",
        "weight=2.5", "battery=50-90", "refresh=120", "ram=16", "storage=512", "cpu=3", "gpu=2", "f=oled",
        "sort=perf", "dir=desc",
    ):  # fmt: skip
        assert part in href
    assert ui.query_href(C.Query()) == "/"


def test_picks_offer_a_link_to_all_the_matches(catalogue):
    slug = catalogue.laptops[0].rec["slug"]
    ev = ui.picks_event(catalogue, [ui.Pick(slug=slug, note="n")], ui.Filters(price_max=5000))
    assert ev["more"]["count"] > 1 and ev["more"]["href"].startswith("/?")
    assert "more" not in ui.picks_event(catalogue, [ui.Pick(slug=slug, note="n")], ui.Filters(brands=["Nobody"]))


def test_a_pick_that_names_a_product_shows_its_configuration_and_price(catalogue):
    lp = next(lp for lp in catalogue.laptops if len(lp.rec["skus"]) > 1)
    k = lp.rec["skus"][-1]  # not the cheapest
    ev = ui.picks_event(catalogue, [ui.Pick(slug=lp.rec["slug"], note="n", idealo_id=k["id"])])
    assert ev["items"][0]["version"] == {
        "label": (
            " · ".join(C.sku_config_parts(k))
            if (k.get("config") or {}).get("ram_gb") or (k.get("config") or {}).get("storage_gb")
            else k["name"]
        ),
        "price": C.fmt.eur(k["price"]),
        "amount": k["price"],
    }
    assert "version" not in ui.picks_event(catalogue, [ui.Pick(slug=lp.rec["slug"], note="n")])["items"][0]
    with pytest.raises(ui.UiError, match="has no product -1. Its products"):
        ui.picks_event(catalogue, [ui.Pick(slug=lp.rec["slug"], note="n", idealo_id=-1)])


def test_a_comparison_and_a_table_can_name_a_product(catalogue):
    lp = next(lp for lp in catalogue.laptops if len(lp.rec["skus"]) > 1)
    other = next(o.rec["slug"] for o in catalogue.laptops if o is not lp)
    k = lp.rec["skus"][-1]
    versions = [ui.Version(slug=lp.rec["slug"], idealo_id=k["id"])]
    cmp = ui.compare(catalogue, [lp.rec["slug"], other], versions)
    rows = {row["label"]: row for row in cmp["rows"]}
    assert rows["Price"]["values"][0] == C.fmt.eur(k["price"]) and rows["Price"]["raw"][0] == k["price"]
    assert cmp["laptops"][0]["version"]["amount"] == k["price"] and "version" not in cmp["laptops"][1]
    assert "where a product is named" in cmp["note"]
    table = ui.table_event(catalogue, [lp.rec["slug"], other], "price", "asc", versions)
    row = next(i for i in table["items"] if i["slug"] == lp.rec["slug"])
    v = row["version"]
    assert row["price"] == v["price"] == C.fmt.eur(k["price"]) and v["amount"] == k["price"]
    assert row["cells"]["price"] == f"{v['price']} ({v['label']})"
    with pytest.raises(ui.UiError, match="names a laptop not shown"):
        ui.compare(catalogue, [other, lp.rec["slug"]], [ui.Version(slug="nope", idealo_id=1)])


def test_a_product_with_an_hdd_alone_says_so_and_is_no_storage_to_compare(catalogue):
    lp = catalogue.laptops[0]
    rec = copy.deepcopy(lp.rec)
    rec["skus"][0]["config"] = {"ram_gb": 8, "storage_gb": 1000, "storage_kind": "HDD"}
    q, v = ui.configured(replace(lp, rec=rec), rec["skus"][0]["id"])
    assert q.cells["storage"] == "1 TB HDD" and q.facts["storage"] is None and "1 TB HDD" in v["label"]


def test_questions_are_checked():
    with pytest.raises(ui.UiError):
        ui.choice_question("Which?", [ui.Option(value="a", label="A")], False, "q")
    with pytest.raises(ui.UiError):
        ui.choice_question("Which?", [ui.Option(value="a", label="A"), ui.Option(value="a", label="B")], False, "q")
    ev = ui.choice_question("Which?", [ui.Option(value="a", label="A"), ui.Option(value="b", label="B")], True, "q")
    assert ev["multiple"] and len(ev["options"]) == 2


def test_the_datasheet_rows_put_the_versions_first(catalogue):
    lp = max(catalogue.laptops, key=lambda p: len(p.rec["skus"]))
    out = ui.datasheet_rows(catalogue, lp.rec["slug"])
    assert out["price"] == lp.card["price"] and out["available_groups"][0] == "Versions on idealo.it"
    assert "Processor" in out["available_groups"]
    first = next(iter(out["groups"]["Versions on idealo.it"].values()))
    assert first.startswith("from ")
    only = ui.datasheet_rows(catalogue, lp.rec["slug"], ["display"])
    assert list(only["groups"]) == ["Display"]
    with pytest.raises(ui.UiError):
        ui.datasheet_rows(catalogue, "nope")


def test_versions_come_from_the_catalogue_and_are_summarised_for_the_model(catalogue):
    lp = max(catalogue.laptops, key=lambda p: len(p.rec["skus"]))
    ev = ui.versions_event(catalogue, lp.rec["slug"])
    assert (
        ev["type"] == "versions"
        and ev["href"] == lp.card["href"]
        and next(v for v in ev["versions"] if v.get("source"))["price"] == lp.card["price"]
    )
    assert sum(len(v["listings"]) for v in ev["versions"]) == len(lp.rec["skus"])
    text = ui.versions_summary(ev)
    assert text.startswith("Shown to the user, ") and ev["versions"][0]["label"] in text and "offer" in text
    with pytest.raises(ui.UiError):
        ui.versions_event(catalogue, "nope")


def test_a_medium_match_is_said_in_the_summary(catalogue):
    lp = next(p for p in catalogue.laptops if any(k.get("confidence") == "medium" for k in p.rec["skus"]))
    assert "Medium-confidence" in ui.versions_summary(ui.versions_event(catalogue, lp.rec["slug"]))


def test_a_meter_needs_a_value(catalogue):
    bare = copy.deepcopy(catalogue.laptops[0])
    bare.facts["battery"] = None
    cat = replace(catalogue, by_slug={**catalogue.by_slug, bare.rec["slug"]: bare})
    with pytest.raises(ui.UiError, match="no battery"):
        ui.meter_event(cat, bare.rec["slug"], "battery")
    assert ui.meter_event(catalogue, bare.rec["slug"], "price")["label"] == "Price"


def test_compare_rows_and_marks(catalogue):
    a, b = (p.rec["slug"] for p in catalogue.laptops[:2])
    ev = ui.compare(catalogue, [a, b])
    assert [r["label"] for r in ev["rows"]] == list(ui.COMPARE_ROWS)
    price = next(r for r in ev["rows"] if r["label"] == "Price")
    assert price["better"] == "low" and len(price["raw"]) == 2
    with pytest.raises(ui.UiError, match="2 to 3"):
        ui.compare(catalogue, [a])


def test_table_keeps_the_laptops_without_the_value_last(catalogue):
    slugs = [p.rec["slug"] for p in catalogue.laptops[:6]]
    ev = ui.table_event(catalogue, slugs, "battery", "desc")
    got = [catalogue.by_slug[i["slug"]].facts["battery"] for i in ev["items"]]
    have = [x for x in got if x is not None]
    assert got[: len(have)] == sorted(have, reverse=True) and all(x is None for x in got[len(have) :])


def test_the_link_leaves_out_a_class_of_1_which_filters_nothing():
    from laptopfinder.catalogue import Query
    from laptopfinder.components import query_href

    assert "cpu" not in query_href(Query(cpu=1, gpu=1)) and "gpu" not in query_href(Query(cpu=1, gpu=1))
    assert "cpu=3" in query_href(Query(cpu=3)) and "gpu=2" in query_href(Query(gpu=2))
