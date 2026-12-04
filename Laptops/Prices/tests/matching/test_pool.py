"""The Notebookcheck entries the matching compares with (pool.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import json

from src.matching.pool import FIRST_YEAR, load_pool, notebook_of
from .fixtures import library_doc, notebook, write_library


def test_a_library_document_becomes_a_notebook():
    doc = library_doc(notebook(5, "Acer Swift Go 14", "Acer", date="2024-03-01", gpu="Arc"))
    doc.update(reviews=3, rating_percent=80)
    found = notebook_of(doc)
    assert (found.nbc_id, found.name, found.manufacturer, found.year) == (
        5,
        "Acer Swift Go 14",
        "Acer",
        2024,
    )
    assert (found.inches, found.cpu, found.gpu, found.weight_kg, found.reviews) == (
        14.0,
        "Meteor Lake-U Ultra 7 155U",
        "Arc",
        1.5,
        3,
    )


def test_the_pool_keeps_notebooks_listed_from_the_first_year_on(tmp_path):
    path = tmp_path / "library.jsonl"
    write_library(
        path,
        [
            notebook(1, date=f"{FIRST_YEAR}-01-01"),
            notebook(2, date=f"{FIRST_YEAR - 1}-12-31"),  # before any model idealo lists
            notebook(3, category=None),  # no category: a notebook all the same
            notebook(4, category="Gaming"),
            notebook(5, category="Handheld / UMPC"),
            notebook(6, category="Smartphone"),
            notebook(7, category="Tablet"),
            notebook(8, category="Smartwatch"),
        ],
    )
    assert [n.nbc_id for n in load_pool(path)] == [1, 3, 4, 5]
    assert [n.nbc_id for n in load_pool(path, first_year=2020)] == [1, 2, 3, 4, 5]


def test_the_first_year_is_a_parameter(tmp_path):
    path = tmp_path / "library.jsonl"
    path.write_text(
        json.dumps(library_doc(notebook(1, date="2023-05-05"))) + "\n", encoding="utf-8"
    )
    assert not load_pool(path, first_year=2024)


def test_a_screen_no_notebook_has_is_not_a_fact(tmp_path):
    path = tmp_path / "library.jsonl"
    write_library(
        path,
        [
            notebook(1, inches=1.0),  # the page's own typing error ('HP EliteBook 865 G11')
            notebook(2, inches=6.0, category="Gaming"),
            notebook(3, inches=8.0, category="Handheld / UMPC"),  # a handheld is that small
            notebook(4, inches=13.3),
            notebook(5, inches=None),
        ],
    )
    assert [n.inches for n in load_pool(path)] == [None, None, 8.0, 13.3, None]
