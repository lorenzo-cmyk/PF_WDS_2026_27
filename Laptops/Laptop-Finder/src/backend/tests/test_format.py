"""The small formatters: numbers, euros, sizes, names, and the card and table of a record."""

import pytest

from laptopfinder import format as fmt


@pytest.mark.parametrize(
    "x,decimals,text",
    [
        (None, None, ""),
        (5200, None, "5,200"),
        (6.30, None, "6.3"),
        (1.0, None, "1"),
        (2.4449, None, "2.445"),
        (3, 2, "3.00"),
    ],
)
def test_num(x, decimals, text):
    assert fmt.num(x, decimals) == text


def test_euros_round_halves_up():
    assert fmt.eur(250.5) == "€251" and fmt.eur(837.9) == "€838" and fmt.eur(1349) == "€1,349"


@pytest.mark.parametrize(
    "gb,text",
    [
        (None, None),
        (0, None),
        (16, "16 GB"),
        (512, "512 GB"),
        (1000, "1 TB"),
        (2000, "2 TB"),
        (1500, "1,500 GB"),
        (0.5, "512 MB"),
    ],
)
def test_gb_text(gb, text):
    assert fmt.gb_text(gb) == text


def test_g_walks_dicts_and_lists():
    d = {"a": {"b": [{"c": 1}]}}
    assert fmt.g(d, "a", "b", 0, "c") == 1 and fmt.g(d, "a", "x", "c") is None
    assert fmt.g(d, "a", "b", 5) is None and fmt.g(d, "a", "b", "k") is None and fmt.g(None, "a") is None


def test_short_names():
    assert fmt.cpu_short("Intel Core Ultra 7 155H") == "Core Ultra 7 155H" and fmt.cpu_short("Apple M4") == "Apple M4"
    assert fmt.gpu_short("NVIDIA GeForce RTX 5070") == "GeForce RTX 5070" and fmt.gpu_short(None) is None
    assert fmt.cpu_short(None) is None and fmt.gpu_short("Apple M4 Graphics") == "Apple M4 Graphics"


def test_resolution_prefers_the_pixels():
    assert (
        fmt.resolution({"specs": {"display": {"width_px": 1920, "height_px": 1200, "resolution": "WUXGA"}}})
        == "1920 × 1200"
    )
    assert fmt.resolution({"specs": {"display": {"resolution": "WUXGA"}}}) == "WUXGA"
    assert fmt.resolution({"specs": {}}) is None and fmt.refresh_hz({"specs": {}}) is None


def test_memory_line_variants():
    def rec(skus=(), **s):
        return {"specs": s, "skus": [{"specs": k} for k in skus]}

    assert fmt.memory_line(rec(ram={"gb": 16}, storage={"gb": 1000, "kind": "SSD"})) == {
        "value": "16 GB RAM",
        "detail": "1 TB SSD",
    }
    assert fmt.memory_line(rec(storage={"gb": 64, "kind": "eMMC"})) == {"value": "64 GB eMMC"}
    assert fmt.memory_line(rec(ram={"gb": 8})) == {"value": "8 GB RAM"} and fmt.memory_line(rec()) is None


def test_card_of_a_full_and_a_sparse_record(catalogue):
    full = catalogue.by_slug["acme-air-14-a14-102"].card
    assert full["href"] == "/laptop/acme-air-14-a14-102" and full["price"] == "€1,099" and full["offers"] == 5
    assert {"datasheet", "match"}.isdisjoint(full) and full["image"] == "/images/2.jpg"
    assert full["specs"]["cpu"] == {"value": "Core Ultra 7 155H", "detail": "8c/16t"}
    assert full["specs"]["screen"] == {"value": '14" OLED', "detail": "1920 × 1200 · 120 Hz"}
    assert full["specs"]["battery"] == {"value": "65 Wh"} and full["specs"]["weight"] == "1.2 kg"
    assert full["specs"]["memory"] == {"value": "16 GB RAM", "detail": "512 GB SSD"}
    gaming = catalogue.by_slug["acme-blaze-16-b16-101"].card["specs"]
    assert gaming["gpu"] == {"value": "GeForce RTX 4070", "detail": "8 GB VRAM"}
    assert gaming["memory"] == {"value": "32 GB RAM", "detail": "1 TB SSD"}
    old = catalogue.by_slug["delta-old-15-o15-112"].card["specs"]  # the datasheet has no storage size: not listed
    assert old["memory"] == {"value": "8 GB RAM"}


def test_a_battery_in_hours_alone(catalogue):
    rec = {**catalogue.by_slug["acme-blaze-16-b16-101"].rec, "specs": {"battery": {"hours": 9}}}
    assert fmt.card(rec)["specs"]["battery"] == {"value": "9 h"}


def test_a_card_without_a_picture(catalogue):
    rec = {k: v for k, v in catalogue.by_slug["acme-blaze-16-b16-101"].rec.items() if k != "image"}
    assert "image" not in fmt.card(rec)


def test_table_cells_leave_out_what_is_missing(catalogue):
    lp = catalogue.by_slug["delta-old-15-o15-112"]
    assert lp.cells == {
        "price": "€449", "cpu": "Core i3-1115G4", "gpu": "UHD Graphics Xe G4 48EUs", "ram": "8 GB",
        "screen": '15.6"', "refresh": "60 Hz", "weight": "2.1 kg", "battery": "70 Wh",
        "os": "Microsoft Windows 11 Home",
    }  # fmt: skip
    full = catalogue.by_slug["acme-blaze-16-b16-101"].cells
    assert full["ram"] == "32 GB" and full["storage"] == "1 TB" and full["refresh"] == "165 Hz"
    assert full["weight"] == "2.4 kg" and full["battery"] == "90 Wh" and full["screen"] == '16"'
    facts = {k: None for k in ("ram", "storage", "screen", "refresh", "weight", "battery")}
    assert fmt.table_cells({"specs": {}}, {"price": 499, **facts}) == {"price": "€499"}


def test_use_labels():
    assert fmt.use_labels(["gaming", "2in1"]) == "Gaming, 2-in-1"
