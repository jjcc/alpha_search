"""Dedicated synthetic tests for AS11R opportunity repair and diagnostics."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from experiments.as11r.data import build_price_helpers, signal_rows
from experiments.as11r.opportunity import (
    _assemble_stage, decimal_to_percent_bp, evaluate_events,
)
from experiments.as11r.partition import _primary_funding_category, _tail_mean, _date_weighted_mean
from experiments.as11r.placebo_worker import draw_placebo_schedule


def _synthetic_stock():
    T = 14
    sessions = [date(2021, 1, 4) + timedelta(days=i) for i in range(T)]
    A = 4  # asset 0 normal, 1 spy, 2 missing exit, 3 unused
    opens = np.full((A, T), 100.0, dtype=float)
    closes = np.full((A, T), 100.0, dtype=float)
    P = np.full((A, T), 100.0, dtype=float)
    # asset 0 split 2:1 at session 5
    opens[0, 5:] = 50.0
    closes[0, 5:] = 50.0
    # P stays 100 across split on split-adjusted basis
    P[0, :] = 100.0
    # asset 2: entry open 50, exit open missing at session 9, carry close at 8 = 110
    opens[2, 4] = 50.0
    opens[2, 9] = np.nan
    closes[2, 9] = np.nan
    P[2, 4] = 50.0
    P[2, 5:9] = 100.0
    P[2, 8] = 110.0
    P[2, 9] = np.nan
    P[2, 10:] = 110.0
    stock = {
        "sessions": sessions, "s_idx": {d: i for i, d in enumerate(sessions)},
        "tickers": ["A", "SPY", "MISS", "X"], "A": A, "T": T,
        "opens": opens, "closes": closes, "P": P,
        "splits_by_session": {5: [(0, 2.0, "s")]},
        "dividends_by_ex_session": {
            4: [{"asset_id": 0, "cash_per_share": 1.0}, {"asset_id": 1, "cash_per_share": 1.0}],
            6: [{"asset_id": 0, "cash_per_share": 0.5}, {"asset_id": 2, "cash_per_share": 2.0}],
        },
        "spinoffs_by_session": {},
        "cessation_session": np.full(A, 10000, dtype=int),
        "spy_asset": 1,
    }
    return stock


def _synthetic_log():
    return pl.DataFrame([
        {"signal_session": 2, "asset_id": 0, "ticker": "A", "rank": 1, "signal_date": "2021-01-06", "status": "filled"},
        {"signal_session": 3, "asset_id": 2, "ticker": "MISS", "rank": 1, "signal_date": "2021-01-07", "status": "skipped_full"},
    ])


def test_decimal_percent_bp_identity():
    dec, pctv, bp = decimal_to_percent_bp(0.001)
    assert dec == pytest.approx(0.001)
    assert pctv == pytest.approx(0.1)
    assert bp == pytest.approx(10.0)
    assert decimal_to_percent_bp(-0.001987) == pytest.approx((-0.001987, -0.1987, -19.87), abs=1e-12)
    assert decimal_to_percent_bp(None) == (None, None, None)


def test_repaired_opportunity_open_to_open_split_dividend_charges_and_missing_exit():
    stock = _synthetic_stock()
    helpers = build_price_helpers(stock)
    log = _synthetic_log()
    ev = evaluate_events(stock, helpers, log, holding_sessions=5, cost_bps=10.0,
                         start_idx=0, end_idx=13)
    # Row 0: entry session 3 open 100, exit session 8 open 50*2 split-adjusted = 100.
    # Dividends adjusted: session 4 1.0*1 + session 6 0.5*2 = 2.0.
    assert ev["window_ok"].tolist() == [True, True]
    assert ev["open_missing_entry"].tolist() == [False, False]
    assert ev["open_missing_exit"].tolist() == [False, True]
    assert ev["total_gross_normal"][0] == pytest.approx((100.0 + 2.0) / 100.0 - 1.0)
    c = 0.001
    notional = 1.0 / (1.0 + c)
    expected_net0 = notional * ((100.0 * (1.0 - c) + 2.0) / 100.0) - 1.0
    assert ev["final_carry_net"][0] == pytest.approx(expected_net0)
    assert ev["final_zero_net"][0] == pytest.approx(expected_net0)  # valid exit: scenarios identical
    # Row 1 missing exit: carry last valid close 110 vs fixed-order zero; dividend adjusted 2.
    assert ev["carry_ok"][1]
    assert ev["carry_gross"][1] == pytest.approx((110.0 + 2.0) / 50.0 - 1.0)
    assert ev["zero_gross"][1] == pytest.approx((0.0 + 2.0) / 50.0 - 1.0)
    expected_carry_net = notional * ((110.0 * (1.0 - c) + 2.0) / 50.0) - 1.0
    expected_zero_net = notional * ((0.0 + 2.0) / 50.0) - 1.0
    assert ev["final_carry_net"][1] == pytest.approx(expected_carry_net)
    assert ev["final_zero_net"][1] == pytest.approx(expected_zero_net)
    assert ev["final_carry_gross"][1] > 0 and ev["final_zero_gross"][1] < 0
    # Same-period SPY total return: row 0 entry3->exit8 includes ex-date4 dividend 1 => 1%.
    assert ev["spy_gross"][0] == pytest.approx(0.01)
    assert ev["spy_gross"][1] == pytest.approx(0.0)
    # Stage 0 saved implementation remains close-to-close and inconsistent missing exit.
    gross0, net0, spy0, me0, mx0 = _assemble_stage(ev, "0_original_saved_implementation")
    assert bool(mx0[1]) is True and net0[1] == pytest.approx(-1.0)
    # First-session contribution plus remainder equals total gross normal.
    assert ev["first_contrib"][0] + ev["remainder_contrib"][0] == pytest.approx(ev["total_gross_normal"][0], abs=1e-12)
    # Shift window one session changes entry/exit indices.
    ev_shift = evaluate_events(stock, helpers, log, holding_sessions=5, cost_bps=10.0,
                               start_idx=0, end_idx=13, entry_offset_sessions=2)
    assert ev_shift["entry_session"][0] == 4 and ev_shift["exit_session"][0] == 9


def test_signal_rows_window_and_shift_offset():
    log = pl.DataFrame([{"signal_session": 2, "asset_id": 0, "ticker": "A", "rank": 1,
                         "signal_date": "2021-01-06", "status": "filled"}])
    base = signal_rows(log, 5, end_idx=10)
    assert base["entry_session"][0] == 3 and base["exit_session"][0] == 8
    shift = signal_rows(log, 5, end_idx=10, entry_offset_sessions=2)
    assert shift["entry_session"][0] == 4 and shift["exit_session"][0] == 9
    too_late = signal_rows(log, 5, end_idx=7)
    assert bool(too_late["window_ok"][0]) is False


def test_placebo_draws_deterministic_count_and_preserves_decline_order():
    primary = {10: [2, 5], 20: [1]}
    control = {10: [9, 3, 2, 5, 7], 20: [1, 4]}
    s1 = draw_placebo_schedule(11001, primary, control)
    s1b = draw_placebo_schedule(11001, primary, control)
    assert s1 == s1b
    assert len(s1[10]) == 2 and len(s1[20]) == 1
    # Selected assets are a subset of unfiltered triggers and keep original control ordering.
    assert set(s1[10]).issubset(set(control[10]))
    assert [control[10].index(a) for a in s1[10]] == sorted(control[10].index(a) for a in s1[10])
    # Many seeds produce more than one distinct selection (uniform draw is actually used).
    distinct = {tuple(draw_placebo_schedule(seed, primary, control)[10]) for seed in range(11001, 11020)}
    assert len(distinct) > 1


def test_partition_helpers():
    assert _primary_funding_category("filled") == "funded"
    assert _primary_funding_category("skipped_full") == "skipped_for_capacity"
    assert _primary_funding_category("skipped_held") == "already_held"
    for s in ("skipped_missing_open", "skipped_insufficient_cash", "skipped_exit_past_end"):
        assert _primary_funding_category(s) == "untradeable"
    vals = np.array([0.01, -0.10, 0.02, -0.05, 0.03, -0.20])
    assert _tail_mean(vals, 0.05) == pytest.approx(-0.20)
    sessions = np.array([1, 1, 2, 2, 2])
    mask = np.ones(5, dtype=bool)
    vals = np.array([0.01, 0.03, 0.10, 0.20, 0.30])
    # Date means: date1=0.02, date2=0.20 => equally weighted date mean=0.11 (not event mean 0.128).
    dm, n_dates = _date_weighted_mean(sessions, mask, vals)
    assert n_dates == 2 and dm == pytest.approx(0.11)
