from datetime import date

import numpy as np
import polars as pl

from alpha_research.strategy_diagnostic import exposure_schedule, simulate_scaled


def test_exposure_schedule_uses_only_history_ending_at_signal():
    dates = pl.date_range(date(2025, 1, 1), date(2025, 4, 30), interval="1d", eager=True)[:70]
    sessions = pl.DataFrame({"trade_date": dates}).with_row_index("session_no")
    closes = np.vstack([np.linspace(100.0, 110.0, 70), np.linspace(50.0, 55.0, 70)])
    signal_date = dates[63]
    result = exposure_schedule(
        {signal_date: ["A", "B"]},
        sessions,
        {"A": 0, "B": 1},
        closes,
        lookback_sessions=63,
        annualization_sessions=252,
        target_annualized_volatility=0.15,
        maximum_exposure=1.0,
    )
    assert result["status"][0] == "scaled"
    assert result["target_exposure"][0] == 1.0


def test_scaled_simulator_keeps_uninvested_fraction_in_cash():
    dates = pl.date_range(date(2025, 1, 1), date(2025, 1, 10), interval="1d", eager=True)
    sessions = pl.DataFrame({"trade_date": dates}).with_row_index("session_no")
    opens = np.full((1, len(dates)), 100.0)
    closes = np.full((1, len(dates)), 110.0)
    signal_date = dates[0]
    path, periods, _, exceptions = simulate_scaled(
        {signal_date: ["A"]},
        {signal_date: 0.5},
        sessions,
        {"A": 0},
        opens,
        closes,
        stage_end=dates[-1],
        portfolio_size=1,
        one_way_cost_bps=0.0,
    )
    assert abs(path["equity"][-1] - 1.05) < 1e-12
    assert abs(path["cash"][0] - 0.5) < 1e-12
    assert periods["target_exposure"][0] == 0.5
    assert periods["membership_turnover"][0] == 1.0
    assert exceptions["missing_entry_or_exit_fraction"] == 0.0
