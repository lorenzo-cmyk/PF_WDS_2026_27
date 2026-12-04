"""A small, made-up copy of the parsed inputs the catalogue reads (Datasheets' datasheets.jsonl and combos.jsonl,
Prices' idealo snapshot), so the tests never depend on the real data, which is not in git. `make_inputs(root)`
writes them under `root`; the catalogue is the phones that have an idealo price (all but the Gamma Tune).
"""

from __future__ import annotations

import json
from pathlib import Path

SNAPSHOT = "2026-11-24"


def GB(n):
    return {"amount": n, "unit": "GB"}


def phone(
    slug,
    nid,
    brand,
    name,
    *,
    vendor,
    chipset,
    os=("Android", "14"),
    announced=(2025, 1, 15),
    released=None,
    state="available",
    network=("GSM", "HSPA", "LTE", "5G"),
    inches=6.5,
    tech="IPS LCD",
    hz=(90,),
    weight=190,
    battery=5000,
    watts=33,
    internal=((128, 8),),
    jack="yes",
    nfc=True,
    sim=("Nano-SIM", "Nano-SIM"),
    wireless=False,
    card=True,
    ip68=False,
    colors=("Black",),
) -> dict:
    """A GSMArena parsed datasheet (gsmarena.datasheet/1), made up. `internal` is (storage GB, RAM GB) pairs;
    `released` None (or a future date) means not released yet; `battery` None means no battery listed."""
    rec = {
        "_schema": "gsmarena.datasheet/1",
        "slug": slug,
        "gsmarena_id": nid,
        "url": f"https://www.gsmarena.com/{slug}.php",
        "brand": brand,
        "name": name,
        "source": {"file": f"phones/{slug}.html", "origin": "test"},
        "picture": {
            "url": f"https://example.test/{slug}.jpg",
            "file": f"test/{slug}.jpg",
            "pictures_page": f"{slug}-pictures-{nid}.php",
        },
        "network": {
            "technologies": list(network),
            "bands_2g": [{"standard": "GSM", "bands": ["850", "900"]}],
            "bands_4g": [{"bands": ["1", "3", "7", "20"]}],
            "speed": [{"name": "LTE"}],
        },
        "launch": {
            "announced": {"date": {"year": announced[0], "month": announced[1], "day": announced[2]}},
            "status": {
                "state": state,
                **({"released": _date(released)} if released else {}),
            },
        },
        "body": {
            "dimensions": [{"height_mm": 160.0, "width_mm": 75.0, "thickness_mm": [8]}],
            **({"weight": [{"grams": weight}]} if weight else {}),
            "build": [{"part": "front", "material": "Glass"}],
            "sim": [{"slots": list(sim)}],
            **({"ingress": [{"ratings": ["IP68"]}]} if ip68 else {}),
        },
        "display": {
            "type": {"technology": tech, **({"refresh_hz": list(hz)} if hz else {})},
            **(
                {
                    "size": {"inches": inches, "area_cm2": 100.0, "screen_to_body_percent": 85.0},
                    "resolution": {"width_px": 1080, "height_px": 2400, "aspect_ratio": "20:9", "ppi": 400},
                }
                if inches
                else {}
            ),
            "protection": [{"name": "Test Glass"}],
        },
        "platform": {
            "os": {"name": os[0], "version": os[1]},
            "chipset": [{"vendor": vendor, "name": chipset, "process_nm": 4}],
            "cpu": [{"cores": 8, "clusters": [{"cores": 8, "ghz": 2.5, "core": "Cortex-A"}]}],
            "gpu": [{"name": "Test GPU"}],
        },
        "memory": {
            "card_slot": [{"present": card, "type": "microSDXC", "shared_with_sim": True}],
            "internal": [{"storage": GB(s), **({"ram": GB(r)} if r else {})} for s, r in internal],
        },
        "main_camera": {
            "count": "Dual",
            "modules": [{"mp": 50, "role": "wide", "autofocus": "PDAF"}, {"mp": 12, "role": "ultrawide"}],
            "features": [{"name": "LED flash"}],
            "video": [{"resolution": "4K"}],
        },
        "selfie_camera": {"count": "Single", "modules": [{"mp": 16}], "video_present": True},
        "sound": {"loudspeaker": {"present": True}, "jack_3_5mm": jack},
        "comms": {
            "wlan": {"present": True, "standards": ["a", "b", "g", "n", "ac"], "bands": "dual-band"},
            "bluetooth": {"present": True, "version": "5.3"},
            "positioning": {"present": True, "systems": [{"system": "GPS"}]},
            "nfc": {"present": nfc},
            "usb": {"connector": "USB Type-C", "version": "2.0"},
        },
        "features": {"sensors": [{"name": "Fingerprint", "detail": "side-mounted"}]},
        **(
            {
                "battery": {
                    "type": [{"chemistry": "Li-Ion", "mah": battery}],
                    **(
                        {
                            "charging": [
                                {"method": "wired", "watts": watts},
                                *([{"method": "wireless", "watts": 15}] if wireless else []),
                            ]
                        }
                        if watts
                        else {}
                    ),
                }
            }
            if battery
            else {}
        ),
        "misc": {"colors": list(colors), "models": [f"TEST-{nid}"]},
    }
    return rec


def _date(day) -> dict:
    return {"year": day[0], "month": day[1], **({"day": day[2]} if len(day) > 2 else {})}


# slug, id, brand, name, chipset vendor/name, dates, specs: fourteen priced phones and an unpriced one.
PHONES = [
    # The hero: two configurations, five idealo listings each, combos, the Amazon.it fixture's phone.
    {
        "slug": "acme_one-101",
        "nid": 101,
        "brand": "Acme",
        "name": "Acme One",
        "vendor": "Qualcomm",
        "chipset": "Snapdragon 8 Elite",
        "announced": (2026, 9, 1),
        "released": (2026, 10, 15),
        "inches": 6.3,
        "tech": "AMOLED",
        "hz": (120,),
        "weight": 187,
        "battery": 5000,
        "watts": 65,
        "internal": ((256, 8), (512, 8)),
        "jack": "no",
        "sim": ("Nano-SIM", "eSIM"),
        "wireless": True,
        "card": False,
        "ip68": True,
    },
    # This page's phone in two scenarios: its battery and weight are what they check.
    {
        "slug": "beta_one-102",
        "nid": 102,
        "brand": "Beta",
        "name": "Beta One",
        "vendor": "Apple",
        "chipset": "A19",
        "os": ("iOS", "18"),
        "announced": (2025, 9, 9),
        "released": (2025, 9, 19),
        "inches": 6.1,
        "tech": "OLED",
        "hz": (60,),
        "weight": 171,
        "battery": 3349,
        "watts": 25,
        "internal": ((128, 8),),
        "jack": "no",
        "sim": ("Nano-SIM", "eSIM"),
        "ip68": True,
    },
    # The search-tolerance phone ("gamma s25" in several spellings); a Samsung Exynos chip.
    {
        "slug": "ceta_gamma_s25-103",
        "nid": 103,
        "brand": "Ceta",
        "name": "Ceta Gamma S25",
        "vendor": "Exynos",
        "chipset": "Exynos 2400",
        "announced": (2025, 1, 22),
        "released": (2025, 1, 22),
        "inches": 6.2,
        "tech": "AMOLED",
        "hz": (120,),
        "weight": 162,
        "battery": 4000,
        "watts": 25,
        "internal": ((128, 8), (256, 12)),
    },
    {
        "slug": "delta_nova-104",
        "nid": 104,
        "brand": "Delta",
        "name": "Delta Nova",
        "vendor": "Mediatek",
        "chipset": "Dimensity 8300",
        "announced": (2024, 10, 20),
        "released": (2024, 11, 10),
        "inches": 6.6,
        "weight": 199,
        "battery": 5080,
        "watts": 45,
        "internal": ((256, 8),),
    },
    {
        "slug": "eta_aria-105",
        "nid": 105,
        "brand": "Eta",
        "name": "Eta Aria",
        "vendor": "Unisoc",
        "chipset": "T820",
        "network": ("GSM", "HSPA", "LTE"),
        "announced": (2024, 2, 10),
        "released": (2024, 3, 15),
        "inches": 6.52,
        "hz": (),
        "weight": 210,
        "battery": 5000,
        "watts": None,
        "internal": ((64, 4),),
        "nfc": False,
        "sim": ("Nano-SIM", "Nano-SIM"),
        "card": True,
    },
    # A 6000 mAh battery the store tests query for; released in the future, so never "new".
    {
        "slug": "femi_pico-106",
        "nid": 106,
        "brand": "Femi",
        "name": "Femi Pico",
        "vendor": "Qualcomm",
        "chipset": "Snapdragon 6 Gen 1",
        "announced": (2026, 8, 1),
        "released": (2027, 2, 1),
        "inches": 6.5,
        "weight": 195,
        "battery": 6000,
        "watts": 33,
        "internal": ((128, 6),),
    },
    {
        "slug": "acme_two-107",
        "nid": 107,
        "brand": "Acme",
        "name": "Acme Two",
        "vendor": "Google",
        "chipset": "Tensor G4",
        "announced": (2024, 9, 1),
        "released": (2024, 10, 24),
        "inches": 6.7,
        "tech": "OLED",
        "hz": (120,),
        "weight": 203,
        "battery": 5100,
        "watts": 30,
        "internal": ((128, 8), (256, 8)),
        "jack": "no",
        "sim": ("Nano-SIM", "eSIM"),
        "wireless": True,
        "card": False,
        "ip68": True,
    },
    # Small and light, newly released.
    {
        "slug": "acme_mini-108",
        "nid": 108,
        "brand": "Acme",
        "name": "Acme Mini",
        "vendor": "Qualcomm",
        "chipset": "Snapdragon 7s Gen 2",
        "announced": (2026, 10, 1),
        "released": (2026, 11, 1),
        "inches": 6.1,
        "tech": "AMOLED",
        "weight": 165,
        "battery": 4500,
        "watts": 45,
        "internal": ((128, 8),),
        "jack": "no",
        "sim": ("Nano-SIM", "eSIM"),
        "ip68": True,
    },
    {
        "slug": "beta_max-109",
        "nid": 109,
        "brand": "Beta",
        "name": "Beta Max",
        "vendor": "Mediatek",
        "chipset": "Dimensity 9400",
        "announced": (2026, 8, 15),
        "released": (2026, 9, 20),
        "inches": 6.8,
        "tech": "AMOLED",
        "hz": (144,),
        "weight": 220,
        "battery": 6500,
        "watts": 120,
        "internal": ((512, 12), (1024, 16)),
        "jack": "no",
        "sim": ("Nano-SIM", "eSIM"),
        "wireless": True,
        "card": False,
        "ip68": True,
    },
    # A screen but no battery: the describe test's sparse phone (three glance meters).
    {
        "slug": "ceta_flat-110",
        "nid": 110,
        "brand": "Ceta",
        "name": "Ceta Flat",
        "vendor": "Unisoc",
        "chipset": "T606",
        "network": ("GSM", "HSPA", "LTE"),
        "announced": (2023, 4, 1),
        "released": (2023, 5, 1),
        "inches": 6.6,
        "hz": (60,),
        "weight": 200,
        "battery": None,
        "watts": 18,
        "internal": ((64, 4),),
        "nfc": False,
        "card": True,
    },
    # Neither battery, screen, weight nor charging: no glance at all; no release date either.
    {
        "slug": "delta_zero-111",
        "nid": 111,
        "brand": "Delta",
        "name": "Delta Zero",
        "vendor": "Qualcomm",
        "chipset": "Snapdragon 4 Gen 2",
        "announced": (2025, 5, 1),
        "released": None,
        "inches": None,
        "tech": "IPS LCD",
        "hz": (),
        "weight": None,
        "battery": None,
        "watts": None,
        "internal": ((128, 4),),
        "jack": "no",
        "nfc": False,
    },
    {
        "slug": "acme_fold-112",
        "nid": 112,
        "brand": "Acme",
        "name": "Acme Fold",
        "vendor": "Kirin",
        "chipset": "Kirin 9010",
        "announced": (2026, 10, 20),
        "released": (2026, 11, 10),
        "inches": 7.9,
        "tech": "OLED",
        "hz": (120,),
        "weight": 250,
        "battery": 4800,
        "watts": 66,
        "internal": ((512, 12),),
        "jack": "no",
        "sim": ("Nano-SIM", "eSIM"),
        "wireless": True,
        "card": False,
    },
    {
        "slug": "eta_line-113",
        "nid": 113,
        "brand": "Eta",
        "name": "Eta Line",
        "vendor": "Exynos",
        "chipset": "Exynos 1480",
        "announced": (2025, 3, 10),
        "released": (2025, 4, 10),
        "inches": 6.5,
        "tech": "AMOLED",
        "hz": (120,),
        "weight": 190,
        "battery": 5000,
        "watts": 25,
        "internal": ((128, 8), (256, 8)),
        "ip68": True,
    },
    {
        "slug": "beta_dot-114",
        "nid": 114,
        "brand": "Beta",
        "name": "Beta Dot",
        "vendor": "Mediatek",
        "chipset": "Helio G99",
        "network": ("GSM", "HSPA", "LTE"),
        "announced": (2024, 7, 1),
        "released": (2024, 8, 20),
        "inches": 6.5,
        "weight": 185,
        "battery": 5200,
        "watts": 33,
        "internal": ((128, 8),),
    },
    # No idealo listing: not in the catalogue. Its name is what the no-price scenario asks for.
    {
        "slug": "gamma_tune-115",
        "nid": 115,
        "brand": "Gamma",
        "name": "Gamma Tune",
        "vendor": "Unisoc",
        "chipset": "T603",
        "network": ("GSM", "HSPA", "LTE"),
        "announced": (2023, 1, 10),
        "released": (2023, 2, 10),
        "inches": 6.5,
        "hz": (60,),
        "weight": 205,
        "battery": 4500,
        "watts": 10,
        "internal": ((64, 3),),
    },
]


def product(pid, name, amount, offers, memory=None, slug=None, brand="Acme", status="matched") -> tuple[dict, dict]:
    """An idealo product and its match row: the matching found it to be `memory` (ram GB, storage GB)."""
    url = f"https://www.idealo.it/confronta-prezzi/{pid}/p.html"
    return (
        {
            "_schema": "idealo.product/1",
            "snapshot": SNAPSHOT,
            "id": pid,
            "url": url,
            "brand": brand,
            "name": name,
            "price": {"amount": amount, "currency": "EUR"},
            "offers": offers,
        },
        {
            "_schema": "idealo.match/1",
            "snapshot": SNAPSHOT,
            "idealo_id": pid,
            "name": name,
            "brand": brand,
            "status": status,
            **({"slug": slug} if slug else {}),
            **({"memory": {"ram_gb": memory[0], "storage_gb": memory[1]}} if memory else {}),
        },
    )


def priced() -> tuple[list[dict], list[dict]]:
    """The catalogue's idealo snapshot: every phone but the Gamma Tune has a price."""
    rows: list[tuple[dict, dict]] = []
    pid = 1000

    def add(name, amount, offers, memory, slug, brand="Acme"):
        nonlocal pid
        pid += 1
        rows.append(product(pid, name, amount, offers, memory, slug, brand))

    # The hero: five 256 GB listings from €837.90, five 512 GB ones from €1,159 (23 offers).
    for amount, offers in ((837.9, 48), (849.0, 30), (859.0, 12), (879.0, 5), (889.0, 2)):
        add(f"Acme One 256GB ({offers} offers)", amount, offers, (8, 256), "acme_one-101")
    for i, (amount, offers) in enumerate(((1159.0, 23), (1179.0, 9), (1199.0, 4), (1249.0, 2), (1299.0, 1))):
        name = "Acme One 512GB Black" if i == 0 else f"Acme One 512GB ({offers} offers)"
        add(name, amount, offers, (8, 512), "acme_one-101")
    # The model as a whole, configuration unknown: the "Other listings" line, never the cheapest.
    add("Acme One Special Edition", 1400.0, 1, None, "acme_one-101")
    add("Beta One 128GB", 699.0, 21, (8, 128), "beta_one-102", "Beta")
    add("Beta One 128GB Red", 719.0, 7, (8, 128), "beta_one-102", "Beta")
    add("Ceta Gamma S25 128GB", 249.0, 15, (8, 128), "ceta_gamma_s25-103", "Ceta")
    add("Ceta Gamma S25 256GB", 279.0, 11, (12, 256), "ceta_gamma_s25-103", "Ceta")
    add("Delta Nova 256GB", 289.0, 19, (8, 256), "delta_nova-104", "Delta")
    add("Delta Nova 256GB Blue", 299.0, 6, (8, 256), "delta_nova-104", "Delta")
    add("Eta Aria 64GB", 149.0, 9, (4, 64), "eta_aria-105", "Eta")
    add("Femi Pico 128GB", 199.0, 14, (6, 128), "femi_pico-106", "Femi")
    add("Femi Pico 128GB Green", 209.0, 3, (6, 128), "femi_pico-106", "Femi")
    add("Acme Two 128GB", 449.0, 17, (8, 128), "acme_two-107")
    add("Acme Two 256GB", 479.0, 8, (8, 256), "acme_two-107")
    add("Acme Mini 128GB", 399.0, 22, (8, 128), "acme_mini-108")
    add("Acme Mini 128GB White", 419.0, 4, (8, 128), "acme_mini-108")
    add("Beta Max 512GB", 999.0, 13, (12, 512), "beta_max-109", "Beta")
    add("Beta Max 1TB", 1199.0, 5, (16, 1024), "beta_max-109", "Beta")
    add("Ceta Flat 64GB", 119.0, 10, (4, 64), "ceta_flat-110", "Ceta")
    add("Delta Zero 128GB", 259.0, 9, (4, 128), "delta_zero-111", "Delta")
    add("Acme Fold 512GB", 1499.0, 6, (12, 512), "acme_fold-112")
    add("Eta Line 128GB", 329.0, 12, (8, 128), "eta_line-113", "Eta")
    add("Eta Line 256GB", 359.0, 7, (8, 256), "eta_line-113", "Eta")
    add("Beta Dot 128GB", 179.0, 16, (8, 128), "beta_dot-114", "Beta")
    # Unmatched and ambiguous rows the loader ignores, as on a real snapshot.
    rows.append(product(pid + 1, "Unknown Phone X", 99.0, 2, None, None, "Unknown", "unmatched"))
    rows.append(product(pid + 2, "Acme One 128GB", 1999.0, 1, None, "acme_one-101"))
    rows[-1][1]["status"] = "ambiguous"
    products = [p for p, _ in rows]
    matches = [m for _, m in rows]
    return products, matches


def combos() -> list[dict]:
    """Network capabilities for two phones, in the shape the combos file has."""
    caps = {"lte_ca_max": 5, "nr_nsa": "yes", "nr_bands": [1, 78], "endc_combos": [{"nr": [1], "lte_cc": 5}]}
    return [
        {
            "_schema": "phone-combos/2",
            "brand": "Acme",
            "model": "One",
            "gsmarena_slug": "acme_one-101",
            "gsmarena_name": "Acme One",
            "soc": "Snapdragon 8 Elite",
            "capabilities": caps,
        },
        {
            "_schema": "phone-combos/2",
            "brand": "Beta",
            "model": "Max",
            "gsmarena_slug": "beta_max-109",
            "gsmarena_name": "Beta Max",
            "soc": "Dimensity 9400",
            "capabilities": caps,
        },
    ]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def make_inputs(root: Path) -> dict[str, Path]:
    """Writes the made-up inputs under `root`; returns the data, prices and (empty) Amazon extra dirs."""
    datasheets = [phone(**spec) for spec in PHONES]
    data = root / "Datasheets" / "data"
    write_jsonl(data / "parsed" / "datasheets.jsonl", datasheets)
    write_jsonl(data / "parsed" / "combos.jsonl", combos())
    images = data / "images"
    images.mkdir(parents=True, exist_ok=True)
    for rec in datasheets:
        if rec["slug"] == "gamma_tune-115":
            continue  # not in the catalogue: no picture needed
        (images / f"{rec['slug']}.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    products, matches = priced()
    prices = root / "Prices" / "data" / "parsed"
    write_jsonl(prices / SNAPSHOT / "products.jsonl", products)
    write_jsonl(prices / SNAPSHOT / "matches.jsonl", matches)
    amazon = root / "Prices" / "data" / "extra" / "amazon" / "parsed"
    amazon.mkdir(parents=True, exist_ok=True)
    return {"data_dir": data, "prices_dir": prices, "amazon_dir": amazon}
