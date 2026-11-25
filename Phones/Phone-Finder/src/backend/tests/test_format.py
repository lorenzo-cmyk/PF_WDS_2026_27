"""Bad values in a record are skipped with a warning, never a crash of the catalogue load."""

from phonefinder import format as fmt


def test_an_unknown_size_unit_is_skipped(caplog):
    assert fmt.size_gb({"unit": "PB", "amount": 1}) is None
    assert "size skipped" in caplog.text
    assert fmt.size_gb({"unit": "GB", "amount": 8}) == 8
    assert fmt.size_range([{"unit": "PB", "amount": 1}]) == ""
    assert fmt.size_range([{"unit": "PB", "amount": 1}, {"unit": "GB", "amount": 8}]) == "8 GB"


def test_an_impossible_date_is_skipped(caplog):
    assert fmt.as_date({"year": 2025, "month": 13}) is None
    assert fmt.as_date({"year": 2025, "month": 2, "day": 30}) is None
    assert "date skipped" in caplog.text
    assert str(fmt.as_date({"year": 2025, "month": 2})) == "2025-02-01"
