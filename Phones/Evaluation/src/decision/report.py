"""Summaries of judged dialogues, one row per arm, with 95% Wilson intervals (descriptive: they count every dialogue
as independent, which repeats of one scenario are not), and the paired comparison of two arms, whose unit is the
scenario: each arm's rate of right phones per scenario, the mean difference with a bootstrap interval over scenarios,
and a sign-flip permutation test on it."""

from __future__ import annotations

import math
import random
import statistics
from typing import Iterable, Sequence

Z = 1.959964  # 95%
NO_PHONE = {"no_choice", "unknown_phone"}  # no phone to judge: not a clause the choice breaks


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


def dialogue_cost(r: dict) -> float | None:
    """What the arm cost in a dialogue: the interface and the reader of its replies (not the simulated user)."""
    parts = [(r.get(k) or {}).get("cost") for k in ("interface_usage", "extractor_usage")]
    parts = [c for c in parts if c is not None]
    return sum(parts) if parts else None


COLUMNS = [
    "arm",
    "n",
    "right phone",
    "right one shown",
    "best phone",
    "no phone",
    "phones shown",
    "turns",
    "$/dialogue",
]


def summary_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm: how often the phone the user buys is one the oracle accepts, how often a right phone was among those
    shown at all, how often the user bought the very best one (only for scenarios that rank), how often it bought a
    phone the catalogue does not hold (an interface recommended what cannot be had here), how often it bought
    none, and what the conversations were like."""
    out = []
    for arm, rows in by_arm(records).items():
        ranked = [r for r in rows if r.get("ranked")]
        costs = [c for c in map(dialogue_cost, rows) if c is not None]
        out.append(
            [
                arm,
                str(len(rows)),
                share(rows, lambda r: r["correct"]),
                share(rows, lambda r: r.get("shown_right", r["correct"])),
                share(ranked, lambda r: r["top1"]) if ranked else "-",
                share(rows, lambda r: "unavailable" in r["violations"]),
                share(rows, lambda r: any(v in NO_PHONE for v in r["violations"])),
                f"{statistics.median(len(r['shown']) for r in rows):g}",
                f"{statistics.median(sum(1 for t in r['turns'] if t['role'] == 'user') for r in rows):g}",
                f"{statistics.fmean(costs):.4f}" if costs else "-",
            ]
        )
    return out


PAIRED_COLUMNS = [
    "arm",
    "baseline",
    "scenarios",
    "right",
    "baseline right",
    "difference [95% CI]",
    "better",
    "worse",
    "tied",
    "p",
]
BOOTSTRAP = 10_000
EXACT_UP_TO = 20  # scenarios that differ: up to this many, the sign-flip test enumerates every flip


def scenario_rates(rows: Iterable[dict]) -> dict[str, float]:
    """Per scenario, the share of its dialogues in which the user bought a right phone (its repeats averaged)."""
    seen: dict[str, list[bool]] = {}
    for r in rows:
        seen.setdefault(r["scenario"], []).append(bool(r["correct"]))
    return {s: sum(v) / len(v) for s, v in seen.items()}


def sign_flip_p(diffs: Sequence[float], seed: int = 0) -> float:
    """Two-sided p of a paired permutation test on the mean difference: under "the arms are the same", each
    scenario's difference is as likely to have either sign. Exact up to `EXACT_UP_TO` non-zero differences, else
    `BOOTSTRAP` random flips (seeded)."""
    nz = [d for d in diffs if d != 0]
    if not nz:
        return 1.0
    observed = abs(sum(nz)) - 1e-12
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


def paired_rows(records: Iterable[dict], baseline: str) -> list[list[str]]:
    """Every arm against `baseline`, paired by scenario: the unit is the scenario, not the dialogue. A scenario's
    repeats are one case seen several times (and repeat n of one arm has nothing in common with repeat n of the
    other), so each arm's repeats are averaged into one rate per scenario, and the test and the interval are on the
    scenarios both arms ran: a sign-flip permutation test and a bootstrap over scenarios of the mean difference."""
    rates = {arm: scenario_rates(rows) for arm, rows in by_arm(records).items()}
    if baseline not in rates:
        return []
    base, out = rates[baseline], []
    for arm, mine in rates.items():
        common = sorted(set(mine) & set(base))
        if arm == baseline or not common:
            continue
        diffs = [mine[s] - base[s] for s in common]
        lo, hi = bootstrap_ci(diffs)
        mean = statistics.fmean(diffs)
        out.append(
            [
                arm,
                baseline,
                str(len(common)),
                f"{statistics.fmean(mine[s] for s in common):.0%}",
                f"{statistics.fmean(base[s] for s in common):.0%}",
                f"{mean:+.0%} [{lo:+.0%}, {hi:+.0%}]",
                str(sum(d > 0 for d in diffs)),
                str(sum(d < 0 for d in diffs)),
                str(sum(d == 0 for d in diffs)),
                fmt_p(sign_flip_p(diffs)),
            ]
        )
    return out


MENTION_COLUMNS = ["arm", "phones named", "in catalogue", "not sold (in dataset)", "unknown", "extractors disagree"]


def mention_rows(records: Iterable[dict]) -> list[list[str]]:
    """What the LLMs named, where the names land: the catalogue, the dataset's phones idealo does not sell, nowhere."""
    out = []
    for arm, rows in by_arm(records).items():
        events = [ev for r in rows for t in r["turns"] for ev in t.get("events", []) if ev.get("type") == "mentions"]
        named = [m for ev in events for m in ev["named"]]
        checked = [ev for ev in events if "disagree" in ev]
        if named:
            out.append(
                [
                    arm,
                    str(len(named)),
                    share(named, lambda m: m["where"] == "catalogue"),
                    share(named, lambda m: m["where"] == "dataset"),
                    share(named, lambda m: m["where"] == "unknown"),
                    share(checked, lambda ev: ev["disagree"]) + " of replies" if checked else "-",
                ]
            )
    return out
