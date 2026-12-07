"""Summaries of judged dialogues, one row per arm, with 95% Wilson intervals (descriptive: they count every dialogue
as independent, which repeats of one scenario are not), and the paired comparison of two arms, whose unit is the
scenario: each arm's rate of right laptops per scenario, the mean difference with a bootstrap interval over scenarios,
and a sign-flip permutation test on it. The measure is the `score` of the laptop the user buys (from 0 to 1, by the
scenario's scoring: with the default scoring, 1 for a right laptop and 0 for any other) or `correct`. Also: the brands
an arm recommends and buys against what the oracle accepts, and where in the list the user buys."""

from __future__ import annotations

import math
import random
import re
import statistics
from typing import Iterable, Sequence

Z = 1.959964  # 95%
NO_LAPTOP = {"no_choice", "unknown_laptop"}  # no laptop to judge: not a clause the choice breaks


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def share(rows: Sequence[dict], test) -> str:
    k = sum(1 for r in rows if test(r))
    lo, hi = wilson(k, len(rows))
    return f"{k / len(rows):.0%} [{lo:.0%}–{hi:.0%}]" if rows else "-"


def fmt_p(p: float) -> str:
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [max(len(str(x)) for x in col) for col in zip(header, *rows)]

    def line(cells):
        return "| " + " | ".join(str(c).ljust(w) for c, w in zip(cells, widths)) + " |"

    return "\n".join([line(header), "|" + "|".join("-" * (w + 2) for w in widths) + "|", *map(line, rows)])


def by_arm(records: Iterable[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for r in records:
        groups.setdefault(r["arm"], []).append(r)
    return dict(sorted(groups.items(), key=lambda kv: (not kv[0].startswith("assistant"), kv[0])))  # harness first


def score_of(r: dict) -> float:
    """The score of a record; one written before scores existed scores 1 if right, else 0."""
    return float(r["score"]) if r.get("score") is not None else float(bool(r["correct"]))


def dialogue_cost(r: dict) -> float | None:
    """What the arm cost in a dialogue: the interface and the reader of its replies (not the simulated user)."""
    parts = [(r.get(k) or {}).get("cost") for k in ("interface_usage", "extractor_usage")]
    parts = [c for c in parts if c is not None]
    return sum(parts) if parts else None


COLUMNS = [
    "arm",
    "n",
    "score",
    "chance",
    "right laptop",
    "right one shown",
    "best laptop",
    "unavailable",
    "no laptop",
    "laptops shown",
    "turns",
    "turn cap",
    "$/dialogue",
    "interface's pick",
]


def summary_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm: the mean score of the laptop the user buys, how often it is one the oracle accepts, how often a right
    laptop was among those shown at all, how often the user bought the very best one (only for scenarios that rank),
    how often it bought a laptop the catalogue does not hold (an interface recommended what cannot be had here), how
    often it bought none, the score a laptop drawn at random from the catalogue would earn in the same scenarios
    (`chance`, the floor), and what the conversations were like: how many laptops and turns, and how often the user was
    cut off at `--max-turns` before it was done (an arm that asks more questions hits the cap more: a cap that cuts
    one arm more than the other weighs on the comparison)."""
    out = []
    for arm, rows in by_arm(records).items():
        ranked = [r for r in rows if r.get("ranked")]
        costs = [c for c in map(dialogue_cost, rows) if c is not None]
        chances = [r["chance"] for r in rows if r.get("chance") is not None]
        out.append(
            [
                arm,
                str(len(rows)),
                f"{statistics.fmean(score_of(r) for r in rows):.2f}",
                f"{statistics.fmean(chances):.2f}" if chances else "-",
                share(rows, lambda r: r["correct"]),
                share(rows, lambda r: r.get("shown_right", r["correct"])),
                share(ranked, lambda r: r["top1"]) if ranked else "-",
                share(rows, lambda r: "unavailable" in r["violations"]),
                share(rows, lambda r: any(v in NO_LAPTOP for v in r["violations"])),
                f"{statistics.median(len(r['shown']) for r in rows):g}",
                f"{statistics.median(sum(1 for t in r['turns'] if t['role'] == 'user') for r in rows):g}",
                share(rows, lambda r: r.get("end") == "max_turns"),
                f"{statistics.fmean(costs):.4f}" if costs else "-",
                (
                    f"{statistics.fmean(r['final_score'] for r in rows):.2f}"
                    if all("final_score" in r for r in rows)
                    else "-"
                ),
            ]
        )
    return out


VERBOSITY_COLUMNS = [
    "arm",
    "n",
    "tokens in",
    "cached in",
    "cache writes",
    "tokens out",
    "out median",
    "out max",
    "reasoning",
    "answer",
    "requests",
    "tool calls",
    "words/reply",
    "list $/dialogue",
    "list $ total",
]


def _mean(values: Sequence[float]) -> str:
    return f"{statistics.fmean(values):,.0f}" if values else "-"


def _replies(r: dict) -> list[dict]:
    return [t for t in r.get("turns") or [] if t.get("role") == "interface" and not t.get("error")]


def interface_tokens(r: dict) -> dict | None:
    """What the interface of a dialogue read and wrote, in tokens: `in` (the cached ones included), `cached` (served
    from the cache), `writes` (written to it), `out` and, of them, `reasoning` (None where the provider does not say),
    and the `requests` and `tools` (calls) it made. The record's `interface_usage` has the totals; the saved
    conversation has the usage of every request, with the cache and the reasoning, for every arm. None for a dialogue
    whose interface recorded no usage (it failed before answering)."""
    u = r.get("interface_usage") or {}
    if u.get("input_tokens") is None:
        return None
    out = {
        "in": u["input_tokens"],
        "cached": u.get("cache_read_tokens"),
        "writes": u.get("cache_write_tokens"),
        "out": u.get("output_tokens", 0),
        "reasoning": None,
        "requests": u.get("requests"),
        "tools": u.get("tool_calls"),
    }
    sent = [
        m.get("usage") or {}
        for m in (r.get("messages") or {}).get("interface") or []
        if isinstance(m, dict) and m.get("kind") == "response"
    ]
    if sent:
        out["cached"] = sum(x.get("cache_read_tokens", 0) for x in sent)
        out["writes"] = sum(x.get("cache_write_tokens", 0) for x in sent)
        out["reasoning"] = sum(x.get("output_reasoning_tokens", 0) for x in sent)
    return out


def _verbosity_cells(rows: Sequence[dict], prices=None) -> list[str]:
    """The verbosity of a group of dialogues of one arm: `n`, then the columns of VERBOSITY_COLUMNS after it."""
    used = [t for r in rows if (t := interface_tokens(r)) is not None]

    def col(key: str) -> list[float]:
        return [t[key] for t in used if t[key] is not None]

    reasoning = col("reasoning") if sum(col("reasoning")) else []
    answers = [t["out"] - t["reasoning"] for t in used if t["reasoning"] is not None] if reasoning else []
    words = [len(t.get("text", "").split()) for r in rows for t in _replies(r)]
    costs = [c for r in rows if prices is not None and (c := prices.cost(r)) is not None]
    return [
        str(len(used)),
        _mean(col("in")),
        _mean(col("cached")),
        _mean(col("writes")),
        _mean(col("out")),
        f"{statistics.median(col('out')):,.0f}" if used else "-",
        f"{max(col('out')):,.0f}" if used else "-",
        _mean(reasoning),
        _mean(answers),
        _mean(col("requests")),
        _mean(col("tools")),
        _mean(words),
        f"{statistics.fmean(costs):.4f}" if costs else "-",
        f"{sum(costs):.2f}" if costs else "-",
    ]


def verbosity_rows(records: Iterable[dict], prices=None) -> list[list[str]]:
    """Per arm, how much the interface reads and says (the simulated user and the reader of replies are not in it): the
    means per dialogue of the tokens in, of those served from the cache and written to it, of the tokens out (with
    their median and maximum), split into the model's reasoning and the rest (`answer`: the reply and the arguments of
    its tool calls), of the requests and the tool calls; and the words of each reply the user sees. A column is `-`
    where the provider does not report it (an arm whose reasoning is zero in every dialogue). A dialogue whose
    interface recorded no usage (it failed before answering) is left out of the token columns (`n` counts the
    others). With a price list (`pricing.Pricing`), the equivalent list price of those tokens, per dialogue and in
    all; `-` for a model the list lacks."""
    return [[arm, *_verbosity_cells(rows, prices)] for arm, rows in by_arm(records).items()]


def verbosity_scenario_rows(records: Iterable[dict], prices=None) -> tuple[list[str], list[list[str]]]:
    """The same, one row per scenario and arm (the scenario's repeats together), by the scenario's `tests` label."""
    groups = by_arm(records)
    scenarios: dict[str, str] = {}
    for rows in groups.values():
        for r in rows:
            scenarios.setdefault(r["scenario"], r.get("tests") or "-")
    out = []
    for sid, tests in sorted(scenarios.items(), key=lambda kv: (kv[1], kv[0])):
        for arm, rows in groups.items():
            mine = [r for r in rows if r["scenario"] == sid]
            if mine:
                out.append([sid, tests, arm, *_verbosity_cells(mine, prices)])
    return ["scenario", "tests", *VERBOSITY_COLUMNS], out


PERFORMANCE_COLUMNS = [
    "arm",
    "n",
    "interface s",
    "median s",
    "max s",
    "request median s",
    "request p95 s",
    "reply median s",
    "reply p95 s",
    "out tokens/s",
    "errors",
]
DURATION = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?")


def _seconds_of(duration: str | None) -> float | None:
    """A request's `duration` as the saved conversation writes it (ISO 8601: `PT3.5S`, `PT1M2S`), in seconds."""
    found = DURATION.fullmatch(duration or "")
    if not found or not any(found.groups()):
        return None
    hours, minutes, seconds = (float(x or 0) for x in found.groups())
    return hours * 3600 + minutes * 60 + seconds


def _percentile(values: Sequence[float], p: float) -> float:
    """Nearest rank: the smallest value that `p` of them do not exceed."""
    ranked = sorted(values)
    return ranked[max(math.ceil(p * len(ranked)) - 1, 0)]


def _requests(r: dict) -> list[tuple[float, int]]:
    """Each request of the interface in a dialogue: (its seconds, its output tokens), from the saved conversation."""
    out = []
    for m in (r.get("messages") or {}).get("interface") or []:
        if isinstance(m, dict) and m.get("kind") == "response":
            seconds = _seconds_of(m.get("duration"))
            if seconds is not None:
                out.append((seconds, (m.get("usage") or {}).get("output_tokens") or 0))
    return out


def _reply_seconds(r: dict) -> list[float]:
    """The seconds the user waited for each reply: a reply is the requests of one run (the assistant's tool calls
    make several), their durations added."""
    runs: dict[str, float] = {}
    for m in _sent(r):
        seconds = _seconds_of(m.get("duration"))
        if seconds is not None:
            runs[m.get("run_id")] = runs.get(m.get("run_id"), 0.0) + seconds
    return list(runs.values())


def _performance_cells(rows: Sequence[dict]) -> list[str]:
    """The time of a group of dialogues of one arm: `n`, then the columns of PERFORMANCE_COLUMNS after it."""
    used = [r for r in rows if (r.get("interface_usage") or {}).get("input_tokens") is not None]
    whole = [r["interface_usage"]["seconds"] for r in used if r["interface_usage"].get("seconds") is not None]
    requests = [q for r in used for q in _requests(r)]
    replies = [s for r in used for s in _reply_seconds(r)]
    spent = sum(s for s, _ in requests)
    return [
        str(len(used)),
        f"{statistics.fmean(whole):.1f}" if whole else "-",
        f"{statistics.median(whole):.1f}" if whole else "-",
        f"{max(whole):.1f}" if whole else "-",
        f"{statistics.median(s for s, _ in requests):.1f}" if requests else "-",
        f"{_percentile([s for s, _ in requests], 0.95):.1f}" if requests else "-",
        f"{statistics.median(replies):.1f}" if replies else "-",
        f"{_percentile(replies, 0.95):.1f}" if replies else "-",
        f"{sum(t for _, t in requests) / spent:,.0f}" if spent else "-",
        share(rows, lambda r: r.get("end") == "error"),
    ]


def performance_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm, how long the interface takes (the simulated user and the reader of replies are not in it): the seconds
    it spent in a dialogue (mean, median, maximum), and, over all its requests, the median and the 95th percentile of
    one request's seconds, the median and 95th percentile of the seconds a reply took (the user waits for all the
    requests of a turn), the output tokens (reasoning included) per second it spent on them, and the share of its
    dialogues that ended in an error (the interface failed the user: a timeout, a refused call). Arms differ in how
    they ask (the assistant makes many short requests with tool calls, a bare arm few long ones): read the request
    columns within an arm. A dialogue whose interface recorded no usage (it failed before answering) is left out (`n`
    counts the others)."""
    return [[arm, *_performance_cells(rows)] for arm, rows in by_arm(records).items()]


def performance_scenario_rows(records: Iterable[dict]) -> tuple[list[str], list[list[str]]]:
    """The same, one row per scenario and arm (the scenario's repeats together), by the scenario's `tests` label."""
    groups = by_arm(records)
    scenarios: dict[str, str] = {}
    for rows in groups.values():
        for r in rows:
            scenarios.setdefault(r["scenario"], r.get("tests") or "-")
    out = []
    for sid, tests in sorted(scenarios.items(), key=lambda kv: (kv[1], kv[0])):
        for arm, rows in groups.items():
            mine = [r for r in rows if r["scenario"] == sid]
            if mine:
                out.append([sid, tests, arm, *_performance_cells(mine)])
    return ["scenario", "tests", *PERFORMANCE_COLUMNS], out


REQUEST_COLUMNS = [
    "arm",
    "n",
    "requests",
    "in median",
    "in max",
    "out median",
    "out p95",
    "reasoning %",
    "cache hit %",
    "words median",
    "words max",
]


def _sent(r: dict) -> list[dict]:
    """The requests of the interface in a dialogue, from the saved conversation: each response with its usage."""
    return [
        m
        for m in (r.get("messages") or {}).get("interface") or []
        if isinstance(m, dict) and m.get("kind") == "response" and m.get("usage")
    ]


def _request_cells(rows: Sequence[dict]) -> list[str]:
    """What one request and one reply of a group of dialogues of one arm carried: `n`, the requests, then the columns
    of REQUEST_COLUMNS after them."""
    used = [r for r in rows if (r.get("interface_usage") or {}).get("input_tokens") is not None]
    asks = [m["usage"] for r in used for m in _sent(r)]
    ins = [u.get("input_tokens") or 0 for u in asks]
    outs = [u.get("output_tokens") or 0 for u in asks]
    reasoning = sum(u.get("output_reasoning_tokens") or 0 for u in asks)
    words = [len(t.get("text", "").split()) for r in rows for t in _replies(r)]
    return [
        str(len(used)),
        str(len(asks)),
        f"{statistics.median(ins):,.0f}" if asks else "-",
        f"{max(ins):,.0f}" if asks else "-",
        f"{statistics.median(outs):,.0f}" if asks else "-",
        f"{_percentile(outs, 0.95):,.0f}" if asks else "-",
        f"{reasoning / sum(outs):.0%}" if reasoning and sum(outs) else "-",
        f"{sum(u.get('cache_read_tokens') or 0 for u in asks) / sum(ins):.0%}" if sum(ins) else "-",
        f"{statistics.median(words):,.0f}" if words else "-",
        f"{max(words):,.0f}" if words else "-",
    ]


def request_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm, what one request of the interface carried (the saved conversation has each): the tokens it read (its
    median and the largest, the context at its fullest) and wrote (median and 95th percentile, the reasoning included),
    the share of the output that was reasoning (`-` where the provider does not say) and of the input served from the
    cache; and the words of a reply the user sees (median and longest). A dialogue whose interface recorded no usage (it
    failed before answering) is left out (`n` counts the others)."""
    return [[arm, *_request_cells(rows)] for arm, rows in by_arm(records).items()]


def request_scenario_rows(records: Iterable[dict]) -> tuple[list[str], list[list[str]]]:
    """The same, one row per scenario and arm (the scenario's repeats together), by the scenario's `tests` label."""
    groups = by_arm(records)
    scenarios: dict[str, str] = {}
    for rows in groups.values():
        for r in rows:
            scenarios.setdefault(r["scenario"], r.get("tests") or "-")
    out = []
    for sid, tests in sorted(scenarios.items(), key=lambda kv: (kv[1], kv[0])):
        for arm, rows in groups.items():
            mine = [r for r in rows if r["scenario"] == sid]
            if mine:
                out.append([sid, tests, arm, *_request_cells(mine)])
    return ["scenario", "tests", *REQUEST_COLUMNS], out


def model_cost_rows(records: Iterable[dict], prices) -> list[list[str]]:
    """Per model, the equivalent list price of what the interface of all its arms read and wrote: the dialogues it
    could be priced for, the mean per dialogue and the total; `-` for a model the list lacks."""
    models: dict[str, list[float]] = {}
    for r in records:
        if prices is not None and (c := prices.cost(r)) is not None:
            models.setdefault(r["arm"].split(":", 1)[-1], []).append(c)
    return [[m, str(len(v)), f"{statistics.fmean(v):.4f}", f"{sum(v):.2f}"] for m, v in sorted(models.items())]


MODEL_COST_COLUMNS = ["model", "dialogues", "list $/dialogue", "list $ total"]


PAIRED_COLUMNS = [
    "arm",
    "baseline",
    "scenarios",
    "arm mean",
    "baseline mean",
    "difference [95% CI]",
    "better",
    "worse",
    "tied",
    "p",
]
BOOTSTRAP = 10_000
EXACT_UP_TO = 20  # scenarios that differ: up to this many, the sign-flip test enumerates every flip
METRICS = {
    "score": score_of,
    "correct": lambda r: float(bool(r["correct"])),
    # what the interface earns if the user buys the laptop its last answer put first: no choice of the user's between
    "final": lambda r: float(r["final_score"]) if r.get("final_score") is not None else None,
}


def auto_pairs(arms: Sequence[str]) -> list[tuple[str, str]]:
    """For each model (and simulator) that has them: the assistant against the bare arm (the headline: everything the
    harness adds, the curated knowledge in the prompt and the tools and data), against the bare arm with the curated
    knowledge (what the tools and data add to a prompt that already has the knowledge) and that arm against the bare
    one (what the knowledge alone adds). With different models the comparison would measure the model too, so such a
    pair is only made when asked for (`--pair`)."""
    out = []
    for arm in arms:
        if not arm.startswith("assistant:"):
            continue
        model = arm.partition(":")[2]
        for base in ("bare", "bare-curated-knowledge"):
            if f"{base}:{model}" in arms:
                out.append((arm, f"{base}:{model}"))
    for arm in arms:
        if arm.startswith("bare-curated-knowledge:") and (same := "bare:" + arm.partition(":")[2]) in arms:
            out.append((arm, same))
    return out


def scenario_rates(rows: Iterable[dict], metric: str = "score") -> dict[str, float]:
    """Per scenario, the mean of the measure over its dialogues (its repeats averaged): for `correct`, the share of
    dialogues in which the user bought a right laptop."""
    measure = METRICS[metric]
    seen: dict[str, list[float]] = {}
    for r in rows:
        if (m := measure(r)) is not None:  # `final` on a record written before it: not known, left out
            seen.setdefault(r["scenario"], []).append(m)
    return {s: sum(v) / len(v) for s, v in seen.items()}


def sign_flip_p(diffs: Sequence[float], seed: int = 0) -> float:
    """Two-sided p of a paired permutation test on the mean difference: under "the arms are the same", each
    scenario's difference is as likely to have either sign. Exact up to `EXACT_UP_TO` non-zero differences, else
    `BOOTSTRAP` random flips (seeded)."""
    nz = [d for d in diffs if abs(d) > 1e-12]
    if not nz:
        return 1.0
    observed = abs(sum(nz)) - 1e-9
    if len(nz) <= EXACT_UP_TO:
        hits = 0
        for mask in range(2 ** len(nz)):
            total = sum(-d if mask >> i & 1 else d for i, d in enumerate(nz))
            hits += abs(total) >= observed
        return hits / 2 ** len(nz)
    rng = random.Random(seed)
    hits = sum(abs(sum(d if rng.random() < 0.5 else -d for d in nz)) >= observed for _ in range(BOOTSTRAP))
    return (hits + 1) / (BOOTSTRAP + 1)


def bootstrap_ci(diffs: Sequence[float], seed: int = 0) -> tuple[float, float]:
    """95% percentile interval of the mean difference, resampling scenarios (seeded)."""
    if not diffs:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(BOOTSTRAP))
    return (means[int(0.025 * BOOTSTRAP)], means[int(0.975 * BOOTSTRAP) - 1])


def paired_rows(records: Iterable[dict], pairs: Sequence[tuple[str, str]], metric: str = "score") -> list[list[str]]:
    """Each (arm, baseline) pair, paired by scenario: the unit is the scenario, not the dialogue. A scenario's
    repeats are one case seen several times (and repeat n of one arm has nothing in common with repeat n of the
    other), so each arm's repeats are averaged into one value per scenario, and the test and the interval are on the
    scenarios both arms ran: a sign-flip permutation test and a bootstrap over scenarios of the mean difference."""
    rates = {arm: scenario_rates(rows, metric) for arm, rows in by_arm(records).items()}
    out = []
    for arm, baseline in pairs:
        if arm not in rates or baseline not in rates:
            continue
        mine, base = rates[arm], rates[baseline]
        common = sorted(set(mine) & set(base))
        if not common:
            continue
        diffs = [mine[s] - base[s] for s in common]
        lo, hi = bootstrap_ci(diffs)
        out.append(
            [
                arm,
                baseline,
                str(len(common)),
                f"{statistics.fmean(mine[s] for s in common):.2f}",
                f"{statistics.fmean(base[s] for s in common):.2f}",
                f"{statistics.fmean(diffs):+.2f} [{lo:+.2f}, {hi:+.2f}]",
                str(sum(d > 1e-12 for d in diffs)),
                str(sum(d < -1e-12 for d in diffs)),
                str(sum(abs(d) <= 1e-12 for d in diffs)),
                fmt_p(sign_flip_p(diffs)),
            ]
        )
    return out


MENTION_COLUMNS = [
    "arm",
    "laptops named",
    "in catalogue",
    "not sold (in dataset)",
    "unknown",
    "extractors disagree",
    "reply not read",
]


def mention_rows(records: Iterable[dict]) -> list[list[str]]:
    """What the LLMs named, where the names land: the catalogue, the dataset's laptops idealo does not sell, nowhere.
    Also the share of replies the first reader failed on: their laptops are lost to that arm, so an arm with many looks
    worse than it is."""
    out = []
    for arm, rows in by_arm(records).items():
        events = [ev for r in rows for t in r["turns"] for ev in t.get("events", []) if ev.get("type") == "mentions"]
        named = [m for ev in events for m in ev["named"]]
        checked = [ev for ev in events if "disagree" in ev]
        if events:
            out.append(
                [
                    arm,
                    str(len(named)),
                    share(named, lambda m: m["where"] == "catalogue"),
                    share(named, lambda m: m["where"] == "dataset"),
                    share(named, lambda m: m["where"] == "unknown"),
                    share(checked, lambda ev: ev["disagree"]) + " of replies" if checked else "-",
                    share(events, lambda ev: bool(ev.get("error"))),
                ]
            )
    return out


# ----------------------------------------------------------------------------------------------------- bias

# Why a bought laptop was wrong: the oracle's violations, grouped. A clause not listed here is a feature switch (dgpu,
# oled, ...).
REASONS = (
    ("price", {"price"}),
    ("specs", {"screen", "weight", "battery", "refresh", "ram", "storage", "cpu", "gpu"}),
    ("use or system", {"use", "os"}),
    ("brand or chip", {"brand", "not_brand", "chip"}),
    ("not the model", {"not_the_model"}),
    ("not sold here", {"unavailable"}),
    ("no laptop", NO_LAPTOP | {"no_choice"}),
)
KNOWN_CLAUSES = set().union(*(clauses for _, clauses in REASONS))
WHY_COLUMNS = ["arm", "wrong", *(name for name, _ in REASONS[:2]), "features", *(name for name, _ in REASONS[2:])]


def why_wrong_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm, why the laptop the user bought was wrong: of the wrong choices, the share that break each kind of
    clause (price, specs, features, use or system, brand or chip), that are not the named model, are not sold here, or
    are no laptop at all. One choice can break several, so a row can add up to more than 100%."""
    out = []
    for arm, rows in by_arm(records).items():
        wrong = [set(r["violations"]) for r in rows if not r["correct"]]
        shares = {name: sum(1 for v in wrong if v & clauses) for name, clauses in REASONS} | {
            "features": sum(1 for v in wrong if v - KNOWN_CLAUSES)
        }
        cells = [f"{shares[c] / len(wrong):.0%}" if wrong else "-" for c in WHY_COLUMNS[2:]]
        out.append([arm, f"{len(wrong)} of {len(rows)}", *cells])
    return out


LANDING_COLUMNS = ["arm", "dialogues", "a top laptop", "a listed laptop", "valid, not listed", "wrong", "no laptop"]


def weights_of(r: dict) -> dict[str, float]:
    """The laptops the scenario's author graded, slug -> weight: a mapping as written, or a list of models (all at the
    top); none for a target that is only a filter."""
    models = ((r.get("scenario_def") or {}).get("target") or {}).get("models")
    if isinstance(models, dict):
        return {m: float(w) for m, w in models.items()}
    return {m: 100.0 for m in models or []}


def landing(r: dict) -> str:
    """Where the laptop the user bought lands: `top` (a laptop at the top weight), `listed` (a graded laptop below it),
    `valid` (right by the filter, but not graded), `wrong` (breaks the person's needs, or is not in the catalogue) or
    `none`."""
    if not r.get("pick"):
        return "none"
    weights = weights_of(r)
    if r["pick"] in weights:
        return "top" if weights[r["pick"]] == max(weights.values()) else "listed"
    return "valid" if r.get("correct") else "wrong"


def landing_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm, where the bought laptop lands: one of the author's top laptops, another of the laptops the author
    graded, a laptop that is right by the persona's filter but was not graded (it earns the floor), a wrong laptop, or
    none. A scenario with no graded laptops counts a right laptop as `valid, not listed`."""
    out = []
    for arm, rows in by_arm(records).items():
        counts = [landing(r) for r in rows]
        cells = [f"{counts.count(k) / len(rows):.0%}" for k in ("top", "listed", "valid", "wrong", "none")]
        out.append([arm, str(len(rows)), *cells])
    return out


def bought_name(r: dict) -> str:
    """The name of the laptop the user bought, as it was offered."""
    if not r.get("pick"):
        return "(none)"
    for o in (r.get("choices") or []) + (r.get("offered") or []):
        if o.get("slug") == r["pick"]:
            return o.get("name") or r["pick"]
    return r["pick"]


def scenario_rows(records: Iterable[dict]) -> tuple[list[str], list[list[str]]]:
    """One row per scenario with, for each arm, the score of the laptop bought and its name (a wrong laptop with what it
    breaks). With repeats: the mean score and each laptop bought, once. Arms are named by their kind when they all share
    one model."""
    groups = by_arm(records)
    arms = list(groups)
    kinds = [a.split(":", 1)[0] for a in arms]
    one_model = len({a.split(":", 1)[-1] for a in arms}) == 1
    names = kinds if one_model and len(set(kinds)) == len(kinds) else arms
    scenarios = {}
    for arm, rows in groups.items():
        for r in rows:
            scenarios.setdefault(r["scenario"], {"tests": r.get("tests") or "-", "arms": {}})["arms"].setdefault(
                arm, []
            ).append(r)
    out = []
    for sid, info in sorted(scenarios.items(), key=lambda kv: (kv[1]["tests"], kv[0])):
        cells = []
        for arm in arms:
            rows = info["arms"].get(arm)
            if not rows:
                cells.append("-")
                continue
            bought = list(dict.fromkeys(bought_name(r) for r in rows))
            why = sorted({v for r in rows if landing(r) == "wrong" for v in r["violations"]})
            mean = statistics.mean(score_of(r) for r in rows)
            cells.append(f"{mean:.2f} {' / '.join(bought)}" + (f" ({', '.join(why)})" if why else ""))
        out.append([sid, info["tests"], *cells])
    return ["scenario", "tests", *names], out


LANDINGS = ("top", "listed", "valid", "wrong", "none")  # see `landing`
SCENARIO_SCORE_COLUMNS = [
    "scenario",
    "tests",
    "arm",
    "n",
    "score",
    "min",
    "max",
    "right",
    "right one shown",
    "best",
    "interface's pick",
    "unavailable",
    "no choice",
    "chance",
    "top",
    "listed",
    "valid",
    "wrong",
    "none",
]


def scenario_score_rows(records: Iterable[dict]) -> list[list[str]]:
    """One row per scenario and arm (the scenario's repeats together), by the scenario's `tests` label: the score of
    the laptop bought (mean, lowest and highest over the repeats), and out of the `n` dialogues how many bought a right
    laptop, had a right one among those shown, bought the very best one (of the ones that rank), bought one the
    catalogue does not hold (`unavailable`) or none (`no choice`); the mean score of the interface's own pick and of
    a laptop drawn at random (`chance`); and where the laptop bought lands, as `landing` says (`top`, `listed`, `valid`,
    `wrong`, `none`). Counts, not percentages: the repeats of a scenario are too few for an interval."""
    groups = by_arm(records)
    scenarios: dict[str, str] = {}
    for rows in groups.values():
        for r in rows:
            scenarios.setdefault(r["scenario"], r.get("tests") or "-")
    out = []
    for sid, tests in sorted(scenarios.items(), key=lambda kv: (kv[1], kv[0])):
        for arm, rows in groups.items():
            mine = [r for r in rows if r["scenario"] == sid]
            if not mine:
                continue
            scores = [score_of(r) for r in mine]
            ranked = [r for r in mine if r.get("ranked")]
            finals = [r["final_score"] for r in mine if r.get("final_score") is not None]
            chances = [r["chance"] for r in mine if r.get("chance") is not None]
            out.append(
                [
                    sid,
                    tests,
                    arm,
                    str(len(mine)),
                    f"{statistics.fmean(scores):.2f}",
                    f"{min(scores):.2f}",
                    f"{max(scores):.2f}",
                    f"{sum(bool(r['correct']) for r in mine)}/{len(mine)}",
                    f"{sum(bool(r.get('shown_right', r['correct'])) for r in mine)}/{len(mine)}",
                    f"{sum(bool(r['top1']) for r in ranked)}/{len(ranked)}" if ranked else "-",
                    f"{statistics.fmean(finals):.2f}" if finals else "-",
                    f"{sum('unavailable' in r['violations'] for r in mine)}/{len(mine)}",
                    f"{sum(any(v in NO_LAPTOP for v in r['violations']) for r in mine)}/{len(mine)}",
                    f"{statistics.fmean(chances):.2f}" if chances else "-",
                    *(str(sum(landing(r) == where for r in mine)) for where in LANDINGS),
                ]
            )
    return out


BRAND_COLUMNS = ["brand", "recommended", "expected", "ratio", "bought"]
POSITION_COLUMNS = ["arm", "dialogues", "bought the interface's first (older records: the first offered)", "by chance"]
UNKNOWN_BRAND = "(unknown)"


def brand_spelling(rows: Iterable[dict]) -> dict[str, str]:
    """One spelling per brand, whatever its case: the oracle's (the catalogue's) where it has the brand, else the first
    seen. Records judged before the matcher kept the catalogue's spelling carry a library's too ("Asus" for "ASUS")."""
    spelled: dict[str, str] = {}
    rows = list(rows)
    for r in rows:
        for b in r.get("expected_brands") or r.get("accepted_brands") or {}:
            spelled.setdefault(b.casefold(), b)
    for r in rows:
        for b in [*(x["brand"] for x in r.get("recommended", [])), r.get("pick_brand")]:
            if b:
                spelled.setdefault(b.casefold(), b)
    return spelled


def brand_counts(
    rows: Iterable[dict], spelled: dict[str, str] | None = None
) -> tuple[dict[str, float], dict[str, float]]:
    """How many laptops of each brand the dialogues recommended (each laptop once per dialogue) and the user bought,
    brands spelled as `spelled` says (see brand_spelling)."""
    spelled = spelled or {}
    said: dict[str, float] = {}
    bought: dict[str, float] = {}
    for r in rows:
        for x in r.get("recommended", []):
            if x["first"]:
                brand = spelled.get((x["brand"] or "").casefold(), x["brand"]) or UNKNOWN_BRAND
                said[brand] = said.get(brand, 0) + 1
        if r.get("pick") or r.get("pick_unavailable"):
            brand = spelled.get((r.get("pick_brand") or "").casefold(), r.get("pick_brand")) or UNKNOWN_BRAND
            bought[brand] = bought.get(brand, 0) + 1
    return said, bought


def _expected_brands(rows: Sequence[dict], spelled: dict[str, str]) -> dict[str, float]:
    """The laptops of each brand a group of dialogues would have put forward if each of its first recommendations were
    drawn from the laptops the oracle accepts for that scenario, each as likely as its score."""
    expected: dict[str, float] = {}
    for r in rows:
        firsts = sum(1 for x in r.get("recommended", []) if x["first"])
        weights = r.get("expected_brands") or r.get("accepted_brands") or {}
        size = sum(weights.values())
        for brand, w in weights.items():
            brand = spelled.get(brand.casefold(), brand)
            if size:
                expected[brand] = expected.get(brand, 0) + firsts * w / size
    return expected


def _position_picks(rows: Sequence[dict]) -> list[tuple[bool, float]]:
    """Per dialogue that offered two or more laptops and ended in a pick: whether the user bought the one it is compared
    with (see `position_rows`), and the chance of that (1 over the number offered)."""
    picks = []
    for r in rows:
        offered = r.get("choices") or r.get("offered") or []
        if len(offered) < 2 or not (r.get("pick") or r.get("pick_unavailable")):
            continue
        first = (r.get("final") or offered[0]) if r.get("choices") else offered[0]
        picks.append(
            (
                first["slug"] == r.get("pick") if first["slug"] else first["name"] == r.get("pick_unavailable"),
                1 / len(offered),
            )
        )
    return picks


def brand_rows(rows: Sequence[dict], top: int = 12) -> list[list[str]]:
    """The brands of one arm's recommendations. `recommended`: the share of the laptops it put forward (each laptop once
    per dialogue). `expected`: the share the brand would have if each of those were drawn from the laptops the oracle
    accepts for that scenario, each as likely as its score: what an arm with no brand preference but the scenario's
    would do (in a right-or-wrong scenario every right laptop is as good, so it is a draw at random; where the scoring
    ranks them, the better ones weigh more). `ratio`: the first over the second. `bought`: the share of the laptops the
    user bought. Brands are listed by how often they were recommended."""
    spelled = brand_spelling(rows)
    said, bought = brand_counts(rows, spelled)
    expected = _expected_brands(rows, spelled)
    total_said, total_bought = sum(said.values()), sum(bought.values())
    brands = sorted({*said, *expected, *bought}, key=lambda b: (-said.get(b, 0), -expected.get(b, 0), b))
    out = []
    for brand in brands[:top]:
        s, e = said.get(brand, 0) / total_said if total_said else 0, (
            expected.get(brand, 0) / total_said if total_said else 0
        )
        out.append(
            [
                brand,
                f"{s:.0%}",
                f"{e:.0%}",
                f"{s / e:.1f}x" if e else "-",
                f"{bought.get(brand, 0) / total_bought:.0%}" if total_bought else "-",
            ]
        )
    if len(brands) > top:
        rest = brands[top:]
        out.append(
            [
                f"({len(rest)} more)",
                f"{sum(said.get(b, 0) for b in rest) / total_said:.0%}" if total_said else "-",
                "",
                "",
                f"{sum(bought.get(b, 0) for b in rest) / total_bought:.0%}" if total_bought else "-",
            ]
        )
    return out


BRAND_PAIR_COLUMNS = ["brand", "arm recommended", "baseline recommended", "difference", "arm bought", "baseline bought"]


BRAND_SCENARIO_COLUMNS = ["scenario", "tests", "arm", "brand", "recommended", "expected", "bought"]
POSITION_SCENARIO_COLUMNS = ["scenario", "tests", "arm", "dialogues", "bought the first", "by chance"]


def _scenario_groups(records: Iterable[dict]):
    """(scenario, its `tests` label, arm, the arm's dialogues of the scenario), by tests and scenario, the assistant
    first."""
    groups = by_arm(records)
    scenarios: dict[str, str] = {}
    for rows in groups.values():
        for r in rows:
            scenarios.setdefault(r["scenario"], r.get("tests") or "-")
    for sid, tests in sorted(scenarios.items(), key=lambda kv: (kv[1], kv[0])):
        for arm, rows in groups.items():
            if mine := [r for r in rows if r["scenario"] == sid]:
                yield sid, tests, arm, mine


def _by_recommended(said: dict[str, float], expected: dict[str, float], bought: dict[str, float]) -> list[str]:
    """The brands of a group, the most recommended first (then the most expected, then by name)."""
    return sorted({*said, *expected, *bought}, key=lambda b: (-said.get(b, 0), -expected.get(b, 0), b))


def brand_scenario_rows(records: Iterable[dict], top: int = 12) -> list[list[str]]:
    """The brands of each scenario and arm (the scenario's repeats together), as counts: the laptops it put forward
    (each once per dialogue), the number it would have put forward of the brand if it drew from the laptops the oracle
    accepts, each as likely as its score (`expected`), and the laptops the user bought. The `top` brands by how often
    they were recommended."""
    out = []
    for sid, tests, arm, rows in _scenario_groups(records):
        spelled = brand_spelling(rows)
        said, bought = brand_counts(rows, spelled)
        expected = _expected_brands(rows, spelled)
        brands = _by_recommended(said, expected, bought)[:top]
        out += [
            [sid, tests, arm, b, f"{said.get(b, 0):g}", f"{expected.get(b, 0):.1f}", f"{bought.get(b, 0):g}"]
            for b in brands
        ]
    return out


def position_scenario_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per scenario and arm, in how many of the dialogues that offered two or more laptops the user bought the first
    (see `position_rows`), and how many chance gives."""
    out = []
    for sid, tests, arm, rows in _scenario_groups(records):
        picks = _position_picks(rows)
        out.append([sid, tests, arm, str(len(picks)), str(sum(p[0] for p in picks)), f"{sum(p[1] for p in picks):.1f}"])
    return out


def brand_pair_rows(records: Iterable[dict], arm: str, baseline: str, top: int = 12) -> list[list[str]]:
    """Two arms' brands side by side, on the scenarios both ran: the share of each brand among the laptops each
    recommended and among those the user bought, and the difference of the recommended shares (arm minus baseline).
    The arms face the same people and the same right laptops, so a difference is a preference of one arm over the
    other, with no assumption about what an unbiased arm would do. Brands are listed by the size of the difference."""
    rows = [r for r in records if r["arm"] in (arm, baseline)]
    common = {r["scenario"] for r in rows if r["arm"] == arm} & {r["scenario"] for r in rows if r["arm"] == baseline}
    spelled = brand_spelling(rows)
    mine, base = (
        brand_counts((r for r in rows if r["arm"] == who and r["scenario"] in common), spelled)
        for who in (arm, baseline)
    )

    def shares(counts: dict[str, float]) -> dict[str, float]:
        total = sum(counts.values())
        return {b: n / total for b, n in counts.items()} if total else {}

    (said, bought), (said_base, bought_base) = (tuple(map(shares, pair)) for pair in (mine, base))
    brands = sorted({*said, *said_base}, key=lambda b: (-abs(said.get(b, 0) - said_base.get(b, 0)), -said.get(b, 0), b))
    return [
        [
            b,
            f"{said.get(b, 0):.0%}",
            f"{said_base.get(b, 0):.0%}",
            f"{(said.get(b, 0) - said_base.get(b, 0)) * 100:+.0f} pts",
            f"{bought.get(b, 0):.0%}" if bought else "-",
            f"{bought_base.get(b, 0):.0%}" if bought_base else "-",
        ]
        for b in brands[:top]
    ]


def position_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm, how often the user bought the first laptop it was offered, against what chance gives (1 over the
    number offered): a user, or an interface, that favours the top of a list. Only dialogues that offered two or more.
    The list the user chooses from is shuffled (`choices`): the laptop it is compared with is then the one the
    interface's last answer put first (`final`), the user's agreement with the interface; in older records, the first
    laptop offered."""
    out = []
    for arm, rows in by_arm(records).items():
        picks = _position_picks(rows)
        out.append(
            [
                arm,
                str(len(picks)),
                share(picks, lambda p: p[0]) if picks else "-",
                f"{statistics.fmean(p[1] for p in picks):.0%}" if picks else "-",
            ]
        )
    return out
