from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sys

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.as05r.audit_fixtures import audit as supplied_audit
from experiments.as05r.data import Segment, build_segments, compute_signal_features, verified_continuity_links
from experiments.as05r.inventory import enumerate_run_cases, replay_positions_correct
from experiments.as05r.portfolio import (
    DividendEvent,
    MarketDataR,
    SettlementEvent,
    SpinChild,
    SpinEvent,
    SplitEvent,
    simulate_portfolio,
)
from experiments.as05r.reconcile import reconcile_corrected_ledger


def _sessions(n: int = 6, start: date = date(2024, 1, 2)) -> list[date]:
    out = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _market(
    opens: np.ndarray,
    closes: np.ndarray,
    sessions: list[date],
    tickers: list[str],
    *,
    splits: dict | None = None,
    dividends: dict | None = None,
    spins: dict | None = None,
    settlements: dict | None = None,
    cessation: np.ndarray | None = None,
) -> MarketDataR:
    return MarketDataR(
        sessions=sessions, tickers=tickers,
        opens=np.asarray(opens, dtype=float), closes=np.asarray(closes, dtype=float),
        splits_by_session=splits or {}, dividends_by_ex_session=dividends or {},
        spins_by_session=spins or {}, settlement_events_by_session=settlements or {},
        cessation_session=cessation,
    )


def test_supplied_audit_corrected():
    original = supplied_audit()
    corrected = supplied_audit(simulate_portfolio, corrected=True)
    assert original == {
        "carry_end": 100000.0, "tradable_end": 150000.0,
        "cash_if_no_future_bar": 25000.0, "cash_if_later_resumption": 0.0,
        "split_day_nav": 150000.0,
    }
    assert corrected == {
        "carry_end": 100000.0, "tradable_end": 150000.0,
        "cash_if_no_future_bar": 0.0, "cash_if_later_resumption": 0.0,
        "split_day_nav": 100000.0,
    }


def test_identity_segments_skip_snapshot_exchange_and_reuse():
    rows = [
        # Same ticker same share-class FIGI with CIK flapping and a skipped snapshot: one segment.
        ("AAA", date(2024, 1, 2), "BBG000AAA", "C1", "A Corp", "CS", "XNYS", False),
        ("AAA", date(2024, 2, 1), "BBG000AAA", "C2", "A Corp", "CS", "XNYS", False),
        ("AAA", date(2024, 3, 1), "BBG000AAA", "C1", "A Corp", "CS", "XNYS", False),
        # Exchange change with same identity: one segment.
        ("BBB", date(2024, 1, 2), "BBG000BBB", "C3", "B Corp", "CS", "XNYS", False),
        ("BBB", date(2024, 2, 1), "BBG000BBB", "C3", "B Corp", "CS", "XNAS", False),
        # Missing metadata snapshot inherited (FIGURE null) for same ticker/cik/name.
        ("CCC", date(2024, 1, 2), "BBG000CCC", "C4", "C Corp", "CS", "XNYS", False),
        ("CCC", date(2024, 2, 1), None, "C4", "C Corp", "CS", "XNYS", False),
        ("CCC", date(2024, 3, 1), "BBG000CCC", "C4", "C Corp", "CS", "XNYS", False),
        # Ticker reuse: different FIGI/CIK/name -> two segments.
        ("REUSE", date(2024, 1, 2), "BBG000R1", "CR1", "Old Name", "CS", "XNYS", False),
        ("REUSE", date(2024, 2, 1), "BBG000R2", "CR2", "New Name", "CS", "XNYS", False),
    ]
    df = pl.DataFrame(rows, schema={
        "ticker": pl.String, "as_of_date": pl.Date, "share_class_figi": pl.String,
        "cik": pl.String, "name": pl.String, "security_type": pl.String,
        "primary_exchange": pl.String, "is_when_issued": pl.Boolean,
    }, orient="row").with_columns(pl.lit(None, dtype=pl.String).alias("composite_figi"))
    segments, dated = build_segments(df)
    by_ticker = {}
    for s in segments:
        by_ticker.setdefault(s.ticker, []).append(s)
    assert len(by_ticker["AAA"]) == 1
    assert len(by_ticker["BBB"]) == 1 and by_ticker["BBB"][0].exchanges == {"XNYS", "XNAS"}
    assert len(by_ticker["CCC"]) == 1 and by_ticker["CCC"][0].figi == "BBG000CCC"
    assert len(by_ticker["REUSE"]) == 2
    assert dated.filter(pl.col("ticker") == "AAA")["segment_id"].n_unique() == 1
    assert dated.filter(pl.col("ticker") == "REUSE")["segment_id"].n_unique() == 2


def test_same_id_rename_links_only_with_adjacent_sessions_and_matching_identity():
    sessions = _sessions(8, date(2024, 1, 2))
    old = Segment(0, "OLD", sessions[0], sessions[2], "BBG000SAME", None, ["CIK1"], ["Old Corp"], {"CS"}, {"XNYS"}, False,
                  bar_count=3, first_bar=sessions[0], last_bar=sessions[2])
    new = Segment(1, "NEW", sessions[3], sessions[7], "BBG000SAME", None, ["CIK1"], ["New Corp"], {"CS"}, {"XNYS"}, False,
                  bar_count=5, first_bar=sessions[3], last_bar=sessions[7])
    links, rejected, uf = verified_continuity_links([old, new], sessions)
    assert len(links) == 1 and not rejected
    assert uf.find(0) == uf.find(1)
    assert links[0]["old_ticker"] == "OLD" and links[0]["new_ticker"] == "NEW"

    # Common issuer alone with different share-class FIGI is NOT merged; ticker reuse stays separate.
    other = Segment(2, "OTHER", sessions[3], sessions[7], "BBG000OTHER", None, ["CIK1"], ["Old Corp"], {"CS"}, {"XNYS"}, False,
                    bar_count=5, first_bar=sessions[3], last_bar=sessions[7])
    links2, rejected2, uf2 = verified_continuity_links([old, other], sessions)
    assert not links2 and not rejected2
    assert uf2.find(0) != uf2.find(2)

    # Non-adjacent sessions are not verified continuity.
    gap = Segment(3, "GAP", sessions[4], sessions[7], "BBG000SAME", None, ["CIK1"], ["New Corp"], {"CS"}, {"XNYS"}, False,
                  bar_count=4, first_bar=sessions[4], last_bar=sessions[7])
    links3, rejected3, uf3 = verified_continuity_links([old, gap], sessions)
    assert not links3 and rejected3 and rejected3[0]["reason"] == "non_adjacent_sessions"

    # Conflicting CIK rejects the link.
    conflict = Segment(4, "CONF", sessions[3], sessions[7], "BBG000SAME", None, ["CIK9"], ["New Corp"], {"CS"}, {"XNYS"}, False,
                       bar_count=5, first_bar=sessions[3], last_bar=sessions[7])
    links4, rejected4, uf4 = verified_continuity_links([old, conflict], sessions)
    assert not links4 and rejected4 and rejected4[0]["reason"] == "conflicting_cik"


def test_temporary_halt_and_fixed_order_zero_stress():
    sessions = _sessions(7)
    opens = np.array([[10, 10, np.nan, 10, 10, 10, 10], [10, 10, 10, 10, 10, 10, 10]], dtype=float)
    closes = opens.copy()
    m = _market(opens, closes, sessions, ["A", "B"])
    sched = {sessions[0]: [0, 1]}
    carry = simulate_portfolio(m, sched, start_session=1, end_session=6, portfolio_size=2,
                               weight_per_name=0.5, cost_bps=0.0, record_details=True)
    stress = simulate_portfolio(m, sched, start_session=1, end_session=6, portfolio_size=2,
                                weight_per_name=0.5, cost_bps=0.0, unresolved_policy="zero", record_details=True)
    # day index 1 (session 2) is missing close: carry keeps last mark, stress haircuts recorded holding to zero.
    assert abs(carry["daily_nav_carry"][1] - 100000.0) < 0.01
    assert abs(carry["daily_nav_stress_zero"][1] - 50000.0) < 0.01
    assert abs(carry["daily_nav_carry"][2] - 100000.0) < 0.01
    assert abs(carry["daily_nav_stress_zero"][2] - 100000.0) < 0.01  # restored on resumption
    # Fixed orders/cash are identical under the stress policy; haircut never becomes cash.
    np.testing.assert_allclose(carry["daily_cash"], stress["daily_cash"], rtol=0, atol=1e-9)
    assert carry["fills"] == stress["fills"]
    # Five-way daily reconciliation identity and no negative cash.
    for i in range(len(carry["daily_dates"])):
        total = (carry["daily_cash"][i] + carry["daily_receivables"][i]
                 + carry["daily_tradable_equities"][i] + carry["daily_suspended_equities"][i]
                 + carry["daily_unresolved_claims"][i])
        assert abs(total - carry["daily_nav_carry"][i]) <= 0.01
        assert carry["daily_cash"][i] >= -1e-8
    assert carry["failed_reconciliations"] == 0


def test_split_stale_mark_reciprocal_and_stress_categories():
    sessions = _sessions(5)
    opens = np.array([[10, 10, np.nan, 5, 5]], dtype=float)
    closes = opens.copy()
    m = _market(opens, closes, sessions, ["A"], splits={2: [SplitEvent("s1", 0, 2.0)]})
    res = simulate_portfolio(m, {sessions[0]: [0]}, start_session=1, end_session=4,
                             portfolio_size=1, weight_per_name=1.0, cost_bps=0.0, record_details=True)
    # Day2 split with missing quote: shares double and stale mark halves -> NAV remains $100k.
    assert abs(res["daily_nav_carry"][1] - 100000.0) < 0.01
    assert res["split_stale_mark_adjustments"] == 1
    assert res["daily_nav_stress_zero"][1] == 0.0
    assert abs(res["daily_nav_carry"][2] - 100000.0) < 0.01  # resumed quote restores observed value
    assert abs(res["daily_suspended_equities"][1] - 100000.0) < 0.01
    actions = res["actions_df"]
    assert actions.filter(pl.col("event_type") == "split").height == 1
    assert "stale_mark_adjusted=true" in actions.filter(pl.col("event_type") == "split")["detail"][0].lower()


def test_cash_acquisition_delayed_payment_and_dividend_during_transition():
    sessions = _sessions(7)
    opens = np.ones((3, 7)) * 10.0
    closes = opens.copy()
    # A bought day1; dividend ex day2 payable day4; cash acquisition effective day2 with pay day4; duplicate event listed twice.
    ev = SettlementEvent("cashA", 0, "cash_acquisition", cash_per_share=10.0, pay_session=4,
                         terms="fixture cash acquisition $10/share payable day4")
    m = _market(
        opens, closes, sessions, ["A", "B", "C"],
        dividends={2: [DividendEvent("divA", 0, 1.0, 4)]},
        settlements={2: [ev, ev]},
    )
    sched = {sessions[0]: [0, 1], sessions[1]: [1, 2]}  # second rebalance entry day2
    res = simulate_portfolio(m, sched, start_session=1, end_session=6, portfolio_size=2,
                             weight_per_name=0.5, cost_bps=0.0, record_details=True)
    # Day2: A removed; receivable = 5000 shares * ($1 dividend + $10 claim) = $55,000; no cash for C purchase.
    assert abs(res["daily_receivables"][1] - 55000.0) < 0.01
    assert abs(res["daily_cash"][1]) < 1e-8
    assert res["daily_positions_count"][1] == 1  # B only; old A converted to claim
    assert res["settlement_events_applied"] == 1  # duplicate event id applied once
    actions = res["actions_df"]
    assert actions.filter(pl.col("event_type") == "cash_acquisition_claim").height == 1
    assert actions.filter(pl.col("event_type") == "dividend_accrual").height == 1
    assert actions.filter(pl.col("event_type") == "stock_acquisition_conversion").height == 0
    # Receivable cannot fund trades on day2: C should not be bought on day2.
    buys_day2 = res["fills_df"].filter((pl.col("trade_date") == sessions[2]) & (pl.col("side") == "buy"))
    assert buys_day2.height == 0
    assert res["skipped_fills"] >= 1
    # On day4 the receivable is released to spendable cash.
    assert abs(res["daily_cash"][3] - 55000.0) < 0.01
    assert abs(res["daily_receivables"][3]) < 0.01
    # Daily classification remains reconciled.
    assert res["failed_reconciliations"] == 0


def test_stock_acquisition_combines_holdings_and_bankruptcy_cancellation():
    sessions = _sessions(5)
    opens = np.ones((4, 5)) * 10.0
    closes = opens.copy()
    # Initial portfolio holds OLD and S; acquisition converts OLD into S at ratio 0.5 (combine, no duplicate).
    ev = SettlementEvent("stockA", 0, "stock_acquisition", stock_ratio=0.5, new_asset=1,
                         terms="fixture 0.5 successor share per old share")
    m = _market(opens, closes, sessions, ["OLD", "S", "B", "C"], settlements={2: [ev]})
    res = simulate_portfolio(m, {sessions[0]: [0, 1]}, start_session=1, end_session=4,
                             portfolio_size=2, weight_per_name=0.5, cost_bps=0.0, record_details=True)
    actions = res["actions_df"]
    conv = actions.filter(pl.col("event_type") == "stock_acquisition_conversion")
    assert conv.height == 1
    assert res["stock_conversions"] == 1
    assert res["daily_positions_count"][1] == 1
    # Replay positions shows one combined successor holding and no old asset.
    positions, _ = replay_positions_correct(m, res["fills_df"], res["actions_df"], start_session=1, end_session=4)
    assert 0 not in positions[1] and 1 in positions[1]
    assert positions[1][1] > 5000.0 + 5000.0 * 0.5 - 1.0  # existing + converted
    assert res["failed_reconciliations"] == 0

    # Successor not in current target set follows original exit rule (pending exit at next valid open).
    ev_exit = SettlementEvent("stockA2", 0, "stock_acquisition", stock_ratio=1.0, new_asset=3,
                              terms="fixture 1:1 successor exit rule")
    m2 = _market(opens, closes, sessions, ["OLD", "B", "S", "C"],
                 settlements={2: [ev_exit]})
    res2 = simulate_portfolio(m2, {sessions[0]: [0, 1]}, start_session=1, end_session=4,
                              portfolio_size=2, weight_per_name=0.5, cost_bps=0.0, record_details=True)
    assert res2["fills_df"].filter((pl.col("asset_id") == 3) & (pl.col("side") == "sell")).height == 1
    assert res2["stock_conversions"] == 1

    # Verified bankruptcy cancellation removes shares and writes off at documented extinguishment (zero value).
    ev_bank = SettlementEvent("bankA", 0, "bankruptcy_cancellation", terms="fixture verified cancellation")
    m3 = _market(opens, closes, sessions, ["A", "B", "C", "D"], settlements={2: [ev_bank]})
    res3 = simulate_portfolio(m3, {sessions[0]: [0, 1]}, start_session=1, end_session=4,
                              portfolio_size=2, weight_per_name=0.5, cost_bps=0.0, record_details=True)
    assert res3["extinguishments"] == 1
    assert abs(res3["daily_nav_carry"][1] - 50000.0) < 0.01  # half portfolio written off
    assert res3["actions_df"].filter(pl.col("event_type") == "extinguishment").height == 1
    assert res3["fills_df"].filter((pl.col("asset_id") == 0) & (pl.col("side") == "sell")).height == 0  # no stale sale


def test_dividend_during_transition_and_independent_ledger_reconciliation():
    sessions = _sessions(6)
    opens = np.ones((3, 6)) * 10.0
    closes = opens.copy()
    ev = SettlementEvent("stockD", 0, "stock_acquisition", stock_ratio=2.0, new_asset=1,
                         terms="fixture 2:1 stock acquisition")
    m = _market(opens, closes, sessions, ["OLD", "NEW", "B"],
                splits={3: [SplitEvent("s3", 1, 1.5)]},
                dividends={2: [DividendEvent("dOld", 0, 0.5, 4)], 3: [DividendEvent("dNew", 1, 0.2, 5)]},
                settlements={2: [ev]})
    res = simulate_portfolio(m, {sessions[0]: [0, 1]}, start_session=1, end_session=5,
                             portfolio_size=2, weight_per_name=0.5, cost_bps=10.0, record_details=True)
    rec = reconcile_corrected_ledger(
        m, res["fills_df"], res["actions_df"], start_session=1, end_session=5,
        starting_capital=100000.0, cost_bps=10.0,
        expected_nav_carry=res["daily_nav_carry"], expected_nav_stress=res["daily_nav_stress_zero"],
    )
    assert rec["passed"], rec["issues"]
    assert rec["max_abs_nav_difference_carry"] < 0.01
    assert rec["max_abs_nav_difference_stress"] < 0.01
    # Dividend accrued on OLD before conversion survives conversion and pays on day4.
    accruals = res["actions_df"].filter(pl.col("event_type") == "dividend_accrual")
    assert accruals.filter(pl.col("asset_id") == 0).height == 1
    assert accruals.filter(pl.col("asset_id") == 1).height == 1


def test_future_data_invariance_orders_cash_holdings():
    sessions = _sessions(7)
    base_opens = np.ones((3, 7)) * 10.0
    base_closes = base_opens.copy()
    base = _market(base_opens, base_closes, sessions, ["A", "B", "C"])
    alt_opens = base_opens.copy(); alt_closes = base_closes.copy()
    # Change prices/actions only after cutoff session 3.
    alt_opens[0, 4:] = 12.0
    alt_opens[1, 4:] = 8.0
    alt_opens[2, 4:] = 20.0
    alt_closes[:, 4:] = alt_opens[:, 4:]
    alt = _market(alt_opens, alt_closes, sessions, ["A", "B", "C"],
                  splits={5: [SplitEvent("future_split", 1, 2.0)]},
                  settlements={5: [SettlementEvent("future_cash", 0, "cash_acquisition", cash_per_share=9.0, pay_session=6)]})
    sched = {sessions[0]: [0, 1], sessions[1]: [1, 2]}
    r1 = simulate_portfolio(base, sched, start_session=1, end_session=6, portfolio_size=2,
                            weight_per_name=0.5, cost_bps=10.0, record_details=True)
    r2 = simulate_portfolio(alt, sched, start_session=1, end_session=6, portfolio_size=2,
                            weight_per_name=0.5, cost_bps=10.0, record_details=True)
    cutoff = sessions[3]
    f1 = r1["fills_df"].filter(pl.col("trade_date") <= cutoff).sort(["trade_date", "asset_id", "side"])
    f2 = r2["fills_df"].filter(pl.col("trade_date") <= cutoff).sort(["trade_date", "asset_id", "side"])
    assert f1.select(["trade_date", "asset_id", "side", "quantity", "price"]).equals(
        f2.select(["trade_date", "asset_id", "side", "quantity", "price"])
    )
    o1 = r1["orders_df"].filter(pl.col("trade_date") <= cutoff).sort(["trade_date", "asset_id", "side"])
    o2 = r2["orders_df"].filter(pl.col("trade_date") <= cutoff).sort(["trade_date", "asset_id", "side"])
    assert o1.select(["trade_date", "asset_id", "side", "filled_notional", "status"]).equals(
        o2.select(["trade_date", "asset_id", "side", "filled_notional", "status"])
    )
    np.testing.assert_allclose(r1["daily_cash"][:3], r2["daily_cash"][:3], rtol=0, atol=1e-9)
    p1, _ = replay_positions_correct(base, r1["fills_df"], r1["actions_df"], start_session=1, end_session=6)
    p2, _ = replay_positions_correct(alt, r2["fills_df"], r2["actions_df"], start_session=1, end_session=6)
    assert p1[:3] == p2[:3]


def test_future_price_change_does_not_alter_earlier_candidate_ranks():
    # Causal feature window ending at t; any change after t must leave features/rank unchanged.
    n_assets, n_sessions = 12, 280
    rng = np.random.default_rng(7)
    closes = 50.0 * np.cumprod(1.0 + rng.normal(0.0002, 0.012, size=(n_assets, n_sessions)), axis=1)
    volumes = np.full((n_assets, n_sessions), 2_000_000.0)
    split = np.ones_like(closes)
    assets = np.arange(n_assets)
    t = 265
    f1 = compute_signal_features(closes, volumes, split, assets, t)
    alt = closes.copy()
    alt[:, t + 1 :] *= 3.0
    f2 = compute_signal_features(alt, volumes, split, assets, t)
    for key in ("mom_12_1", "mom_6_1", "return_21", "return_63", "return_126", "avg_dollar_volume_20d"):
        np.testing.assert_array_equal(f1[key], f2[key])
    order1 = sorted(range(n_assets), key=lambda i: (-f1["mom_12_1"][i], i))
    order2 = sorted(range(n_assets), key=lambda i: (-f2["mom_12_1"][i], i))
    assert order1 == order2
