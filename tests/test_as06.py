from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.as06.common import load_config, resolve_path
from experiments.as06.data import build_total_return_index, load_etf_data
from experiments.as06.engine import (
    compute_metrics,
    replay_ledger_independently,
    simulate_account,
)


def _sessions(n: int = 6) -> list[date]:
    out = []
    d = date(2024, 1, 2)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _market(
    sessions: list[date],
    opens: np.ndarray,
    closes: np.ndarray,
    tickers: list[str] | None = None,
    splits: dict | None = None,
    dividends: dict | None = None,
    start_idx: int = 1,
    end_idx: int | None = None,
) -> dict:
    if tickers is None:
        tickers = ["A", "SPY"]
    return {
        "sessions": sessions,
        "tickers": tickers,
        "opens": np.asarray(opens, dtype=float),
        "closes": np.asarray(closes, dtype=float),
        "A": len(tickers),
        "T": len(sessions),
        "start_idx": start_idx,
        "end_idx": len(sessions) - 1 if end_idx is None else end_idx,
        "benchmark": "SPY",
        "splits_by_session": splits or {},
        "dividends_by_ex_session": dividends or {},
    }


def test_future_price_mutation_does_not_change_past_signal_index_or_trades():
    closes = np.array([[10.0, 11.0, 12.0, 13.0, 14.0, 15.0]])
    idx1 = build_total_return_index(closes)
    mutated = closes.copy()
    mutated[:, 3:] = mutated[:, 3:] * 10.0
    idx2 = build_total_return_index(mutated)
    np.testing.assert_array_equal(idx1[:, :3], idx2[:, :3])
    # Earlier rankings from the index must be identical.
    assert np.argsort(-idx1[:, 2])[0] == np.argsort(-idx2[:, 2])[0]

    sessions = _sessions(6)
    opens = np.array([[10.0] * 6, [100.0] * 6])
    closes = opens.copy()
    m1 = _market(sessions, opens, closes)
    m2 = _market(sessions, opens, closes)
    m2["opens"] = m2["opens"].copy()
    m2["closes"] = m2["closes"].copy()
    m2["opens"][:, 3:] *= 5.0
    m2["closes"][:, 3:] *= 5.0
    sched = {
        1: {"signal_session": 0, "signal_date": sessions[0], "assets": [0]},
        3: {"signal_session": 2, "signal_date": sessions[2], "assets": [0]},
    }
    r1 = simulate_account(m1, mode="scheduled", rebalances=sched, cost_bps=10, record_details=True, start_idx=1, end_idx=5)
    r2 = simulate_account(m2, mode="scheduled", rebalances=sched, cost_bps=10, record_details=True, start_idx=1, end_idx=5)
    # Sessions 1 and 2 are before the mutation start (session index 3).
    np.testing.assert_allclose(r1["daily_nav"][:2], r2["daily_nav"][:2], atol=1e-12)
    f1 = r1["fills_df"]
    f2 = r2["fills_df"]
    assert f1.filter(f1["trade_date"] <= sessions[2]).equals(f2.filter(f2["trade_date"] <= sessions[2]))


def test_costs_timing_and_first_day_drawdown_include_initial_capital():
    sessions = _sessions(5)
    opens = np.array([[10.0] * 5])
    closes = np.array([[8.0, 8.0, 8.0, 8.0, 8.0]])
    m = _market(sessions, opens, closes, tickers=["A"])
    sched = {1: {"signal_session": 0, "signal_date": sessions[0], "assets": [0]}}
    res = simulate_account(m, mode="scheduled", rebalances=sched, cost_bps=10.0, start_idx=1, end_idx=4, record_details=True)
    # Enter at session 1 open 10, mark down to close 8 on the first day, final close 8 and liquidation.
    qty = (100000.0 / 1.001) / 10.0
    entry_fee = 100000.0 - qty * 10.0
    pre_liq = qty * 8.0
    exit_fee = pre_liq * 0.001
    expected = pre_liq - exit_fee
    assert abs(res["ending_nav"] - expected) < 1e-6
    assert abs(res["total_fees"] - (entry_fee + exit_fee)) < 1e-6
    metrics = compute_metrics(res)
    # Peak is the $100,000 starting capital, so the first-day loss is in drawdown.
    assert metrics["max_drawdown_signed"] < -0.15
    assert metrics["utilization"] > 0.7
    assert res["fills_df"].filter(res["fills_df"]["side"] == "buy")["trade_date"].to_list() == [sessions[1]]
    assert res["fills_df"].filter(res["fills_df"]["side"] == "sell")["trade_date"].to_list() == [sessions[4]]


def test_split_adjusts_shares_and_pending_target_quantity():
    sessions = _sessions(5)
    # Buy 10,000 shares at session 1 open 10; 2-for-1 split at session 2 open -> 20,000 shares at 5.
    opens = np.array([[10.0, 10.0, 5.0, 5.0, 5.0]])
    closes = opens.copy()
    splits = {2: [(0, 2.0, "s1")]}
    m = _market(sessions, opens, closes, tickers=["A"], splits=splits)
    sched = {1: {"signal_session": 0, "signal_date": sessions[0], "assets": [0]}}
    res = simulate_account(m, mode="scheduled", rebalances=sched, cost_bps=0.0, start_idx=1, end_idx=4, record_details=True)
    buy = res["fills_df"].filter(res["fills_df"]["side"] == "buy").row(0, named=True)
    assert abs(buy["quantity"] - 10000.0) < 1e-6
    assert abs(res["ending_nav"] - 100000.0) < 1e-6
    assert res["splits_applied"] == 1
    assert res["daily_positions"].tolist() == [1.0, 1.0, 1.0, 0.0]
    replay = replay_ledger_independently(m, res, start_idx=1, end_idx=4)
    assert replay["passed"] and replay["max_abs_daily_nav_difference"] < 0.01
    # A split on the entry date also doubles the pending signal-close target quantity.
    opens2 = np.array([[10.0, 5.0, 5.0, 5.0, 5.0]])
    closes2 = opens2.copy()
    m2 = _market(sessions, opens2, closes2, tickers=["A"], splits={1: [(0, 2.0, "s1")]})
    res2 = simulate_account(m2, mode="scheduled", rebalances=sched, cost_bps=0.0, start_idx=1, end_idx=4, record_details=True)
    buy2 = res2["fills_df"].filter(res2["fills_df"]["side"] == "buy").row(0, named=True)
    assert abs(buy2["quantity"] - 20000.0) < 1e-6
    assert abs(res2["ending_nav"] - 100000.0) < 1e-6


def test_dividend_entitlement_receivable_pay_date_and_no_exdate_buy_double_count():
    sessions = _sessions(6)
    opens = np.array([[10.0] * 6, [100.0] * 6])
    closes = opens.copy()
    dividends = {2: [{"asset_idx": 0, "cash_amount": 1.0, "pay_session": 4, "ticker": "A", "source_id": "d1"}]}
    m = _market(sessions, opens, closes, dividends=dividends)
    # Existing holder from session 1 is entitled on ex-date session 2.
    sched = {1: {"signal_session": 0, "signal_date": sessions[0], "assets": [0]}}
    res = simulate_account(m, mode="scheduled", rebalances=sched, cost_bps=0.0, start_idx=1, end_idx=5, record_details=True)
    assert res["daily_receivables"][0] == 0.0  # session 1, before ex-date
    assert res["daily_receivables"][1] > 9999.0  # session 2, ex-date
    assert res["daily_cash"][1] == 0.0
    assert res["daily_cash"][3] > 0.0  # paid at session 4 open
    assert abs(res["dividends_accrued"] - 10000.0) < 1e-6
    replay = replay_ledger_independently(m, res, start_idx=1, end_idx=5)
    assert replay["passed"] and replay["max_abs_daily_nav_difference"] < 0.01
    # Buying at the session 2 open (ex-date) does not earn the session 2 dividend.
    sched_buy_on_ex = {2: {"signal_session": 1, "signal_date": sessions[1], "assets": [0]}}
    res2 = simulate_account(m, mode="scheduled", rebalances=sched_buy_on_ex, cost_bps=0.0, start_idx=2, end_idx=5, record_details=True)
    assert res2["dividends_accrued"] == 0.0
    assert res2["daily_receivables"][0] == 0.0


def test_missing_observation_leaves_cash_and_stale_close_is_used():
    sessions = _sessions(5)
    opens = np.array([[10.0, np.nan, 10.0, 10.0, 10.0]])
    closes = np.array([[10.0, np.nan, 10.0, 10.0, 10.0]])
    m = _market(sessions, opens, closes, tickers=["A"])
    sched = {1: {"signal_session": 0, "signal_date": sessions[0], "assets": [0]}}
    res = simulate_account(m, mode="scheduled", rebalances=sched, cost_bps=10.0, start_idx=1, end_idx=4, record_details=True)
    assert res["fills"] == 0
    assert abs(res["ending_nav"] - 100000.0) < 1e-9
    assert res["missing_open_events"] >= 1
    # Held position with a missing close in the middle uses last valid mark.
    opens2 = np.array([[10.0, 10.0, 10.0, 10.0, 10.0]])
    closes2 = np.array([[10.0, 10.0, np.nan, 10.0, 10.0]])
    m2 = _market(sessions, opens2, closes2, tickers=["A"])
    res2 = simulate_account(m2, mode="scheduled", rebalances=sched, cost_bps=0.0, start_idx=1, end_idx=4, record_details=True)
    assert abs(res2["ending_nav"] - 100000.0) < 1e-6
    assert res2["missing_close_mark_days"] == 1


def test_spy_reconstruction_matches_reported_as05_account():
    cfg = load_config("config/as06_sector_rotation_v1.json")
    if not resolve_path(cfg, "bar_dir").exists():
        return
    m = load_etf_data(cfg)
    assert m["validation"]["passed"], m["validation"]["blockers"]
    r = simulate_account(m, mode="spy", cost_bps=10.0, starting_capital=100000.0, record_details=True)
    assert abs(r["ending_nav"] - 195733.18) <= 0.01
    replay = replay_ledger_independently(m, r, start_idx=m["start_idx"], end_idx=m["end_idx"])
    assert replay["passed"]
    cagr = compute_metrics(r)["cagr"]
    assert abs(cagr - 0.11961769788679333) < 1e-9
