"""Summaries of judged dialogues, one row per arm, with 95% Wilson intervals, and the paired comparison of two arms
on the same scenarios (exact McNemar: of the scenarios where exactly one arm ended on a right phone, is it one arm
more often than chance?)."""

from __future__ import annotations

import math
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


def mcnemar(b: int, c: int) -> float:
    """Two-sided exact p-value for `b` pairs where only the first arm succeeded and `c` where only the second did."""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2**n)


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


PAIRED_COLUMNS = ["arm", "baseline", "pairs", "right", "baseline right", "only arm", "only baseline", "McNemar p"]


def paired_rows(records: Iterable[dict], baseline: str) -> list[list[str]]:
    """Every arm against `baseline`, on the scenarios both ran."""
    arms = {arm: {(r["scenario"], r.get("repeat", 0)): r for r in rows} for arm, rows in by_arm(records).items()}
    if baseline not in arms:
        return []
    base, out = arms[baseline], []
    for arm, mine in arms.items():
        common = sorted(set(mine) & set(base))
        if arm == baseline or not common:
            continue
        only_a = sum(1 for s in common if mine[s]["correct"] and not base[s]["correct"])
        only_b = sum(1 for s in common if base[s]["correct"] and not mine[s]["correct"])
        out.append(
            [
                arm,
                baseline,
                str(len(common)),
                f"{sum(mine[s]['correct'] for s in common) / len(common):.0%}",
                f"{sum(base[s]['correct'] for s in common) / len(common):.0%}",
                str(only_a),
                str(only_b),
                fmt_p(mcnemar(only_a, only_b)),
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
