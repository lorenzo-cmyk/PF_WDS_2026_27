"""The description under a title: parsed into fields and rebuilt from them (specs.py, text.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.parsers.specs import RESOLUTION_RE, parse_specs, rebuild, split_items
from src.common.documents import prune
from src.parsers.text import it_format, it_number, squash

# Descriptions as idealo.it wrote them on the notebook listing (2026-11-29).
DESCRIPTIONS = [
    "Notebook AI, 13,6 Pollici, Retina, Intelligenza artificiale integrata Apple Intelligence, "
    "Autonomia della batteria 15 h, 1,23 kg",
    "Notebook AI, 13 Pollici, Retina, Processore Apple A18 Pro, RAM 8 GB, macOS Tahoe, "
    "Intelligenza artificiale integrata Apple Intelligence, Autonomia della batteria 11 h, 1,23 kg",
    "Notebook multimediale, 15,6 Pollici, Full HD, Formato immagine 16:9, 1,61 kg",
    "Notebook multimediale, 15,6 Pollici, Full HD, Processore Intel Core i7-13620H, RAM 16 GB, "
    "Dimensione SSD 512 GB, Scheda video Intel Iris Graphics, Windows 11 Home",
    "Notebook AI, 16 Pollici, WUXGA, Formato immagine 16:10, Frequenza d'aggiornamento 144 Hz, "
    "Processore AMD Ryzen AI 7 350, RAM 32 GB, Dimensione SSD 1.000 GB, Scheda video NVIDIA "
    "GeForce RTX 5070 Ti, Memoria video 12 GB, Windows 11 Home, 2,1 kg",
    "Notebook business, 16 Pollici, WUXGA, Frequenza d'aggiornamento 60 Hz, Processore Intel "
    "Core Ultra 5 225H, RAM 8 GB, Dimensione SSD 512 GB, Scheda video Intel Graphics, senza",
    "Notebook gaming, 16 Pollici, WUXGA, Formato immagine 16:10, Processore AMD Ryzen 7 260, "
    "RAM 16 GB, Dimensione SSD 1.000 GB, Scheda video NVIDIA GeForce RTX 5070, Memoria video "
    "8 GB, Windows 11 Home, Autonomia della batteria 6 h, 2,44 kg",
    "Notebook gaming, 15,6 Pollici, Formato immagine 16:9, 2 kg",
    "Notebook gaming, 15,6 Pollici, Full HD, Formato immagine 16:9, Processore Intel Core "
    "i7-10875H, RAM 16 GB, Capacità hard-disk 1.000 GB, Dimensione SSD 1.000 GB, Windows 10 Home, "
    "2,38 kg",
    "Notebook AI, 16 Pollici, QHD+, Formato immagine 16:10, Frequenza d'aggiornamento 240 Hz, "
    "Processore Intel Core Ultra 9 275HX, RAM 32 GB, Dimensione SSD 1.000 GB, Scheda video NVIDIA "
    "GeForce RTX 5090, Memoria video 24 GB, Free DOS, 2,6 kg",
    "Chromebook, 14 Pollici, HD, Processore MediaTek Kompanio 520, RAM 4 GB, Chrome OS",
    "Notebook multimediale, 15,6 Pollici, Full HD, Scheda video Intel UHD Graphics, Memoria "
    "video Memoria condivisa, Windows 11 Home",
]


@pytest.mark.parametrize("description", DESCRIPTIONS)
def test_rebuild_gives_the_description_back(description):
    assert rebuild(parse_specs(description)) == description


@pytest.mark.parametrize("description", DESCRIPTIONS)
def test_every_item_of_a_real_description_is_understood(description):
    assert "other" not in parse_specs(description)


def test_all_the_items_become_fields():
    assert parse_specs(DESCRIPTIONS[4]) == {
        "category": "Notebook AI",
        "display": {"inches": 16, "resolution": "WUXGA", "aspect_ratio": "16:10", "hz": 144},
        "processor": "AMD Ryzen AI 7 350",
        "ram": {"amount": 32, "unit": "GB"},
        "ssd": {"amount": 1000, "unit": "GB"},
        "graphics": "NVIDIA GeForce RTX 5070 Ti",
        "video_memory": {"amount": 12, "unit": "GB"},
        "os": "Windows 11 Home",
        "weight_kg": 2.1,
    }


def test_the_labelled_items_that_are_not_sizes_or_numbers():
    specs = parse_specs(DESCRIPTIONS[1])
    assert specs["processor"] == "Apple A18 Pro"
    assert specs["ai"] == "Apple Intelligence"
    assert specs["battery_hours"] == 11
    assert specs["weight_kg"] == 1.23
    assert specs["display"] == {"inches": 13, "resolution": "Retina"}


def test_a_hard_disk_and_an_ssd_are_two_fields():
    specs = parse_specs(DESCRIPTIONS[8])
    assert specs["hdd"] == {"amount": 1000, "unit": "GB"}
    assert specs["ssd"] == {"amount": 1000, "unit": "GB"}


def test_video_memory_is_a_size_or_a_kind():
    assert parse_specs(DESCRIPTIONS[4])["video_memory"] == {"amount": 12, "unit": "GB"}
    shared = parse_specs(DESCRIPTIONS[11])
    assert shared["video_memory_kind"] == "Memoria condivisa"
    assert "video_memory" not in shared


@pytest.mark.parametrize(
    "item, kind",
    [
        ("Windows 11 Professional", "os"),
        ("macOS Sequoia", "os"),
        ("Mac OS X", "os"),
        ("Chrome OS", "os"),
        ("Free DOS", "os"),
        ("Linux", "os"),
        ("senza", "os"),
        ("Full HD", "resolution"),
        ("HD Ready", "resolution"),
        ("FHD+", "resolution"),
        ("WQXGA+", "resolution"),
        ("WQUXGA", "resolution"),
        ("Retina", "resolution"),
        ("3K", "resolution"),
        ("2,8K", "resolution"),
        ("Ultra HD", "resolution"),
    ],
)
def test_the_two_unlabelled_items_are_told_apart_by_what_they_look_like(item, kind):
    specs = parse_specs(f"Notebook AI, 14 Pollici, {item}")
    found = specs["os"] if kind == "os" else specs["display"]["resolution"]
    assert found == item
    assert "other" not in specs


def test_resolutions_are_not_operating_systems_nor_the_other_way_round():
    assert not RESOLUTION_RE.match("Windows 11 Home")
    assert not RESOLUTION_RE.match("Free DOS")
    assert not RESOLUTION_RE.match("Mystery")


def test_category_alone():
    assert parse_specs("Notebook business") == {"category": "Notebook business"}


def test_a_description_starting_with_a_labelled_item_has_no_category():
    specs = parse_specs("15,6 Pollici, 2 kg")
    assert "category" not in specs
    assert specs["weight_kg"] == 2


def test_an_item_that_is_not_understood_is_kept_and_shows_up_in_the_rebuild():
    text = "Notebook AI, 14 Pollici, Mystery item, 1,4 kg"
    specs = parse_specs(text)
    assert specs["other"] == ["Mystery item"]
    assert rebuild(specs) != text  # it is put after the known items


def test_an_item_out_of_order_shows_up_in_the_rebuild():
    text = "Notebook AI, 1,4 kg, 14 Pollici"
    assert rebuild(parse_specs(text)) != text


def test_a_float_written_with_a_zero_stays_a_float():
    assert parse_specs("Notebook AI, 14,0 Pollici")["display"]["inches"] == 14.0
    assert isinstance(parse_specs("Notebook AI, 14,0 Pollici")["display"]["inches"], float)


def test_split_items_ignores_empty_items():
    assert split_items("a, , b") == ["a", "b"]


def test_italian_numbers():
    assert it_number("3.692") == 3692
    assert it_number("4,96") == 4.96
    assert it_number("1.299,99") == 1299.99
    assert it_format(3692) == "3.692"
    assert it_format(1299.99, 2) == "1.299,99"
    assert it_format(4.96) == "4,96"


def test_squash_collapses_non_breaking_spaces():
    assert squash("a\xa0 b\n c") == "a b c"


def test_prune_drops_what_the_page_does_not_give():
    doc = {"a": None, "b": [], "c": {"d": None}, "flag": False, "kept": [{"x": 1, "y": None}]}
    assert prune(doc, {"flag"}) == {"kept": [{"x": 1}]}
    assert prune({"flag": True}, {"flag"}) == {"flag": True}
