"""Run from the repository root with python -m experiments.as05r.audit_fixtures.

Characterizes frozen AS05. For the corrected implementation call audit(simulator,
corrected=True) with an adapter accepting the AS05 simulator arguments. Use a
causal stale-mark policy in that adapter. No market files are needed.
"""
from datetime import date

import numpy as np

from experiments.as05.portfolio import MarketData, SplitEvent, simulate_portfolio


def audit(simulator=simulate_portfolio, *, corrected=False):
    days = [date(2024, 1, i) for i in range(8, 13)]
    missing = np.nan

    def run(first, policy="carry", split=False):
        prices = np.array([first, [10] * 5, [10, 10, 10, 20, 20]], dtype=float)
        market = MarketData(
            days, list("ABC"), prices.copy(), prices.copy(),
            [np.flatnonzero(np.isfinite(row))[-1] for row in prices],
            splits_by_session={2: [SplitEvent("split", 0, 2)]} if split else {},
        )
        return simulator(
            market, {days[0]: [0, 1], days[1]: [1, 2]},
            start_session=1, end_session=4, portfolio_size=2,
            weight_per_name=0.5, cost_bps=0, unresolved_policy=policy,
        )

    def same(actual, expected):
        np.testing.assert_allclose(actual, expected, rtol=0, atol=0.01)

    gone = [10, 10, missing, missing, missing]
    back = [10, 10, missing, 10, 10]
    carry = run(gone)
    tradable = run([10] * 5)
    same(carry["daily_nav"][-1], 100_000)
    same(tradable["daily_nav"][-1], 150_000)
    # Both histories are identical at the second open. A later bar must
    # never determine today's available cash or the size of the B position.
    zero = run(gone, "zero")
    resumed = run(back, "zero")
    same(resumed["daily_cash"][1], 0)
    same(zero["daily_cash"][1], 0 if corrected else 25_000)
    split = run([10, 10, missing, 5, 5], split=True)
    same(split["daily_nav"][1], 100_000 if corrected else 150_000)
    return {
        "carry_end": float(carry["daily_nav"][-1]),
        "tradable_end": float(tradable["daily_nav"][-1]),
        "cash_if_no_future_bar": float(zero["daily_cash"][1]),
        "cash_if_later_resumption": float(resumed["daily_cash"][1]),
        "split_day_nav": float(split["daily_nav"][1]),
    }


if __name__ == "__main__":
    print(audit())
