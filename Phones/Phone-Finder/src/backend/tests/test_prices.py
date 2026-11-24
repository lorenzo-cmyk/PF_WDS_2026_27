import datetime as dt
import json
from dataclasses import replace
from pathlib import Path

from phonefinder import catalogue as C
from phonefinder import prices as P
from phonefinder.config import DATA_DIR


def write(folder: Path, name: str, rows: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("\n".join(json.dumps(r) for r in rows) + "\n\n", encoding="utf-8")


def product(i: int, amount: float | None, offers: int = 3, currency: str = "EUR") -> dict:
    p: dict = {"id": i, "name": f"Phone {i}", "offers": offers, "price": {"currency": currency}}
    if amount is not None:
        p["price"]["amount"] = amount
    return p


def match(i: int, slug: str | None, status: str = "matched", memory: dict | None = None) -> dict:
    return {
        "idealo_id": i,
        "status": status,
        **({"slug": slug} if slug else {}),
        **({"memory": memory} if memory else {}),
    }


def snapshot(root: Path, day: str, products: list[dict], matches: list[dict]) -> None:
    write(root / day, "products.jsonl", products)
    write(root / day, "matches.jsonl", matches)


def test_the_cheapest_of_many_products_is_the_phones_price(tmp_path):
    snapshot(
        tmp_path,
        "2026-11-20",
        [product(1, 899.0), product(2, 749.5, offers=7), product(3, 999.0), product(4, 10.0)],
        [match(1, "a-1"), match(2, "a-1"), match(3, "a-1"), match(4, "b-2")],
    )
    got = P.load(tmp_path)
    assert replace(got["a-1"], skus=()) == P.Price(749.5, 7, 2, dt.date(2026, 11, 20))
    assert got["b-2"].amount == 10.0


def test_every_product_of_a_phone_is_a_sku_cheapest_first(tmp_path):
    rows = [product(1, 899.0), product(2, 749.5, offers=7), product(3, 899.0, offers=1), product(4, 10.0)]
    rows[1]["url"] = "https://www.idealo.it/confronta-prezzi/2/x.html"
    rows[2]["url"] = "https://example.com/3"  # not idealo's: dropped
    del rows[0]["name"]  # a product with no name keeps its place, named by its id
    memory = {"ram_gb": 8, "storage_gb": 1024}  # the matching's: which configuration on GSMArena
    no_ram = {"storage_gb": 0.004}  # one GSMArena gives no RAM for
    matches = [match(1, "a-1"), match(2, "a-1", memory=memory), match(3, "a-1"), match(4, "b-2", memory=no_ram)]
    snapshot(tmp_path, "2026-11-20", rows, matches)
    got = P.load(tmp_path)
    assert got["a-1"].skus == (
        P.Sku("Phone 2", 749.5, 7, 2, "https://www.idealo.it/confronta-prezzi/2/x.html", (8, 1024)),
        P.Sku("idealo product 1", 899.0, 3, 1),
        P.Sku("Phone 3", 899.0, 1, 3),
    )
    assert [(k.idealo_id, k.memory) for k in got["b-2"].skus] == [(4, (None, 0.004))]


def test_products_without_offers_or_a_euro_price_or_a_match_are_ignored(tmp_path):
    snapshot(
        tmp_path,
        "2026-11-20",
        [
            product(1, 50.0, offers=0),  # no offer
            product(2, 60.0, currency="USD"),  # not euros
            product(3, None),  # no amount
            product(4, 70.0),  # ambiguous
            product(5, 80.0),  # unmatched
            product(6, 90.0),  # not in the matches at all
            product(7, 300.0),
        ],
        [
            match(1, "a"),
            match(2, "a"),
            match(3, "a"),
            match(4, "b", "ambiguous"),
            match(5, None, "unmatched"),
            match(7, "a"),
        ],
    )
    got = P.load(tmp_path)
    assert list(got) == ["a"] and got["a"].amount == 300.0
    assert [k.idealo_id for k in got["a"].skus] == [7]


def test_a_tie_goes_to_the_lower_product_id(tmp_path):
    snapshot(tmp_path, "2026-11-20", [product(9, 100.0), product(4, 100.0)], [match(9, "a"), match(4, "a")])
    assert P.load(tmp_path)["a"].idealo_id == 4


def test_the_newest_complete_snapshot_is_read(tmp_path):
    snapshot(tmp_path, "2026-11-19", [product(1, 5.0)], [match(1, "a")])
    snapshot(tmp_path, "2026-11-20", [product(1, 7.0)], [match(1, "a")])
    write(tmp_path / "2026-11-21", "products.jsonl", [product(1, 1.0)])  # no matches yet: unfinished
    (tmp_path / "notes").mkdir()
    assert P.latest_snapshot(tmp_path).name == "2026-11-20"
    assert P.load(tmp_path)["a"].amount == 7.0


def test_no_snapshot_means_no_prices(tmp_path):
    assert not P.load(None) and not P.load(tmp_path / "missing") and not P.load(tmp_path)
    assert P.latest_snapshot(tmp_path / "missing") is None


def test_the_catalogue_keeps_only_priced_phones_and_takes_nothing_else_from_idealo(catalogue, tmp_path):
    a, b = catalogue.phones[0], catalogue.phones[1]
    snapshot(tmp_path, "2026-11-20", [product(1, 321.0, offers=1)], [match(1, a.rec["slug"])])
    small = C.load(DATA_DIR, tmp_path)
    assert [p.rec["slug"] for p in small.phones] == [a.rec["slug"]] and b.rec["slug"] not in small.by_slug
    pa = small.by_slug[a.rec["slug"]]
    assert pa.facts["price"] == 321.0 and pa.card["price"] == "€321" and "rating" not in pa.card
    assert C.price_note(pa) == "Lowest price on idealo.it, 20 Nov 2026 · 1 offer"
    assert C.price_note(replace(pa, price=replace(pa.price, offers=12))).endswith("· 12 offers")
    assert pa.rec == a.rec  # the datasheet is GSMArena's, untouched
    assert small.brands == [a.facts["brand"]]


def test_the_price_links_to_its_own_products_page_on_idealo_only(tmp_path):
    page = "https://www.idealo.it/confronta-prezzi/2/acme-one.html"
    snapshot(
        tmp_path,
        "2026-11-20",
        [
            {**product(1, 900.0), "url": "https://www.idealo.it/confronta-prezzi/1/acme-one-512.html"},
            {**product(2, 700.0), "url": page},  # the cheapest: its page, not the dearer one's
            {**product(3, 300.0), "url": "https://example.com/phish"},  # anything but idealo.it is dropped
            product(4, 200.0),  # listed with no page of its own
        ],
        [match(1, "a-1"), match(2, "a-1"), match(3, "b-2"), match(4, "c-3")],
    )
    got = P.load(tmp_path)
    assert got["a-1"].url == page
    assert got["b-2"].url is None and got["c-3"].url is None
