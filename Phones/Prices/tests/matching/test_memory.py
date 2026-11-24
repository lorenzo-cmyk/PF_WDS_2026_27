"""Which memory configuration of its phone a product is (memory.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.matching.memory import as_doc, configuration, name_sizes
from tests.matching.fixtures import device, product

GB, TB = 1024, 1024 * 1024


@pytest.mark.parametrize(
    "name,sizes",
    [
        ("Apple iPhone 17 256GB Sage", (None, 256 * GB)),
        ("Xiaomi Poco M8 Pro 8/256GB Silver", (8 * GB, 256 * GB)),
        ("Honor X6B 4GB/128GB Midnight Black", (4 * GB, 128 * GB)),
        ("Samsung Galaxy A27 6GB 128GB Light Pink", (6 * GB, 128 * GB)),
        ("Samsung Galaxy S25 Ultra 1TB Titanium Black", (None, TB)),
        ("Apple iPhone 17 Pro Max 2000GB Silver", (None, 2 * TB)),  # idealo's way of writing 2 TB
        ("Motorola Moto G85 12GB Olive Green", (12 * GB, None)),  # too small to be the storage
        ("Nokia 110 2G (2023) Charcoal", (None, None)),
        ("Samsung Galaxy S25 5G", (None, None)),
        ("Acme 1.5GB", (None, None)),  # not a whole size
        ("Samsung Galaxy S24 Ultra 12/1TB Black", (12 * GB, TB)),  # a RAM with no unit is in GB
        (
            "Nokia G22 4/64GB Grey + 256GB microSD",
            (4 * GB, 64 * GB),
        ),  # what is sold with it is not read
        ("Fairphone 5 8GB 256GB 2TB", (None, None)),  # three sizes: which is the storage?
        ("Samsung Galaxy S23+ 256GB Black", (None, 256 * GB)),  # 'S23+' is a name, not a RAM
    ],
)
def test_the_sizes_a_name_gives(name, sizes):
    assert name_sizes(name) == sizes


PHONE = device(
    memory=frozenset({(8 * GB, 256 * GB), (8 * GB, 512 * GB), (12 * GB, TB), (16 * GB, TB)})
)
G8, G256, G512, T1 = (
    {"amount": 8, "unit": "GB"},
    {"amount": 256, "unit": "GB"},
    {"amount": 512, "unit": "GB"},
    {"amount": 1000, "unit": "GB"},
)


@pytest.mark.parametrize(
    "item,pair",
    [
        (product("Acme Phone 1 256GB Blue", ram=G8, storage=G256), (8 * GB, 256 * GB)),
        (product("Acme Phone 1 512GB Blue"), (8 * GB, 512 * GB)),  # storage alone, one pair has it
        (product("Acme Phone 1 Blue", storage=G512), (8 * GB, 512 * GB)),  # the description's
        (product("Acme Phone 1 12GB 1TB Blue"), (12 * GB, TB)),
        (product("Acme Phone 1 Blue", ram={"amount": 16, "unit": "GB"}, storage=T1), (16 * GB, TB)),
        (product("Acme Phone 1 1TB Blue"), None),  # two pairs with 1 TB: RAM undecided
        (product("Acme Phone 1 6GB 256GB Blue"), None),  # a RAM GSMArena does not list for it
        (product("Acme Phone 1 128GB Blue"), None),  # a storage GSMArena does not list
        (product("Acme Phone 1"), None),  # idealo's listing of the model as a whole
        (product("Acme Phone 1 512GB Blue", storage=G256), None),  # name and description disagree
        (product("Acme Phone 1 16GB 512GB", ram=G8), None),  # ... on the RAM
        (product("Acme Phone 1 12/1TB Blue"), (12 * GB, TB)),
    ],
)
def test_the_configuration_a_product_is(item, pair):
    assert configuration(item, PHONE) == pair


def test_no_configuration_without_gsmarenas_list():
    assert configuration(product("Acme Phone 1 256GB"), device(memory=frozenset())) is None


def test_only_the_datasheets_configurations_are_chosen_from():
    # the listing's pair, which the scoring may use, is not a line of any datasheet
    listing_only = device(memory=frozenset({(8 * GB, 256 * GB)}), has_datasheet=False)
    assert configuration(product("Acme Phone 1 256GB", ram=G8), listing_only) is None


def test_a_configuration_gsmarena_gives_no_ram_for():
    phone = device(memory=frozenset(), configurations=frozenset({(None, 4), (None, 128 * GB)}))
    assert configuration(product("Acme Phone 1 128GB"), phone) == (None, 128 * GB)
    assert configuration(product("Acme Phone 1 8GB 128GB"), phone) == (
        None,
        128 * GB,
    )  # nothing contradicts
    both = device(
        memory=frozenset({(8 * GB, 128 * GB)}),
        configurations=frozenset({(None, 128 * GB), (8 * GB, 128 * GB)}),
    )
    assert configuration(product("Acme Phone 1 8GB 128GB"), both) == (8 * GB, 128 * GB)
    assert configuration(product("Acme Phone 1 128GB"), both) is None  # two with that storage


def test_a_small_storage_the_description_gives_is_not_ram():
    phone = device(memory=frozenset({(2 * GB, 16 * GB)}))
    j5 = product(
        "Acme Phone 1 16GB Gold",
        ram={"amount": 2, "unit": "GB"},
        storage={"amount": 16, "unit": "GB"},
    )
    assert configuration(j5, phone) == (2 * GB, 16 * GB)


def test_the_document_writes_gigabytes():
    assert as_doc((8 * GB, TB)) == {"ram_gb": 8, "storage_gb": 1024}
    assert as_doc((512, 32 * GB)) == {"ram_gb": 0.5, "storage_gb": 32}
    assert as_doc((None, 4)) == {"storage_gb": 0.00390625}
    assert as_doc(None) is None
