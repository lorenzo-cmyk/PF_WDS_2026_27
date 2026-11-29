"""Names as tokens, and what kind of word a token is (names.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.matching.names import (
    is_code,
    is_memory,
    is_platform,
    model_name,
    strip_leading,
    tokens,
)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Lenovo ThinkPad E14 Gen 6 (Intel)", ["lenovo", "thinkpad", "e14", "g6", "intel"]),
        ("Lenovo ThinkPad E14 G6", ["lenovo", "thinkpad", "e14", "g6"]),  # 'Gen 6' is 'G6'
        ("Acer Nitro V 16", ["acer", "nitro", "v16"]),  # a letter and its number
        ("Acer Nitro V16", ["acer", "nitro", "v16"]),
        ("Samsung Galaxy Book 5 360", ["samsung", "galaxy", "book5", "360"]),
        ("Samsung Galaxy Book5 360", ["samsung", "galaxy", "book5", "360"]),
        ("MacBook Pro 14", ["macbook", "pro", "14"]),  # 'pro' keeps a number of two digits apart
        ("Surface Laptop 7 13.8", ["surface", "laptop7", "138"]),  # a decimal is one number
        ("Surface Laptop 7 13,8", ["surface", "laptop7", "138"]),
        ("Apple MacBook Neo 256 GB", ["apple", "macbook", "neo", "256gb"]),
        ("Galaxy Book4 Pro+", ["galaxy", "book4", "pro", "plus"]),
        ("Dell Pro 14 Plus 2-in-1", ["dell", "pro", "14", "plus", "2in1"]),  # not 'plus2'
        ("Lenovo Yoga 7 2 in 1 14", ["lenovo", "yoga7", "2in1", "14"]),
        ("Lenovo Yöga", ["lenovo", "yoga"]),  # accents go
        ("Lenovo Legion 5 Pro 16", ["lenovo", "legion", "pro", "5", "16"]),  # the order of the
        ("Lenovo Legion Pro 5 16", ["lenovo", "legion", "pro", "5", "16"]),  # series: one name
        ("Lenovo IdeaPad Slim 5a 14", ["lenovo", "ideapad", "slim5", "amd", "14"]),  # 'a' is AMD
        ("Lenovo Legion 7a 16AGP11", ["lenovo", "legion7", "amd", "16agp11"]),
        ("Lenovo Legion 5 15AHP10", ["lenovo", "legion5", "15ahp10"]),
        ("Dell 15 DDC15250-7605BLK", ["dell", "15", "dc15250", "7605blk"]),  # the code is DC15250
        ("", []),
    ],
)
def test_tokens(text, expected):
    assert tokens(text) == expected


def test_a_name_without_what_is_sold_with_it_or_its_configuration():
    assert model_name("Acer Aspire 3 + Mouse") == "Acer Aspire 3"
    assert model_name("Lenovo IdeaPad 3 15ITL6, i3-1115G4") == "Lenovo IdeaPad 3 15ITL6"
    assert model_name("Galaxy Book4 Pro+") == "Galaxy Book4 Pro+"  # a plus inside a name stays


def test_strip_leading_removes_only_the_brand_words_that_open_a_name():
    brands = frozenset({"lenovo", "hp"})
    assert strip_leading(["lenovo", "thinkpad", "hp"], brands) == ["thinkpad", "hp"]
    assert strip_leading(["thinkpad"], brands) == ["thinkpad"]
    assert not strip_leading(["hp"], brands)


@pytest.mark.parametrize(
    "word, code",
    [("a3xwhg", True), ("83gw0087ix", True), ("21m3002kge", True), ("g6", False), ("e14", False),
     ("thinkpad", False), ("123456", False), ("16gb", False)],
)  # fmt: skip
def test_is_code(word, code):
    assert is_code(word) is code


@pytest.mark.parametrize(
    "word, platform",
    [("15amn7", True), ("14iml9", True), ("16iph11", True), ("14q8x9", True), ("16gb", False),
     ("e14", False), ("g6", False), ("15", False)],
)  # fmt: skip
def test_is_platform(word, platform):
    assert is_platform(word) is platform


def test_is_memory():
    assert is_memory("512gb") and is_memory("1tb") and is_memory("8mb")
    assert not is_memory("512") and not is_memory("gb")


def test_a_resolution_with_a_plus_is_not_a_model_line():
    assert tokens('Dell Pro 14 Essential 14" Full HD+ Intel') == tokens(
        'Dell Pro 14 Essential 14" Full HD Intel'
    )
    assert "plus" not in tokens("ASUS TUF A16 FHD+ 165Hz")
    assert "plus" in tokens("Dell Pro 16 Plus") and "plus" in tokens("Galaxy Book4 Pro+")
