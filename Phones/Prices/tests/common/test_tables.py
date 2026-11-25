"""The cells of the CSV tables (common/tables.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

from src.common.tables import cell, memory_cell


def test_a_spreadsheet_does_not_take_a_text_for_a_formula():
    assert cell("=SUM(A1)") == "'=SUM(A1)" and cell("+Acme") == "'+Acme"
    assert cell("-1") == "'-1" and cell("@home") == "'@home" and cell("\tx") == "'\tx"
    assert cell("Acme Phone") == "Acme Phone" and cell("") == ""


def test_the_memory_cell():
    assert memory_cell({"ram_gb": 8, "storage_gb": 1024}) == "8/1024 GB"
    assert memory_cell({"storage_gb": 0.5}) == "512 MB" and memory_cell(None) == ""
    assert memory_cell({"storage_gb": 0.00390625}) == "4 MB"  # GSMArena's '4 MB', not '0.0039 GB'
    assert memory_cell({"ram_gb": 0.5, "storage_gb": 4}) == "512 MB/4 GB"
