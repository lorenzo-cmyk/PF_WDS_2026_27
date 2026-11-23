"""Paired comparisons of two arms on the same profiles: every arm runs on the same profiles, so the tests are paired
by profile, not between independent samples.

  McNemar (exact)   top-1 (or optimal): of the profiles where exactly one arm found the best phone, is it one arm
                    more often than chance? Two-sided binomial test on the discordant pairs.
  Wilcoxon          rank regret: signed-rank test on the per-profile differences, zeros dropped, ties averaged,
                    normal approximation with tie and continuity corrections (fine from about 10 non-zero pairs;
                    the table says how many there were).
"""

from __future__ import annotations

import math
import statistics
from typing import Iterable, Sequence


def mcnemar(b: int, c: int) -> float:
    """Two-sided exact p-value for `b` pairs where only the first arm succeeded and `c` where only the second did."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2**n
    return min(1.0, 2 * tail)


def wilcoxon(diffs: Sequence[float]) -> tuple[float, int]:
    """(two-sided p, number of non-zero differences) for the signed-rank test of `diffs` against zero."""
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n == 0:
        return 1.0, 0
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    ties = 0.0
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        t = j - i + 1
        ties += t**3 - t
        i = j + 1
    w_plus = sum(r for r, x in zip(ranks, d) if x > 0)
    mean = n * (n + 1) / 4
    var = n * (n + 1) * (2 * n + 1) / 24 - ties / 48
    if var <= 0:
        return 1.0, n
    z = (abs(w_plus - mean) - 0.5) / math.sqrt(var)
    return min(1.0, math.erfc(max(z, 0.0) / math.sqrt(2))), n


PAIRED_COLUMNS = [
    "arm",
    "vs",
    "profiles",
    "top-1",
    "vs top-1",
    "only arm",
    "only vs",
    "McNemar p",
    "Δ rank regret",
    "Wilcoxon p (n)",
]


def _fmt_p(p: float) -> str:
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def paired_rows(records: Iterable[dict], baseline: str) -> list[list[str]]:
    """Every arm against `baseline`, on the profiles both ran."""
    by_arm: dict[str, dict[str, dict]] = {}
    for r in records:
        by_arm.setdefault(r["arm"], {})[r["profile"]] = r
    if baseline not in by_arm:
        return []
    base = by_arm[baseline]
    out = []
    for arm in sorted(by_arm):
        if arm == baseline:
            continue
        common = sorted(set(by_arm[arm]) & set(base))
        if not common:
            continue
        a = [by_arm[arm][p] for p in common]
        z = [base[p] for p in common]
        only_a = sum(1 for x, y in zip(a, z) if x["top1"] and not y["top1"])
        only_b = sum(1 for x, y in zip(a, z) if y["top1"] and not x["top1"])
        diffs = [x["regret_rank"] - y["regret_rank"] for x, y in zip(a, z)]
        p_w, n_w = wilcoxon(diffs)
        out.append(
            [
                arm,
                baseline,
                str(len(common)),
                f"{sum(x['top1'] for x in a) / len(a):.0%}",
                f"{sum(y['top1'] for y in z) / len(z):.0%}",
                str(only_a),
                str(only_b),
                _fmt_p(mcnemar(only_a, only_b)),
                f"{statistics.fmean(diffs):+.3f}",
                f"{_fmt_p(p_w)} ({n_w})",
            ]
        )
    return out
