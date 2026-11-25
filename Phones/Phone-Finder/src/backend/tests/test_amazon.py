"""Amazon.it prices, read from Prices' extra (amazon.py): an optional extra beside idealo's."""

import datetime as dt
import json
import logging
from pathlib import Path

from phonefinder import amazon as A
from phonefinder.amazon import AmazonSku


def write(folder: Path, name: str, rows: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("\n".join(json.dumps(r) for r in rows) + "\n\n", encoding="utf-8")


def listing(asin: str, amount: float | None = 399.0, **more) -> dict:
    doc = {
        "asin": asin,
        "url": f"https://www.amazon.it/dp/{asin}",
        "title": f"Acme Phone {asin}, 256GB",
        "price": {"currency": "EUR", **({"amount": amount} if amount is not None else {})},
        "scraped_at": "2026-11-24T12:18:12+00:00",
        **more,
    }
    return {k: v for k, v in doc.items() if v is not None}


def matches(*rows) -> list[dict]:
    out = []
    for asin, slug, status, memory in rows:
        out.append(
            {
                "asin": asin,
                "status": status,
                **({"slug": slug} if slug else {}),
                **({"memory": memory} if memory else {}),
            }
        )
    return out


def test_every_matched_listing_is_a_sku_cheapest_first(tmp_path):
    write(
        tmp_path,
        "products.jsonl",
        [listing("B000000001", 449.0), listing("B000000002", 399.0), listing("B000000003", 399.0)],
    )
    write(
        tmp_path,
        "matches.jsonl",
        matches(
            ("B000000001", "a-1", "matched", {"ram_gb": 8, "storage_gb": 256}),
            ("B000000002", "a-1", "matched", {"storage_gb": 0.004}),  # a GSMArena configuration with no RAM
            ("B000000003", "a-1", "matched", None),
        ),
    )
    got = A.load(tmp_path)
    assert list(got) == ["a-1"]
    assert got["a-1"] == (
        AmazonSku(
            "Acme Phone B000000002, 256GB",
            399.0,
            "B000000002",
            "https://www.amazon.it/dp/B000000002",
            dt.date(2026, 11, 24),
            (None, 0.004),
        ),
        AmazonSku(  # the same price: by asin
            "Acme Phone B000000003, 256GB",
            399.0,
            "B000000003",
            "https://www.amazon.it/dp/B000000003",
            dt.date(2026, 11, 24),
        ),
        AmazonSku(
            "Acme Phone B000000001, 256GB",
            449.0,
            "B000000001",
            "https://www.amazon.it/dp/B000000001",
            dt.date(2026, 11, 24),
            (8, 256),
        ),
    )


def test_listings_that_are_not_matched_or_have_no_valid_price_or_link_are_ignored(tmp_path):
    write(
        tmp_path,
        "products.jsonl",
        [
            listing("B000000001", 399.0),
            listing("B000000002", 399.0),  # ambiguous
            listing("B000000003", 399.0),  # unmatched
            listing("B000000004", 399.0),  # not in the matches at all
            listing("B000000005", None),  # no amount
            listing("B000000006", 399.0, price={"currency": "USD", "amount": 399.0}),  # not euros
            listing("B000000007", 399.0, url="https://example.com/dp/B000000007"),  # not amazon.it's
            listing("B000000008", 399.0, url=None),
            listing("B000000009", 399.0, title=None),  # nameless
            listing("B00000000A", 399.0, scraped_at="yesterday"),  # no day to show
            listing("B00000000B", 399.0, scraped_at=None),
        ],
    )
    write(
        tmp_path,
        "matches.jsonl",
        matches(
            ("B000000001", "a-1", "matched", None),
            ("B000000002", None, "ambiguous", None),
            ("B000000003", None, "unmatched", None),
            *[(f"B00000000{c}", "a-1", "matched", None) for c in "56789AB"],
        ),
    )
    assert [k.asin for k in A.load(tmp_path)["a-1"]] == ["B000000001"]


def test_without_the_extra_there_are_no_listings_and_no_failure(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    assert A.load(None) == {}
    assert A.load(tmp_path / "nowhere") == {}
    write(tmp_path, "products.jsonl", [listing("B000000001")])  # one file of the two is not the extra
    assert A.load(tmp_path) == {} and "no Amazon.it prices" in caplog.text


def test_a_listing_with_a_model_word_over_is_another_model_and_a_colour_is_not(tmp_path):
    write(tmp_path, "products.jsonl", [listing("B000000001"), listing("B000000002"), listing("B000000003")])
    rows = matches(
        ("B000000001", "a-1", "matched", None),
        ("B000000002", "a-1", "matched", None),
        ("B000000003", "a-1", "matched", None),
    )
    rows[0]["left_over"] = ["pro"]  # 'C61 Pro' matched to 'C61'
    rows[1]["left_over"] = ["black", "nfc"]
    write(tmp_path, "matches.jsonl", rows)
    assert [k.asin for k in A.load(tmp_path)["a-1"]] == ["B000000002", "B000000003"]


def test_a_malformed_row_is_ignored_not_a_failure(tmp_path):
    write(tmp_path, "products.jsonl", [listing("B000000001"), {"title": "no asin"}, listing("B000000002", price="x")])
    write(
        tmp_path,
        "matches.jsonl",
        matches(("B000000001", "a-1", "matched", None), ("B000000002", "a-1", "matched", None)),
    )
    assert [k.asin for k in A.load(tmp_path)["a-1"]] == ["B000000001"]
