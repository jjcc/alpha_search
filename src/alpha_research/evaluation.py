"""Small, dependency-free signal metrics for a point-in-time panel adapter.

This module deliberately evaluates prediction quality only.  Portfolio return,
cost, and capacity modeling belongs to a separately frozen monetisation study.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from statistics import mean, median
from typing import Iterable, Mapping, Sequence


@dataclass(frozen=True)
class Observation:
    date: str
    asset: str
    signal: float | None
    forward_return: float | None
    eligible: bool = True


@dataclass(frozen=True)
class SignalMetrics:
    days: int
    observations: int
    coverage: float
    mean_ic: float | None
    median_ic: float | None
    positive_ic_fraction: float | None
    top_minus_bottom_return: float | None
    daily_ic: Mapping[str, float]


def _rank(values: Sequence[float]) -> list[float]:
    """Average-tie ranks, matching Spearman's usual rank convention."""
    indexed = sorted(enumerate(values), key=lambda pair: pair[1])
    result = [0.0] * len(values)
    start = 0
    while start < len(indexed):
        end = start + 1
        while end < len(indexed) and indexed[end][1] == indexed[start][1]:
            end += 1
        average_rank = (start + 1 + end) / 2
        for original_index, _ in indexed[start:end]:
            result[original_index] = average_rank
        start = end
    return result


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) != len(y) or len(x) < 2:
        return None
    rx, ry = _rank(x), _rank(y)
    mx, my = mean(rx), mean(ry)
    numerator = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    denominator = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return None if denominator == 0 else numerator / denominator


def evaluate_cross_section(observations: Iterable[Observation], *, deciles: int = 10) -> SignalMetrics:
    """Compute date-wise Spearman IC and equal-weight top-minus-bottom buckets.

    The caller must prefilter to a point-in-time eligible universe and use one
    fixed forward-return horizon per invocation.  Dates with too few names are
    retained in coverage but excluded from cross-sectional metrics.
    """
    if deciles < 2:
        raise ValueError("deciles must be at least two")
    grouped: dict[str, list[Observation]] = {}
    eligible_count = valid_count = 0
    for row in observations:
        if not row.eligible:
            continue
        eligible_count += 1
        if row.signal is not None and row.forward_return is not None and math.isfinite(row.signal) and math.isfinite(row.forward_return):
            grouped.setdefault(row.date, []).append(row)
            valid_count += 1
    daily_ic: dict[str, float] = {}
    spreads: list[float] = []
    for date, rows in grouped.items():
        if len(rows) < deciles:
            continue
        signals = [row.signal for row in rows]
        returns = [row.forward_return for row in rows]
        ic = spearman(signals, returns)  # type: ignore[arg-type]
        if ic is not None:
            daily_ic[date] = ic
        ordered = sorted(rows, key=lambda row: (row.signal, row.asset))
        bucket_size = len(ordered) // deciles
        if bucket_size:
            bottom = mean(row.forward_return for row in ordered[:bucket_size])
            top = mean(row.forward_return for row in ordered[-bucket_size:])
            spreads.append(top - bottom)  # type: ignore[operator]
    ics = list(daily_ic.values())
    return SignalMetrics(
        days=len(grouped), observations=valid_count,
        coverage=(valid_count / eligible_count) if eligible_count else 0.0,
        mean_ic=mean(ics) if ics else None,
        median_ic=median(ics) if ics else None,
        positive_ic_fraction=(sum(value > 0 for value in ics) / len(ics)) if ics else None,
        top_minus_bottom_return=mean(spreads) if spreads else None,
        daily_ic=daily_ic,
    )
