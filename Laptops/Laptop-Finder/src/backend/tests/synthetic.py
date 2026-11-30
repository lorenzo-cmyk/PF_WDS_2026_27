"""A small, made-up copy of the inputs the build reads (Prices' snapshot, Datasheets' pages, Prices' pictures), so
the tests never depend on the real data, which is not in git. `make_inputs(root)` writes them under `root`.
"""

from __future__ import annotations

import json
from pathlib import Path

SNAPSHOT = "2026-11-29"


def GB(n):  # pylint: disable=invalid-name
    return {"amount": n, "unit": "GB"}


def product(pid, brand, name, price, offers, *, category="Notebook multimediale", **specs) -> dict:
    return {
        "_schema": "idealo.product/1",
        "snapshot": SNAPSHOT,
        "id": pid,
        "url": f"https://www.idealo.it/confronta-prezzi/{pid}/x.html",
        "brand": brand,
        "name": f"{brand} {name}",
        "specs": {"category": category, **specs},
        "price": {"amount": price, "currency": "EUR"},
        "offers": offers,
    }


def page(
    nid,
    title,
    *,
    cpu,
    gpu,
    ram=16,
    storage=512,
    inches=15.6,
    panel="IPS",
    hz=60,
    wh=70,
    kg=1.8,
    brand="auto",
    os="Microsoft Windows 11 Home",
    **extra,
) -> dict:
    """A Notebookcheck page. `brand` is its structured-data brand: "auto" the title's first word, None none."""
    gpu_name, vram = gpu
    brand = title.split()[0] if brand == "auto" else brand
    return {
        "_schema": "notebookcheck.page/1",
        "id": nid,
        "url": f"https://www.notebookcheck.net/P.{nid}.0.html",
        "title": title,
        **({"structured_data": {"name": title, "brand": brand}} if brand else {}),
        "specs": {
            "elements": [
                {
                    "label": "Connections",
                    "text": extra.get("ports", "2 USB 3.2 Gen1, 1 HDMI, Card Reader: SD"),
                },
                {
                    "label": "Networking",
                    "text": extra.get("net", "802.11 a/b/g/n/ac/ax, Bluetooth 5.3"),
                },
                {"label": "Camera", "text": "Webcam: FHD"},
                {"label": "Links", "text": "homepage"},
            ],
            "cpu": {"name": cpu, "cores": 8, "threads": 16, "max_ghz": 5.1},
            "gpu": {"name": gpu_name, **({"vram_gb": vram} if vram else {})},
            "ram": {"size_gb": ram, "type": "DDR5"},
            "storage": [{"text": f"{storage} GB SSD", "size_gb": storage}],
            "display": {
                "diagonal_inches": inches, "aspect_ratio": "16:10", "width_px": 1920, "height_px": 1200,
                "ppi": 150, "panel": panel, "glossy": False, "refresh_hz": hz,
            },  # fmt: skip
            "battery": {"wh": wh, "chemistry": "Lithium-Ion", "cells": 4},
            "weight_kg": kg,
            "dimensions": {"height_mm": 20, "width_mm": 350, "depth_mm": 240},
            "os": os,
        },
        "score": {
            "average_percent": 84,
            "label": "good",
            "votes": 3,
            "reviews": 4,
            "ratings": {"price": 80},
        },
        "pros": ["Quiet"],
        "cons": ["Glossy"],
    }


def match(pid, status, *, nbc=None, confidence=None, method="algorithm", candidates=None) -> dict:
    out = {
        "_schema": "idealo.match/1",
        "snapshot": SNAPSHOT,
        "idealo_id": pid,
        "status": status,
        "method": method,
    }
    if status == "matched":
        out.update(
            nbc_id=nbc,
            url=f"https://www.notebookcheck.net/P.{nbc}.0.html",
            nbc_name=f"Page {nbc}",
            score=7.5,
        )
        if confidence:
            out["confidence"] = confidence
    if candidates:
        out["candidates"] = [
            {
                "nbc_id": c,
                "url": f"https://www.notebookcheck.net/P.{c}.0.html",
                "name": f"Page {c}",
                "score": 4.0,
            }
            for c in candidates
        ]
    return out


def inputs() -> tuple[list[dict], list[dict], list[dict]]:
    """(products, matches, pages): eighteen products on eleven pages, covering every way a product can be matched."""

    def d(inches, res="Full HD", hz=None):
        return {"inches": inches, "resolution": res, **({"hz": hz} if hz else {})}

    products = [
        # 1 gaming, high match, idealo has everything but the weight
        product(
            1,
            "Acme",
            "Blaze 16 B16",
            1499.0,
            12,
            category="Notebook gaming",
            display=d(16, "WQXGA", 165),
            processor="Intel Core i9-14900HX",
            ram=GB(32),
            ssd=GB(1000),
            graphics="NVIDIA GeForce RTX 4070",
            video_memory=GB(8),
            os="Windows 11 Home",
        ),
        # 2 ultraportable, high match, idealo lacks cpu/gpu/ram/ssd: filled from the page
        product(
            2,
            "Acme",
            "Air 14 A14",
            1099.0,
            5,
            display=d(14, "WUXGA"),
            os="Windows 11 Home",
            weight_kg=1.2,
        ),
        # 3 same page as 2, medium match: nothing configuration-dependent is taken
        product(3, "Acme", "Air 14 A14 Pro", 1299.0, 2, display=d(14, "WUXGA"), weight_kg=1.25),
        # 4 office, high match whose page tested another configuration
        product(
            4,
            "BETA",
            "Work 15 W15",
            699.0,
            20,
            category="Notebook business",
            display=d(15.6),
            processor="Intel Core i5-1335U",
            ram=GB(8),
            ssd=GB(256),
            graphics="Intel Iris Xe Graphics",
            os="Windows 11 Professional",
            weight_kg=1.7,
        ),
        # 5 Apple, matched by hand (override), OLED page
        product(
            5,
            "Apple",
            "MacBook Pro 14 M4 Pro",
            2199.0,
            30,
            display={"inches": 14.2, "resolution": "Retina"},
            processor="Apple M4 Pro",
            ram=GB(24),
            ssd=GB(1000),
            graphics="Apple M4 Pro Graphics",
            os="macOS Tahoe",
            ai="Apple Intelligence",
            battery_hours=17,
            weight_kg=1.6,
        ),
        # 6 chromebook, unmatched, little listed
        product(
            6,
            "Beta",
            "Chromebook 14 C14",
            299.0,
            8,
            category="Chromebook",
            display=d(14),
            processor="Intel Celeron N4500",
            ram=GB(4),
            ssd=GB(64),
            os="Chrome OS",
            weight_kg=1.4,
        ),
        # 7 convertible, ambiguous, with candidates
        product(
            7,
            "Beta",
            "Flip 13 F13",
            899.0,
            4,
            category="Notebook convertibile",
            display=d(13.3, "WUXGA"),
            processor="AMD Ryzen 5 7530U",
            ram=GB(16),
            ssd=GB(512),
            weight_kg=1.3,
        ),
        # 8 AI laptop, unmatched, Snapdragon
        product(
            8,
            "Gamma",
            "Snap 15 S15",
            999.0,
            6,
            category="Notebook AI",
            display=d(15.6),
            processor="Qualcomm Snapdragon X Plus X1P-42-100",
            ram=GB(16),
            ssd=GB(512),
            ai="Microsoft Copilot",
            os="Windows 11 Home",
            weight_kg=1.6,
        ),
        # 9 matched to a page that was not downloaded: counts as unmatched
        product(9, "Gamma", "Ghost 15 G15", 799.0, 3, display=d(15.6), weight_kg=1.9),
        # 10 no spec at all but the category and the price
        product(10, "Gamma", "Bare 15", 499.0, 1),
        # 11 creator: 16 GB, dedicated entry GPU, matched high, page with OLED
        product(
            11,
            "Delta",
            "Studio 16 S16",
            1799.0,
            9,
            display=d(16, "WQXGA+", 120),
            processor="AMD Ryzen 7 8845HS",
            ram=GB(32),
            ssd=GB(2000),
            graphics="NVIDIA GeForce RTX 4050",
            os="Windows 11 Professional",
            weight_kg=2.0,
        ),
        # 12 TB-sized storage and a hard disk
        product(
            12,
            "Delta",
            "Old 15 O15",
            449.0,
            2,
            display=d(15.6),
            processor="Intel Core i3-1115G4",
            ram=GB(8),
            hdd=GB(1000),
            os="Free DOS",
            weight_kg=2.1,
        ),
        # 13 cheap gaming-categorised, no GPU listed
        product(
            13,
            "Acme",
            "Nitro 15 N15",
            899.0,
            7,
            category="Notebook gaming",
            display=d(15.6, hz=144),
            processor="AMD Ryzen 5 7535HS",
            ram=GB(16),
            ssd=GB(512),
            os="senza",
            weight_kg=2.3,
        ),
        # 14 high-end workstation graphics
        product(
            14,
            "Delta",
            "Pro 17 P17",
            3499.0,
            3,
            display=d(17, "4K"),
            processor="Intel Core Ultra 9 285HX",
            ram=GB(64),
            ssd=GB(2000),
            graphics="NVIDIA RTX PRO 3000",
            video_memory=GB(12),
            os="Windows 11 Home",
            weight_kg=2.9,
        ),
        # 15 priced, but no offers: left out of the dataset
        product(15, "Delta", "Dead 15", 199.0, 0, display=d(15.6)),
        # 16 ambiguous: not in the dataset
        product(16, "Beta", "Maybe 14 M14", 599.0, 3, display=d(14)),
        # 17 another configuration of page 101, cheaper, a medium match, a hard disk
        product(
            17,
            "Acme",
            "Blaze 16 B16 Lite",
            1199.0,
            4,
            category="Notebook gaming",
            display=d(16),
            processor="Intel Core i7-14700HX",
            ram=GB(16),
            ssd=GB(512),
            graphics="NVIDIA GeForce RTX 4060",
        ),
        # 18 the same configuration as page 101's, a second colour, with nothing but its name listed
        product(18, "Acme", "Blaze 16 B16 White", 1549.0, 2, category="Notebook gaming", display=d(16)),
    ]
    matches = [
        match(1, "matched", nbc=101, confidence="high"),
        match(2, "matched", nbc=102, confidence="high"),
        match(3, "matched", nbc=102, confidence="medium"),
        match(4, "matched", nbc=104, confidence="high"),
        match(5, "matched", nbc=105, method="override"),
        match(6, "matched", nbc=106, confidence="high"),
        match(7, "matched", nbc=107, confidence="medium"),
        match(8, "matched", nbc=108, confidence="high"),
        match(9, "matched", nbc=999, confidence="high"),  # a page we did not download
        match(10, "unmatched"),
        match(11, "matched", nbc=111, confidence="high"),
        match(12, "matched", nbc=112, confidence="high"),
        match(13, "matched", nbc=113, confidence="high"),
        match(14, "matched", nbc=114, confidence="high"),
        match(15, "matched", nbc=115, confidence="high"),  # no offers
        match(16, "ambiguous", candidates=[301, 302]),
        match(17, "matched", nbc=101, confidence="medium"),
        match(18, "matched", nbc=101, confidence="high"),
    ]
    pages = [
        page(
            106,
            "Beta Chromebook 14 C14",
            os="Chrome OS",
            cpu="Intel Celeron N4500",
            gpu=("Intel UHD Graphics 600", None),
            ram=4,
            storage=64,
            inches=14,
            wh=42,
            kg=1.4,
        ),
        page(
            107,
            "Beta Flip 13 F13",
            cpu="AMD Ryzen 5 7530U",
            gpu=("AMD Radeon Graphics", None),
            ram=16,
            storage=512,
            inches=13.3,
            wh=54,
            kg=1.3,
        ),
        page(
            108,
            "Gamma Snap 15 S15",
            cpu="Qualcomm Snapdragon X Plus X1P-42-100",
            gpu=("Qualcomm Adreno X1-45", None),
            ram=16,
            storage=512,
            wh=58,
            kg=1.6,
        ),
        page(
            112,
            "Delta Old 15 O15",
            brand=None,
            cpu="Intel Core i3-1115G4",
            gpu=("Intel UHD Graphics Xe G4 48EUs", None),
            ram=8,
            storage=0,
            kg=2.1,
        ),
        page(
            113,
            "Acme Nitro 15 N15",
            cpu="AMD Ryzen 5 7535HS",
            gpu=("NVIDIA GeForce RTX 4060 Laptop", 8),
            ram=16,
            storage=512,
            hz=144,
            wh=57,
            kg=2.3,
            ports="2 USB 3.2 Gen1, 1 HDMI",
        ),
        page(
            114,
            "Delta Pro 17 P17",
            cpu="Intel Core Ultra 9 285HX",
            gpu=("NVIDIA RTX PRO 3000", 12),
            ram=64,
            storage=2048,
            inches=17,
            wh=99,
            kg=2.9,
            ports="2 Thunderbolt 4, 1 HDMI 2.1, Card Reader: SD",
        ),
        page(
            115, "Delta Dead 15", brand=None, cpu="Intel Core i5-1235U", gpu=("Intel Iris Xe Graphics G7 80EUs", None)
        ),
        page(
            101,
            "Acme Blaze 16 B16",
            cpu="Intel Core i9-14900HX",
            gpu=("NVIDIA GeForce RTX 4070 Laptop", 8),
            ram=32,
            storage=1024,
            inches=16,
            hz=165,
            wh=90,
            kg=2.4,
            ports="1 USB4 40 Gbps, 1 HDMI, Card Reader: microSD",
        ),
        page(
            102,
            "Acme Air 14 A14",
            cpu="Intel Core Ultra 7 155H",
            gpu=("Intel Arc 8-Core iGPU", None),
            ram=16,
            storage=512,
            inches=14,
            panel="OLED",
            hz=120,
            wh=65,
            kg=1.2,
            net="802.11be (Wi-Fi 7), Bluetooth 5.4",
        ),
        page(
            104,
            "Beta Work 15 W15",
            cpu="Intel Core i7-1355U",
            gpu=("Intel Iris Xe Graphics G7 96EUs", None),
            ram=16,
            storage=512,
            wh=56,
            kg=1.7,
        ),
        page(
            105,
            "Apple MacBook Pro 14 M4 Pro",
            os="macOS Sequoia",
            cpu="Apple M4 Pro",
            gpu=("Apple M4 Pro 20-Core GPU", None),
            ram=24,
            storage=1000,
            inches=14.2,
            panel="Mini-LED",
            hz=120,
            wh=72,
            kg=1.6,
        ),
        page(
            111,
            "Delta Studio 16 S16",
            cpu="AMD Ryzen 7 8845HS",
            gpu=("NVIDIA GeForce RTX 4050 Laptop", 6),
            ram=32,
            storage=2048,
            inches=16,
            panel="OLED",
            hz=120,
            wh=80,
            kg=2.0,
        ),
    ]
    return products, matches, pages


LIBRARY = {  # Notebookcheck's own categories, by page id (112 has none, 115 is not in the library at all)
    101: "Gaming", 102: "Subnotebook", 104: "Office", 105: "Multimedia", 106: "Office", 107: "Convertible",
    108: "Office", 111: "Workstation", 113: "Gaming", 114: "Workstation",
}  # fmt: skip


def library() -> list[dict]:
    """Datasheets' library.jsonl rows of the made-up pages: category and manufacturer, as Notebookcheck lists them."""
    rows = [
        {"_schema": "notebookcheck.library/1", "id": i, "category": c, "manufacturer": "Maker"}
        for i, c in LIBRARY.items()
    ]
    rows.append({"_schema": "notebookcheck.library/1", "id": 112, "manufacturer": "Deltatech"})
    return rows


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def make_inputs(root: Path) -> dict[str, Path]:
    """Writes the made-up inputs under `root`; returns the paths `build.build` takes (prices_dir, pages_file,
    library_file, images_dir). Products 1 to 14 have a picture."""
    products, matches, pages = inputs()
    prices = root / "Prices" / "data" / "parsed"
    write_jsonl(prices / SNAPSHOT / "products.jsonl", products)
    write_jsonl(prices / SNAPSHOT / "matches.jsonl", matches)
    pages_file = root / "Datasheets" / "data" / "parsed" / "pages.jsonl"
    write_jsonl(pages_file, pages)
    library_file = root / "Datasheets" / "data" / "parsed" / "library.jsonl"
    write_jsonl(library_file, library())
    images = root / "Prices" / "data" / "images"
    images.mkdir(parents=True)
    for p in products[:14]:
        (images / f"{p['id']}.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    return {"prices_dir": prices, "pages_file": pages_file, "library_file": library_file, "images_dir": images}
