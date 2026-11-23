"""The bar chart's builder: bars only from a query's result, checked, formatted as the app writes numbers."""

import pytest

from phonefinder import components as ui


@pytest.mark.parametrize(
    "unit,value,text",
    [
        ("eur", 412.6, "€413"),
        ("mAh", 5123.4, "5,123 mAh"),
        ("g", 187.25, "187.2 g"),
        ("inches", 6.666, '6.67"'),
        ("W", 67.5, "68 W"),
        ("Hz", 120.0, "120 Hz"),
        ("GB", 8.0, "8 GB"),
        ("MP", 50.0, "50 MP"),
        ("percent", 42.04, "42%"),
        ("count", 1234.0, "1,234"),
    ],
)
def test_values_are_written_like_the_rest_of_the_app(unit, value, text):
    assert ui._chart_value(value, unit) == text  # pylint: disable=protected-access


def test_a_chart_of_a_query(store):
    sql = "select brand, avg(price_eur) from phones group by brand order by 2 desc limit 3"
    ev = ui.chart_event(store, " Average price by brand ", sql, "eur", " Lowest price on idealo.it ")
    rows = store.query(sql).rows
    assert (
        ev["type"] == "chart" and ev["title"] == "Average price by brand" and ev["note"] == "Lowest price on idealo.it"
    )
    assert [b["label"] for b in ev["bars"]] == [r[0] for r in rows]
    assert ev["bars"][0]["display"] == "€" + f"{round(rows[0][1]):,}"


@pytest.mark.parametrize(
    "title,sql,message",
    [
        ("", "select 'a', 1 union all select 'b', 2", "needs a title"),
        ("t", "select nope from phones", "query failed"),
        ("t", "select brand from phones limit 3", "two columns"),
        ("t", "select 'a', 1", "2 to 12 bars"),
        ("t", "select slug, battery_mah from phones limit 13", "2 to 12 bars"),
        ("t", "select 'a', 1 union all select 'b', null", "zero or more"),
        ("t", "select 'a', 1 union all select 'b', -3", "zero or more"),
        ("t", "select 'a', 1 union all select 'b', 'x'", "zero or more"),
    ],
)
def test_bad_charts_are_refused_with_a_reason(store, title, sql, message):
    with pytest.raises(ui.UiError, match=message):
        ui.chart_event(store, title, sql, "count")


def test_a_missing_label_reads_not_listed(store):
    ev = ui.chart_event(store, "t", "select null, 1 union all select 'b', 2 order by 2", "count")
    assert [b["label"] for b in ev["bars"]] == ["Not listed", "b"]
