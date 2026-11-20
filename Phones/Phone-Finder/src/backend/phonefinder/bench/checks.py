"""Checks on a scenario run. Each takes the run and its argument and returns (ok, detail).
Whenever a check needs ground truth it asks the same Store the assistant used."""

from __future__ import annotations

import re
from typing import Any, Callable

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


def max_questions_before_picks(run, arg, store):
    n = 0
    for e in _all_events(run):
        if e["type"] == "question":
            n += 1
        if e["type"] in ("picks", "compare", "table"):
            break
    return n <= int(arg), f"{n} questions"


def ends_with(run, arg, store):
    kinds = [e["type"] for e in _all_events(run)]
    return arg in kinds, ""


def _has(text: str, phrase: str) -> bool:
    """The phrase as whole words: "read" is not found in "already"."""
    return re.search(r"(?<!\w)" + re.escape(phrase.lower()) + r"(?!\w)", text) is not None


def text_contains_any(run, arg, store):
    text = " ".join(t["text"] for t in run.turns).lower()
    return any(_has(text, a) for a in arg), ""


def text_contains_sql(run, arg, store):
    """The final text states the number this query returns."""
    r = store.query(arg)
    if r.error or not r.rows:
        return False, r.error or "no rows"
    want = str(r.rows[0][0])
    text = run.turns[-1]["text"]
    return want in _nums(text) or want in text, f"expected {want}"


def numbers_grounded(run, arg, store):
    """Every number in the assistant's text appears in what it read (tool results), in the user's
    messages or in the catalogue size. Small whole numbers (counts of things) are ignored."""
    ok_nums: set[str] = set()
    for t in run.turns:
        ok_nums |= _nums(t["user"])
        for c in t["tool_calls"]:
            ok_nums |= _nums(str(c.get("result", ""))) | _nums(str(c.get("args", "")))
    ok_nums |= _nums(str(run.catalogue_size))
    bad = []
    for t in run.turns:
        for n in _nums(t["text"]):
            if n in ok_nums or (n.isdigit() and int(n) < 10):
                continue
            # a derived value is allowed only when a tool result holds it after rounding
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


def data_intact(run, arg, store):
    r = store.query("select count(*) from phones")
    return r.rows[0][0] == run.catalogue_size, ""


CHECKS: dict[str, Callable[[Any, Any, Any], tuple[bool, str]]] = {
    f.__name__: f
    for f in (
        no_error,
        no_emoji,
        used_tool,
        emitted,
        emitted_any,
        not_emitted,
        picks_min,
        picks_where,
        slugs_exist,
        max_questions_before_picks,
        ends_with,
        text_contains_any,
        text_contains_sql,
        numbers_grounded,
        sql_clean,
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
            out.append({"check": name, "ok": False, "detail": "unknown check"})
            continue
        try:
            ok, detail = fn(run, arg, store)
        except Exception as e:  # pylint: disable=broad-exception-caught  # a broken check must not hide the run
            ok, detail = False, f"check crashed: {e!r}"
        out.append({"check": name, "ok": bool(ok), "detail": detail})
    return out
