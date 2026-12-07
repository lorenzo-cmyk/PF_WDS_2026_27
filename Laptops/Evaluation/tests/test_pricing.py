import json
from pathlib import Path

import pytest
from src.decision import cli, pricing, report

LIST = {
    "models": {
        "opencode@m": {
            "input": 1.0, "output": 4.0, "cache_read": 0.1, "cache_write": 2.0,
            "tiers": [{"over": 1000, "input": 3.0, "output": 12.0, "cache_read": 0.3, "cache_write": 6.0}],
            "peak": {"days": [0, 1, 2, 3, 4], "hours": [[1, 4], [6, 10]],
                     "input": 2.0, "output": 8.0, "cache_read": 0.2, "cache_write": None},
        },
        "opencode@free": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0},
        "opencode@plain": {"input": 1.0, "output": 2.0, "cache_read": 0.5, "cache_write": None},
    }
}  # fmt: skip
PRICES = pricing.Pricing(LIST)
MONDAY_NIGHT, MONDAY_NOON, SATURDAY_NIGHT = "2026-12-07T02:00:00Z", "2026-12-07T12:00:00Z", "2026-12-05T02:00:00Z"


def test_a_request_costs_its_uncached_cached_written_and_output_tokens():
    use = {"input_tokens": 600, "cache_read_tokens": 300, "cache_write_tokens": 100, "output_tokens": 50}
    # 200 uncached at 1, 300 read at 0.1, 100 written at 2, 50 out at 4: per million tokens
    assert PRICES.request_cost("opencode@m", use, MONDAY_NOON) == pytest.approx((200 + 30 + 200 + 200) / 1e6)
    assert PRICES.request_cost("opencode@free", use) == 0
    assert PRICES.request_cost("opencode@nowhere", use) is None
    assert PRICES.request_cost("opencode@plain", {"input_tokens": 10, "cache_write_tokens": 10}) == pytest.approx(10e-6)


def test_a_tier_prices_a_request_over_its_threshold():
    use = {"input_tokens": 2000, "output_tokens": 100}
    assert PRICES.request_cost("opencode@m", use, MONDAY_NOON) == pytest.approx((2000 * 3 + 100 * 12) / 1e6)


def test_the_peak_prices_the_weekday_hours_of_its_rule():
    use = {"input_tokens": 500, "output_tokens": 100}
    off, peak = (500 + 400) / 1e6, (500 * 2 + 100 * 8) / 1e6
    assert PRICES.request_cost("opencode@m", use, MONDAY_NOON) == pytest.approx(off)
    assert PRICES.request_cost("opencode@m", use, MONDAY_NIGHT) == pytest.approx(peak)
    assert PRICES.request_cost("opencode@m", use, SATURDAY_NIGHT) == pytest.approx(off)  # not a weekday
    assert PRICES.request_cost("opencode@m", use, "2026-12-07T04:00:00Z") == pytest.approx(off)  # to is exclusive
    assert PRICES.request_cost("opencode@m", use, None) == pytest.approx(off)


def test_a_dialogue_costs_its_requests_else_its_totals():
    sent = lambda when, **u: {"kind": "response", "usage": u, "request_timestamp": when}  # noqa: E731
    r = {
        "arm": "assistant:opencode@m", "interface_usage": {"input_tokens": 1000, "output_tokens": 200},
        "messages": {"interface": [{"kind": "request"}, sent(MONDAY_NOON, input_tokens=500, output_tokens=100),
                                   sent(MONDAY_NIGHT, input_tokens=500, output_tokens=100)]},
    }  # fmt: skip
    assert PRICES.cost(r) == pytest.approx((500 + 400 + 500 * 2 + 100 * 8) / 1e6)
    del r["messages"]
    assert PRICES.cost(r) == pytest.approx((1000 + 800) / 1e6)  # the totals, as one request
    assert PRICES.cost({**r, "arm": "bare:opencode@nowhere"}) is None
    assert PRICES.cost({**r, "interface_usage": {}}) is None  # no usage: failed


def test_the_verbosity_table_has_the_list_price_where_the_model_is_listed():
    mine = {"arm": "bare:opencode@plain", "interface_usage": {"input_tokens": 1000, "output_tokens": 500}, "turns": []}
    other = {**mine, "arm": "bare:opencode@nowhere"}
    rows = {r[0]: r for r in report.verbosity_rows([mine, mine, other], PRICES)}
    assert rows["bare:opencode@plain"][-2:] == ["0.0020", "0.00"]  # 1000 x 1 + 500 x 2 = 2000 per million, twice
    assert rows["bare:opencode@nowhere"][-2:] == ["-", "-"]
    assert report.verbosity_rows([mine])[0][-2:] == ["-", "-"]  # no list


def test_the_lists_of_the_two_halves_are_as_documented():
    data = json.loads((Path(__file__).resolve().parents[1] / "pricing.json").read_text(encoding="utf-8"))
    assert data["source"].startswith("https://") and data["retrieved"]
    for key, entry in data["models"].items():
        assert key.startswith("opencode@") and {"input", "output", "cache_read", "cache_write"} <= set(entry), key
    assert cli.ROOT / "pricing.json" == Path(__file__).resolve().parents[1] / "pricing.json"
