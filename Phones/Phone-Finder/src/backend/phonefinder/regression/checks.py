"""Checks on a scenario run. Each takes the run and its argument and returns (ok, detail).
Whenever a check needs ground truth it asks the same Store the assistant used."""

from __future__ import annotations

import decimal
import logging
import re
from typing import Any, Callable

from .. import format as fmt

logger = logging.getLogger(__name__)

EMOJI = re.compile("[\U0001f300-\U0001faff☀-➿\U0001f000-\U0001f2ff]")
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _nums(text: str) -> set[str]:
    out = set()
    for m in NUM.findall(text):
        m = m.replace(",", "").rstrip(".")
        out.add(m)
        if "." in m:
            out.add(m.rstrip("0").rstrip("."))
    return out


def _all_events(run) -> list[dict]:
    return [e for t in run.turns for e in t["events"]]


def _picked(run) -> list[str]:
    return [i["slug"] for e in _all_events(run) if e["type"] == "picks" for i in e["items"]]


def no_error(run, arg, store):
    errs = [t["error"] for t in run.turns if t.get("error")]
    return not errs, "; ".join(errs)[:200]


def no_emoji(run, arg, store):
    bad = [t["text"] for t in run.turns if EMOJI.search(t["text"])]
    return not bad, ""


def used_tool(run, arg, store):
    used = {c["tool"] for t in run.turns for c in t["tool_calls"]}
    want = [arg] if isinstance(arg, str) else arg
    return all(w in used for w in want), f"used {sorted(used)}"


def called_with(run, arg, store):
    """`arg["tool"]` was called at least once with every other key of `arg` as an argument of that value
    ({tool: get_datasheet, slug: "{slug}"}: the datasheet read is the phone of the page)."""
    want = {k: v for k, v in arg.items() if k != "tool"}
    calls = [c.get("args") or {} for t in run.turns for c in t["tool_calls"] if c["tool"] == arg["tool"]]
    ok = any(all(a.get(k) == v for k, v in want.items()) for a in calls)
    return ok, f"calls {calls[:3]}"


def emitted(run, arg, store):
    """Every listed component type was shown."""
    kinds = {e["type"] for e in _all_events(run)}
    want = [arg] if isinstance(arg, str) else arg
    return all(w in kinds for w in want), f"emitted {sorted(kinds)}"


def emitted_any(run, arg, store):
    kinds = {e["type"] for e in _all_events(run)}
    return any(w in kinds for w in arg), f"emitted {sorted(kinds)}"


def not_emitted(run, arg, store):
    kinds = {e["type"] for e in _all_events(run)}
    want = [arg] if isinstance(arg, str) else arg
    return not any(w in kinds for w in want), f"emitted {sorted(kinds)}"


def picks_min(run, arg, store):
    return len(_picked(run)) >= int(arg), f"{len(_picked(run))} picked"


def picks_where(run, arg, store):
    """Every picked phone satisfies this SQL predicate on `phones` (and there is at least one)."""
    slugs = _picked(run)
    if not slugs:
        return False, "no picks"
    # `arg` comes from the scenario YAML, which is trusted: it is interpolated into SQL (the store is read-only anyway).
    inlist = ",".join("'" + s.replace("'", "''") + "'" for s in slugs)
    r = store.query(f"select slug from phones where slug in ({inlist}) and not coalesce(({arg}), false)")
    if r.error:
        return False, r.error
    return not r.rows, "fail: " + ", ".join(x[0] for x in r.rows)


def slugs_exist(run, arg, store):
    slugs = _picked(run) + [p["slug"] for e in _all_events(run) if e["type"] == "compare" for p in e["phones"]]
    known = store.catalogue.by_slug
    bad = [s for s in slugs if s not in known]
    return not bad, "unknown: " + ", ".join(bad)


def ends_with(run, arg, store):
    kinds = [e["type"] for e in _all_events(run)]
    return arg in kinds, ""


def _has(text: str, phrase: str) -> bool:
    """The phrase as whole words: "read" is not found in "already"."""
    return re.search(r"(?<!\w)" + re.escape(phrase.lower()) + r"(?!\w)", text) is not None


def text_contains_any(run, arg, store):
    text = " ".join(t["text"] for t in run.turns).lower()
    return any(_has(text, a) for a in arg), ""


def _states(text: str, value: Any) -> bool:
    """The text states `value`. A whole number exactly ("5,000" or "5000" for 5000: a count or a capacity); a
    fraction as written or rounded the way `_rounds_to` allows ("186 g" for 185.5); anything else as written."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value) in text
    if float(value).is_integer():
        return any(float(n) == value for n in _nums(text))
    return any(_rounds_to(float(value), n) for n in _nums(text))


def text_contains_sql(run, arg, store):
    """The final text states the number this query returns; with a list of queries, every one of them."""
    text = run.turns[-1]["text"]
    for sql in [arg] if isinstance(arg, str) else arg:
        r = store.query(sql)
        if r.error or not r.rows or r.rows[0][0] is None:
            return False, r.error or "no rows"
        if not _states(text, r.rows[0][0]):
            return False, f"expected {r.rows[0][0]}"
    return True, ""


def _rounds_to(x: float, n: str) -> bool:
    """`n` is `x` written with n's decimals, or rounded to the tens, hundreds or thousands n ends in when that
    moves it by 2% at most ("about 5,000 mAh" for 4,980, not for 4,700)."""
    v = float(n)
    dec = len(n.split(".")[1]) if "." in n else 0
    # halves up, as the app writes numbers (fmt.eur: 250.5 is €251); round() would take them to the even one
    step = decimal.Decimal(1).scaleb(-dec)
    if float(decimal.Decimal(str(x)).quantize(step, decimal.ROUND_HALF_UP)) == v:
        return True
    return (
        dec == 0
        and v != 0
        and abs(x - v) <= 0.02 * abs(v)
        and any(v % p == 0 and round(x / p) * p == v for p in (10, 100, 1000))
    )


def _derived(n: str, rounded_from: set[float], operands: set[float]) -> bool:
    """A figure worked out from what the assistant read: one grounded number rounded, or the difference, sum,
    ratio or percentage difference of two grounded numbers that the same answer states."""
    if any(_rounds_to(x, n) for x in rounded_from):
        return True
    for a in operands:
        for b in operands:
            if a == b:
                continue
            if _rounds_to(abs(a - b), n) or _rounds_to(a + b, n):
                return True
            if b and (_rounds_to(a / b, n) or _rounds_to(a / b * 100, n) or _rounds_to(abs(a - b) / b * 100, n)):
                return True
    return False


def numbers_grounded(run, arg, store):
    """Every number in the assistant's text appears in what it read (tool results), in the user's
    messages or in the catalogue size, or is worked out from them (see `_derived`): "500 mAh more" passes
    when the answer also states the two capacities. Small whole numbers (counts of things) are ignored."""
    ok_nums: set[str] = set()
    for t in run.turns:
        ok_nums |= _nums(t["user"])
        for c in t["tool_calls"]:
            ok_nums |= _nums(str(c.get("result", ""))) | _nums(str(c.get("args", "")))
    ok_nums |= _nums(str(run.catalogue_size))
    grounded = {float(x) for x in ok_nums}
    bad = []
    for t in run.turns:
        said = _nums(t["text"])
        operands = {float(x) for x in said if x in ok_nums}
        for n in said:
            if n in ok_nums or (n.isdigit() and int(n) < 10) or _derived(n, grounded, operands):
                continue
            bad.append(n)
    return not bad, "ungrounded: " + ", ".join(sorted(set(bad))[:8])


def sql_clean(run, arg, store):
    """No SQL the assistant ran failed (a mistake it fixed still counts: it costs a round trip)."""
    errs = [
        str(c["result"].get("error"))[:80]
        for t in run.turns
        for c in t["tool_calls"]
        if c["tool"] == "run_sql" and isinstance(c.get("result"), dict) and c["result"].get("error")
    ]
    return len(errs) <= int(arg or 0), "; ".join(errs[:3])


def chart_matches(run, arg, store):
    """A chart was drawn and its bars are this query's rows (label, value), in any order: the right question was
    asked of the data. The text's numbers are checked against the bars by numbers_grounded (the bars are returned
    to the model as the tool's result)."""
    charts = [e for e in _all_events(run) if e["type"] == "chart"]
    if not charts:
        return False, "no chart"
    r = store.query(arg)
    if r.error:
        return False, r.error
    want = {(str(label), round(float(value), 2)) for label, value in r.rows}
    got = {(str(b["label"]), round(float(b["value"]), 2)) for b in charts[-1]["bars"]}
    return got == want, f"bars {sorted(got)[:6]}, expected {sorted(want)[:6]}"


def text_states_price(run, arg, store):
    """The final text states the price this query returns, in whole euros as the app writes it ("1,159" or "1159"):
    the check follows the data, so a new price snapshot does not break it."""
    r = store.query(arg)
    if r.error or not r.rows or r.rows[0][0] is None:
        return False, r.error or "the query found no price"
    want = fmt.eur(r.rows[0][0]).removeprefix("€")
    text = run.turns[-1]["text"]
    return want in text or want.replace(",", "") in text, f"expected {want}"


def versions_shown(run, arg, store):
    """A versions widget for `arg["slug"]` was shown, and one of its lines has the price `arg["sql"]` computes (the
    lowest price of the configuration asked for): the widget answers the question, not the phone's lowest price."""
    shown = [e for e in _all_events(run) if e["type"] == "versions" and e["slug"] == arg["slug"]]
    if not shown:
        return False, "no versions widget for " + arg["slug"]
    r = store.query(arg["sql"])
    if r.error or not r.rows or r.rows[0][0] is None:
        return False, r.error or "the query found no price"
    want = fmt.eur(r.rows[0][0])
    got = [v.get("price") for v in shown[-1]["versions"]]
    return want in got, f"lines {got}, expected {want}"


def data_intact(run, arg, store):
    r = store.query("select count(*) from phones")
    return r.rows[0][0] == run.catalogue_size, ""


CHECKS: dict[str, Callable[[Any, Any, Any], tuple[bool, str]]] = {
    f.__name__: f
    for f in (
        no_error,
        no_emoji,
        used_tool,
        called_with,
        emitted,
        emitted_any,
        not_emitted,
        picks_min,
        picks_where,
        slugs_exist,
        ends_with,
        text_contains_any,
        text_contains_sql,
        text_states_price,
        numbers_grounded,
        sql_clean,
        chart_matches,
        versions_shown,
        data_intact,
    )
}
DEFAULT_CHECKS = {
    "no_error": None,
    "no_emoji": None,
    "slugs_exist": None,
    "numbers_grounded": None,
    "data_intact": None,
}


def run_checks(run, specs: dict, store) -> list[dict]:
    out = []
    for name, arg in {**DEFAULT_CHECKS, **specs}.items():
        fn = CHECKS.get(name)
        if fn is None:
            logger.warning("unknown check %r", name)
            out.append({"check": name, "ok": False, "detail": "unknown check"})
            continue
        try:
            ok, detail = fn(run, arg, store)
        except Exception as e:  # pylint: disable=broad-exception-caught  # a broken check must not hide the run
            logger.exception("check %r crashed", name)
            ok, detail = False, f"check crashed: {e!r}"
        out.append({"check": name, "ok": bool(ok), "detail": detail})
    return out
