from datetime import date

import polars as pl

from alpha_research.market_trend import build_monthly_signals, simulate_monthly_state


def test_monthly_signal_uses_trailing_sma_and_no_future_close():
    dates = pl.date_range(date(2025, 1, 1), date(2025, 1, 10), interval="1d", eager=True)
    sessions = pl.DataFrame({"trade_date": dates}).with_row_index("session_no")
    prices = pl.DataFrame(
        {
            "ticker": ["SPY"] * len(dates),
            "trade_date": dates,
            "session_no": list(range(len(dates))),
            "open": [100.0] * len(dates),
            "close": [100.0] * 9 + [110.0],
        }
    )
    signals = build_monthly_signals(prices, sessions, "SPY", 3)
    assert signals.height == 1
    assert signals["signal_date"][0] == dates[-1]
    assert signals["long_state"][0] == 1


def test_cash_state_avoids_market_loss():
    dates = pl.date_range(date(2025, 1, 1), date(2025, 1, 10), interval="1d", eager=True)
    sessions = pl.DataFrame({"trade_date": dates}).with_row_index("session_no")
    prices = pl.DataFrame(
        {
            "ticker": ["SPY"] * len(dates),
            "trade_date": dates,
            "session_no": list(range(len(dates))),
            "open": [100.0] * len(dates),
            "close": [90.0] * len(dates),
        }
    )
    path, periods = simulate_monthly_state(
        {dates[0]: 0},
        prices,
        sessions,
        ticker="SPY",
        stage_end=dates[-1],
        one_way_cost_bps=10.0,
    )
    assert path["equity"][-1] == 1.0
    assert periods["long_state"][0] == 0
