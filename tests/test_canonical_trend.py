import unittest
from datetime import date, timedelta

import numpy as np
import polars as pl

from alpha_research.canonical_trend import _exception_summary, _path_metrics, simulate_daily


class CanonicalTrendTests(unittest.TestCase):
    def test_next_open_simulation_has_causal_profit_and_cost(self) -> None:
        dates = [date(2024, 1, 2) + timedelta(days=i) for i in range(5)]
        sessions = pl.DataFrame({"session_no": range(5), "trade_date": dates})
        ticker_index = {"A": 0}
        opens = np.array([[10.0, 10.0, 11.0, 12.0, 13.0]])
        closes = np.array([[10.0, 10.5, 11.5, 12.5, 13.5]])
        selections = {dates[0]: ["A"]}
        path, periods, exceptions = simulate_daily(
            selections, sessions, ticker_index, opens, closes, dates[-1], 1, 5.0
        )
        # Signal on day 0 enters at day 1 open and exits at final close.
        expected = (1 - 0.0005) * (13.5 / 10.0) * (1 - 0.0005)
        self.assertAlmostEqual(path["equity"][-1], expected)
        self.assertEqual(periods["entry_date"][0], dates[1])
        self.assertEqual(exceptions["missing_entries"], 0)

    def test_path_metrics_uses_preperiod_equity_as_baseline(self) -> None:
        dates = [date(2023, 12, 29), date(2024, 1, 2), date(2024, 1, 3)]
        path = pl.DataFrame({"trade_date": dates, "equity": [1.0, 1.1, 1.21]})
        empty_periods = pl.DataFrame(schema={"entry_date": pl.Date, "membership_turnover": pl.Float64, "holdings": pl.Int64})
        metrics = _path_metrics(path, empty_periods, dates[1], dates[2])
        self.assertAlmostEqual(metrics["total_return"], 0.21)
        self.assertAlmostEqual(metrics["maximum_drawdown"], 0.0)

    def test_exception_summary_is_limited_to_measurement_period(self) -> None:
        periods = pl.DataFrame({
            "entry_date": [date(2023, 12, 1), date(2024, 1, 2)],
            "position_slots": [100, 100],
            "missing_entries": [5, 0],
            "missing_exits": [5, 1],
        })
        summary = _exception_summary(periods, date(2024, 1, 1), date(2024, 12, 31))
        self.assertEqual(summary["position_slots"], 100)
        self.assertEqual(summary["missing_entries"], 0)
        self.assertEqual(summary["missing_exits"], 1)
        self.assertAlmostEqual(summary["missing_entry_or_exit_fraction"], 0.01)

    def test_final_missing_mark_is_counted_as_exit_exception(self) -> None:
        dates = [date(2024, 1, 2) + timedelta(days=i) for i in range(3)]
        sessions = pl.DataFrame({"session_no": range(3), "trade_date": dates})
        opens = np.array([[10.0, 10.0, np.nan]])
        closes = np.array([[10.0, 11.0, np.nan]])
        _, periods, exceptions = simulate_daily(
            {dates[0]: ["A"]}, sessions, {"A": 0}, opens, closes, dates[-1], 1, 0.0
        )
        self.assertEqual(exceptions["missing_exits"], 1)
        self.assertEqual(periods["missing_exits"][0], 1)


if __name__ == "__main__":
    unittest.main()
