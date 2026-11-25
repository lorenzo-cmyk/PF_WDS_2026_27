"""Reading an Amazon title: the name, the memory, the display, the battery (amazon/titles.py).
The titles are real ones from the scraped catalogue."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.amazon import titles

NAMES = [
    # the description follows a colon, a comma, a dash, a parenthesis or the memory
    ('Apple iPhone 17 256 GB: display 6,3" con ProMotion, chip A19', "Apple iPhone 17"),
    ("Samsung Galaxy S26 FE, 128GB, Blueberry [Versione Italiana]", "Samsung Galaxy S26 FE"),
    ("Google Pixel 11 - Smartphone Android sbloccato - Nero ossidiana, 256GB", "Google Pixel 11"),
    ("Apple iPhone 15 Pro (1 TB) - Titan Blau", "Apple iPhone 15 Pro"),
    ("Apple iPhone Air 512GB sky blue", "Apple iPhone Air"),
    ("Samsung Galaxy A18 4G 4GB+128GB - Black", "Samsung Galaxy A18 4G"),
    ("Redmi Note 15 Pro 5G 8+256 Black (No power adapter included)", "Redmi Note 15 Pro 5G"),
    ('Samsung SM-A176 A17 8+256GB6.7" 5G Blue DS ITA', "Samsung A17"),
    # a parenthesis that is part of the name stays
    (
        "Nothing Phone (3) – Smartphone con tripla fotocamera posteriore da 50 MP",
        "Nothing Phone (3)",
    ),
    ("Nothing Phone (4a) - Tripla Fotocamera 50MP", "Nothing Phone (4a)"),
    # what says what the thing is, or the seller's claim, is not the name
    ("vivo Smartphone V70 FE 5G, fotocamera principale 200 MP OIS", "vivo V70 FE 5G"),
    ("Xiaomi Smartphone Xiaomi Redmi 12 8GB 256GB Pile Argento", "Xiaomi Redmi 12"),
    ("OPPO Reno15 F 5G AI Smartphone, Tripla fotocamera 50+8+2MP", "OPPO Reno15 F 5G"),
    ("XIAOMI Poco X7 Pro 5G Handy 1.5K 120Hz AMOLED Display,8+256GB", "XIAOMI Poco X7 Pro 5G"),
    ('realme P4 Lite Smartphone Batteria 6600mAh, 6,8" HD+', "realme P4 Lite"),
    ("Motorola moto g56 5G con 3 anni di garanzia (8/512GB, 50MP)", "Motorola moto g56 5G"),
    # a display or a refresh rate without its unit, or a size next to the model
    ("OPPO SMARTPHONE OPPO A6x 4G 6,67 4GB/128GB Black Purple", "OPPO A6x 4G"),
    ('XIAOMI Redmi 14C Cellulare 120Hz 6.88" Display, 4+128GB', "XIAOMI Redmi 14C"),
    ('Xiaomi Redmi Note 13 16,9 cm (6.67") Double SIM Android 13', "Xiaomi Redmi Note 13"),
    ("POCO F6 5G Mobile, Nero (8 GB di RAM + 256 GB)", "POCO F6 5G"),
    # a manufacturer's model code is not part of the name
    ("SAMSUNG A576 GALAXY A57 5G (6.7'' - 8/128GB) NAVY", "SAMSUNG GALAXY A57 5G"),
    ("Samsung A366B/Ds Galaxy A36 5G, Dual, 256GB 8GB Ram", "Samsung Galaxy A36 5G"),
    (
        "MOTOROLA XT2503-4 MOTO EDGE 60 FUSION 5G (6.67'' - 8/256GB)",
        "MOTOROLA MOTO EDGE 60 FUSION 5G",
    ),
    ("OPPO A60 CPH2683 - Smartphone LCD da 6,74 pollici", "OPPO A60"),
    ("OnePlus Nord N100 BE2013 Smartphone 4GB+64GB", "OnePlus Nord N100"),
    ("Blackview BV9300 Pro Smartphone 12GB+256GB", "Blackview BV9300 Pro"),  # not a code
    # a figure after a hyphen leaves the hyphen behind: not part of the name
    ("FOSSiBOT F114-120 Hz Rugged smartphone Android 15", "FOSSiBOT F114"),
    # a name with a decimal is a name
    ("Nokia 8.3 5G 8GB 128GB", "Nokia 8.3 5G"),
    # nothing to cut, or nothing left
    ("DUMMY", "DUMMY"),
    ("Smartphone", ""),
]


@pytest.mark.parametrize("title,name", NAMES)
def test_the_name_is_what_the_title_opens_with(title, name):
    assert titles.model_name(title) == name


def test_full_width_characters_and_quote_variants_are_normal():
    assert titles.normalize("REDMI  Note 17（Not charger included）") == (
        "REDMI Note 17(Not charger included)"
    )
    assert titles.normalize("6.7´´ 6.8’’ 6.9''") == '6.7" 6.8" 6.9"'


def gb(amount):
    return {"amount": amount, "unit": "GB"}


SIZES = [
    # pairs
    ("Xiaomi POCO F8 Pro, Smartphone 12+256 GB, Blu", {"ram": gb(12), "storage": gb(256)}),
    ("realme 16 5G Smartphone 8+256GB, Air White", {"ram": gb(8), "storage": gb(256)}),
    ("Samsung A576 (6.7'' - 8/128GB) NAVY", {"ram": gb(8), "storage": gb(128)}),
    ("POCO C71 (6.88'' - 3/64GB) GOLD", {"ram": gb(3), "storage": gb(64)}),
    ("OPPO Find X9 Pro 5G 12/1TB", {"ram": gb(12), "storage": {"amount": 1, "unit": "TB"}}),
    # labels, in Italian, English, French; either order
    ("Poco C71 3GB RAM 64GB ROM Blue", {"ram": gb(3), "storage": gb(64)}),
    ("REDMI Note 17 Black 6G RAM 256G ROM", {"ram": gb(6), "storage": gb(256)}),
    (
        "OPPO Smartphone Reno15F 5G, 8 GB di RAM + 256 GB di memoria",
        {"ram": gb(8), "storage": gb(256)},
    ),
    ("Samsung Galaxy XCover7 Pro 128Go/6Go Double SIM", {"ram": gb(6), "storage": gb(128)}),
    ("Samsung Galaxy A07 LTE, 64 Go de stockage, 4 Go de RAM", {"ram": gb(4), "storage": gb(64)}),
    ("M25, 8 GB di memoria RAM + 256 GB di memoria interna", {"ram": gb(8), "storage": gb(256)}),
    # plain sizes: the smaller is the RAM; one alone is the storage from 32 GB, else the RAM
    ('Apple iPhone 17 Pro Max 1 TB: display 6,9"', {"storage": {"amount": 1, "unit": "TB"}}),
    ("Samsung Galaxy A36 5G 6GB-128GB Negro", {"ram": gb(6), "storage": gb(128)}),
    ("Moto G85 12GB Olive", {"ram": gb(12)}),
    # a card, or what the phone takes, is not its memory
    ("Smartphone 4G, 4GB di RAM + 32GB di ROM / 256GB SD", {"ram": gb(4), "storage": gb(32)}),
    ("Ulefone RugKing 3 Pro 16GB+128GB/SD-2TB", {"ram": gb(16), "storage": gb(128)}),
    # not memory, or not told apart
    ("OPPO Reno15 5G AI Smartphone, Tripla fotocamera 50+50+8MP, 512GB", {"storage": gb(512)}),
    ("nubia Air, 256 GB, RAM 20GB (8+12GB RAM fusion)", {"ram": gb(20)}),
    ("Samsung Galaxy A16 5G", {}),
    ("Nokia 2710 Navigation Edition Movistar, 2 MP, 64 MB Memoria interna", {}),
]


@pytest.mark.parametrize("title,expected", SIZES)
def test_the_memory_the_title_states(title, expected):
    assert titles.sizes(title) == expected


@pytest.mark.parametrize(
    "title,inches",
    [
        ('Apple iPhone 17 256 GB: display 6,3" con ProMotion', 6.3),
        ("Samsung A576 (6.7'' - 8/128GB)", 6.7),
        ("schermo grande da 7,3 pollici", 7.3),
        ("Xiaomi Redmi Note 13 16,9 cm [6.78] Double SIM", 6.78),
        ('Mini smartphone da 3" 4G LTE', None),  # not a plausible phone display
        ("Samsung Galaxy A16 5G", None),
    ],
)
def test_the_display_the_title_states(title, inches):
    assert titles.inches(title) == inches


@pytest.mark.parametrize(
    "title,mah",
    [
        ("realme C71 Smartphone con Batteria 6000mAh e Ricarica 45W", 6000),
        ("Xiaomi 7.000 mAh Display", 7000),
        ("Redmi A7 Pro Batteria 5200MAH", 5200),
        ("Batteria 750", None),
        ("Samsung Galaxy A16 5G", None),
        ("a 300mAh toy", None),
    ],
)
def test_the_battery_the_title_states(title, mah):
    assert titles.battery_mah(title) == mah
