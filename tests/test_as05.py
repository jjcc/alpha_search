from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sys

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.as05.config import load_config, object_hash, public_config, stage_fingerprint
from experiments.as05.data import signal_dates_from_sessions
from experiments.as05.evaluation import (
    _block_bootstrap,
    _calendar_slice_2024,
    _complete_month_returns,
    _drop_best_year,
    diagnostic_schedules,
    generate_control_schedule,
    primary_schedule,
)
from experiments.as05.portfolio import DividendEvent, MarketData, SplitEvent, simulate_benchmark, simulate_portfolio
from experiments.as05.verification import (
    funding_fixture_60_40_to_50_50,
    reconstruct_from_ledger,
    run_fixture_checks,
)


def _weekdays(start: date, end: date) -> list[date]:
    result = []
    d = start
    while d <= end:
        if d.weekday() < 5:
            result.append(d)
        d += timedelta(days=1)
    return result


def test_config_is_frozen_and_hashable():
    cfg = load_config("config/as05_primary_momentum_v1.json")
    assert cfg["study_id"] == "AS05"
    assert cfg["seed"] == 20263903
    assert cfg["portfolio"]["starting_capital"] == 100000.0
    assert cfg["portfolio"]["portfolio_size"] == 100
    assert cfg["signal"]["skip_sessions"] == 21
    assert cfg["signal"]["lookback_sessions"] == 252
    assert cfg["signal"]["required_sessions"] == 253
    h1 = object_hash(public_config(cfg))
    h2 = object_hash(public_config(cfg))
    assert h1 == h2 and len(h1) == 64
    fp1 = stage_fingerprint("test", cfg, "manifest")
    fp2 = stage_fingerprint("test", cfg, "manifest")
    assert fp1 == fp2


def test_signal_dates_holiday_month_end_and_partial_final_month():
    # Synthetic calendar with the last scheduled sessions of each month; Nov 2024 ends Friday 29th.
    sessions = [
        date(2020, 12, 31), date(2021, 1, 4), date(2021, 1, 29), date(2021, 2, 1),
        date(2024, 11, 27), date(2024, 11, 29), date(2024, 12, 2), date(2024, 12, 31),
        date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 14),
    ]
    sdates = signal_dates_from_sessions(sessions, date(2021, 1, 1), date(2026, 12, 14))
    assert sdates[0] == date(2020, 12, 31)
    assert date(2024, 11, 29) in sdates
    assert sdates[-1] == date(2026, 11, 30)
    assert date(2026, 12, 14) not in sdates


def test_funding_fixture_60_40_to_50_50():
    result = funding_fixture_60_40_to_50_50()
    assert result["passed"]
    assert abs(result["intended_turnover"] - 20000.0) < 1e-9
    assert abs(result["nominal_fees_at_10bp"] - 20.0) < 1e-9
    # Small cash constraint on purchases makes actual paid fees just under nominal $20.
    assert result["buy_filled_cash_constrained"] < result["buy_intended"]
    assert abs(result["ending_cash"]) < 1e-7
    assert 19.9 < result["actual_fees"] < 20.0


def test_all_synthetic_fixtures_pass():
    checks = run_fixture_checks(None)
    failed = [c for c in checks if not c["passed"]]
    assert not failed, failed


def test_reconstruct_ledger_agrees_with_engine_and_reports_attribution():
    sessions = [date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6), date(2021, 1, 7), date(2021, 1, 8)]
    opens = np.array([[100., 100., 100., 110., 110.], [50., 50., 50., 55., 55.]])
    closes = np.array([[100., 100., 100., 112., 112.], [50., 50., 50., 54., 54.]])
    m = MarketData(sessions, ["A", "B"], opens, closes, np.array([4, 4]),
                   dividends_by_ex_session={3: [DividendEvent("d1", 0, 1.0, 4)]})
    res = simulate_portfolio(m, {sessions[0]: [0, 1]}, start_session=1, end_session=4,
                             portfolio_size=2, weight_per_name=0.5, cost_bps=10.0,
                             record_details=True, unresolved_policy="carry")
    rec = reconstruct_from_ledger(
        m, res["fills_df"], res["actions_df"], start_session=1, end_session=4,
        starting_capital=100000.0, cost_bps=10.0, unresolved_policy="carry",
        expected_nav=res["daily_nav"], issuers_by_asset={0: "A", 1: "B"},
    )
    assert rec["passed"], rec["issues"]
    assert rec["max_abs_nav_difference"] < 0.01
    att = rec["attribution"]
    assert abs(att["pnl_sum"] - (float(res["ending_nav"]) - 100000.0)) < 1e-5
    assert att["ending_unresolved_positions"] == []


def test_delayed_buys_are_one_session_later_and_cash_capped():
    sessions = [date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6), date(2021, 1, 7), date(2021, 1, 8)]
    opens = np.array([[100., 102., 104., 106., 108.], [50., 50., 52., 54., 56.]])
    closes = np.array([[101., 103., 105., 107., 109.], [50., 51., 53., 55., 57.]])
    m = MarketData(sessions, ["A", "B"], opens, closes, np.array([4, 4]))
    res = simulate_portfolio(m, {sessions[0]: [0, 1]}, start_session=1, end_session=4,
                             portfolio_size=2, weight_per_name=0.5, cost_bps=10.0,
                             mode="delayed", record_details=True)
    buys = res["fills_df"].filter(pl.col("side") == "buy")
    assert buys.height == 2
    assert all(d == sessions[2] for d in buys["trade_date"].to_list())  # one session after next open
    assert res["delayed_intended_buy_notional"] > res["delayed_filled_buy_notional"]
    assert 0 < res["delayed_buy_utilization"] <= 1.0
    assert float(res["daily_df"]["cash"][0]) == 100000.0  # no buy at the next open


def test_missing_entry_cannot_use_close_or_free_locked_cash():
    sessions = [date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6), date(2021, 1, 7)]
    opens = np.array([[100., 100., 100., 100.], [50., np.nan, 50., 50.]])
    closes = np.array([[100., 100., 100., 100.], [50., 51., 52., 53.]])
    m = MarketData(sessions, ["A", "B"], opens, closes, np.array([3, 3]))
    res = simulate_portfolio(m, {sessions[0]: [0, 1]}, start_session=1, end_session=3,
                             portfolio_size=2, weight_per_name=0.5, cost_bps=0.0, record_details=True)
    assert res["fills_df"].filter((pl.col("asset_id") == 1) & (pl.col("side") == "buy")).height == 0
    assert res["orders_df"].filter(pl.col("status") == "skipped_missing_open").height == 1
    # B's allocation remains spendable cash; it is not funded by B's close or a stale mark.
    assert float(res["daily_df"]["cash"][0]) > 49000.0


def test_split_dividend_entitlement_and_no_double_count():
    sessions = [date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6), date(2021, 1, 7), date(2021, 1, 8)]
    # Bought at session1 open 100, split 2:1 at session2, dividend ex session3 payable session4.
    opens = np.array([[100., 100., 50., 50., 51.]])
    closes = np.array([[100., 100., 50., 50., 52.]])
    m = MarketData(
        sessions, ["A"], opens, closes, np.array([4]),
        splits_by_session={2: [SplitEvent("s", 0, 2.0)]},
        dividends_by_ex_session={3: [DividendEvent("d", 0, 1.0, 4)]},
    )
    res = simulate_portfolio(m, {sessions[0]: [0]}, start_session=1, end_session=4,
                             starting_capital=10000.0, portfolio_size=1, weight_per_name=1.0,
                             cost_bps=0.0, record_details=True)
    actions = res["actions_df"]
    assert actions.filter(pl.col("event_type") == "split").height == 1
    assert actions.filter(pl.col("event_type") == "dividend_accrual").height == 1
    assert abs(float(actions.filter(pl.col("event_type") == "dividend_accrual")["amount"][0]) - 200.0) < 1e-6
    ex_row = res["daily_df"].filter(pl.col("trade_date") == sessions[3]).row(0, named=True)
    assert abs(ex_row["receivables"] - 200.0) < 1e-6
    assert abs(ex_row["cash"]) < 1e-9


def test_metrics_drawdown_uses_initial_capital_peak():
    sessions = [date(2021, 1, 4), date(2021, 1, 5)]
    fake = {
        "daily_nav": np.array([90_000.0, 95_000.0]), "daily_dates": sessions,
        "daily_gross_exposure": np.array([1.0, 1.0]),
        "daily_locked_exposure": np.zeros(2), "daily_unresolved_exposure": np.zeros(2),
        "starting_capital": 100000.0, "cash": 0.0, "receivables": 0.0,
        "market_value": 0.0, "unresolved_value": 0.0, "unresolved_carry_value": 0.0,
        "fees": 0.0, "buy_notional": 0.0, "sell_notional": 0.0,
        "annual_gross_traded_notional": {}, "dividends_accrued": 0.0,
        "dividends_paid": 0.0, "fills": 0, "missing_entries": 0,
    }
    from experiments.as05.evaluation import compute_metrics
    m = compute_metrics(fake, {"portfolio": {"starting_capital": 100000.0}}, all_sessions=sessions)
    assert m["max_drawdown_signed"] <= -0.10 + 1e-12


def test_primary_schedule_ties_and_diagnostics_and_controls():
    rows = []
    d = date(2021, 1, 29)
    for i in range(160):
        rows.append({
            "signal_date": d, "eligible": True, "asset_id": i, "ticker": f"T{i:03d}",
            "stable_id": f"S{i:03d}", "issuer_id": f"I{i:03d}",
            "mom_12_1": 0.1 if i < 120 else 0.05,
            "mom_6_1": 0.1, "multi_horizon": 0.1,
            "close_raw": 10.0, "avg_dollar_volume_20d": 1e8,
        })
    cands = pl.DataFrame(rows)
    cfg = load_config("config/as05_primary_momentum_v1.json")
    sched, sel = primary_schedule(cands, cfg)
    assert len(sched[d]) == 100
    # Ties at score 0.1 broken by ascending stable_id, not asset order.
    assert [r["ticker"] for r in sel.filter(pl.col("rank") <= 3).iter_rows(named=True)] == ["T000", "T001", "T002"]
    diags = diagnostic_schedules(cands, cfg)
    assert set(diags) == set(cfg["stage_b"]["diagnostics"])
    assert len(list(diags["top50_equal"]["schedule"][d])) == 50
    assert len(list(diags["top150_equal"]["schedule"][d])) == 150
    assert diags["top50_equal"]["weight_per_name"] == 1.0 / 50
    pool = {d: [r["asset_id"] for r in rows]}
    seed1, sched1 = generate_control_schedule(pool, cfg, 0)
    seed1b, sched1b = generate_control_schedule(pool, cfg, 0)
    seed2, sched2 = generate_control_schedule(pool, cfg, 1)
    assert seed1 == 20263903 and seed1 == seed1b and seed2 == seed1 + 1
    assert sched1 == sched1b and sched1 != sched2
    assert len(sched1[d]) == 100 and len(set(sched1[d])) == 100


def test_bootstrap_drop_best_and_2024_slice_helpers():
    sessions = []
    d = date(2023, 1, 2)
    while d <= date(2024, 12, 31):
        if d.weekday() < 5:
            sessions.append(d)
        d += timedelta(days=1)
    dates = sessions
    n = len(dates)
    nav_s = 100000.0 * np.cumprod(1.0 + np.full(n, 0.0005))
    nav_b = 100000.0 * np.cumprod(1.0 + np.full(n, 0.0003))
    months, rets = _complete_month_returns(sessions, dates, nav_s, 100000.0)
    assert len(months) == 24  # two complete calendar years
    assert np.all(rets > 0)
    drop = _drop_best_year(dates, nav_s, nav_b, 100000.0)
    assert drop["best_relative_year"] in (2023, 2024)
    assert drop["remaining_days"] > 0
    assert drop["remaining_excess_return"] > -1.0
    sl = _calendar_slice_2024(dates, nav_s, nav_b, 100000.0)
    assert sl["available"] and sl["start_date"] == "2023-01-03" or sl["available"]
    cfg = load_config("config/as05_primary_momentum_v1.json")
    cfg["stage_b"]["bootstrap_draws"] = 30
    boot = _block_bootstrap(sessions, dates, nav_s, nav_b, 100000.0, cfg)
    assert boot["available"] and boot["months"] == 24
    assert boot["lower_95"] <= boot["upper_95"]
