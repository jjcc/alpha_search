from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sys

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.as07.common import load_config, resolve_path
from experiments.as07.core import (
    build_rule_selections,
    compute_interval_slot_returns,
    continuous_spy_account,
    load_panel,
)


def _sessions(n: int = 8) -> list[date]:
    out = []
    d = date(2024, 1, 2)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _synthetic_panel(
    sessions: list[date],
    opens: np.ndarray,
    closes: np.ndarray,
    *,
    tickers: list[str] | None = None,
    splits_by_session: dict | None = None,
    dividends_by_ex_session: dict | None = None,
) -> dict:
    A, T = opens.shape
    if tickers is None:
        tickers = [chr(65 + i) for i in range(A)]
    split_rows = []
    for s, evs in (splits_by_session or {}).items():
        for a, ratio in evs:
            split_rows.append({"asset_id": a, "session_index": s, "ratio": ratio})
    splits_clean = pl.DataFrame(split_rows) if split_rows else pl.DataFrame(
        schema={"asset_id": pl.Int64, "session_index": pl.Int64, "ratio": pl.Float64}
    )
    return {
        "sessions": sessions, "opens": np.asarray(opens, dtype=float), "closes": np.asarray(closes, dtype=float),
        "T": T, "A": A, "assets": pl.DataFrame({"ticker": tickers, "asset_id": list(range(A))}),
        "splits_clean": splits_clean,
        "splits_by_session": splits_by_session or {},
        "dividends_by_ex_session": dividends_by_ex_session or {},
        "spinoffs_by_session": {},
    }


def _config(tmp_rules: list[str] | None = None):
    return {
        "rules": tmp_rules or ["R"],
        "costs_bps_per_side": {"zero": 0.0, "primary": 10.0, "stress": 25.0},
    }


def _run_slot(panel, config, interval, selected_by_rule, diagnostics=False):
    sd = interval["signal_date"]
    selections = {
        "intervals": [interval],
        "population": {sd: list(range(panel["A"]))},
        "selections": {r: {sd: list(v)} for r, v in selected_by_rule.items()},
    }
    return compute_interval_slot_returns(panel, config, selections, diagnostics=diagnostics)


def test_timing_split_dividend_costs_and_missing_exit_stress_to_cents():
    sessions = _sessions(8)
    # A enters session 1 at 10, splits 2:1 into session 2, pays $1 dividend ex session 2, exits session 3 at 5.
    opens = np.array([[10.0, 10.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0]])
    closes = opens.copy()
    panel = _synthetic_panel(
        sessions, opens, closes,
        splits_by_session={2: [(0, 2.0)]},
        dividends_by_ex_session={2: [(0, 1.0)]},
    )
    interval = {
        "period_index": 0, "signal_date": sessions[0], "entry_session": 1,
        "entry_date": sessions[1], "exit_session": 3, "exit_date": sessions[3],
        "exit_type": "next_rebalance_open", "partial": False,
    }
    cfg = _config()
    out = _run_slot(panel, cfg, interval, {"R": [0]}, diagnostics=True)
    # 10 bp: notional=1000/1.001, qty=notional/10, split shares=2*qty,
    # dividend=shares*1, exit net=shares*5*(1-0.001), ending value = div + exit net.
    notional = 1000.0 / 1.001
    qty = notional / 10.0 * 2.0
    ending = qty * 1.0 + qty * 5.0 * (1.0 - 0.001)
    expected_ret = ending / 1000.0 - 1.0
    assert abs(out["rules"]["R"]["base_10bp"][0] - expected_ret) < 1e-12
    # 0 bp ending is exactly 1000 + 200 dividend = 1200 -> 20% return.
    assert abs(out["rules"]["R"]["base_0bp"][0] - 0.20) < 1e-12
    # 25 bp cost matches hand formula.
    notional25 = 1000.0 / 1.0025
    qty25 = notional25 / 10.0 * 2.0
    ending25 = qty25 + qty25 * 5.0 * (1.0 - 0.0025)
    assert abs(out["rules"]["R"]["base_25bp"][0] - (ending25 / 1000.0 - 1.0)) < 1e-12
    assert out["cases"] == []
    assert out["daily_stats"]["R"]["day_count"] == 2  # sessions 1 and 2 before session-3 open exit
    assert out["daily_stats"]["R"]["worst_cohort_dd"] <= 0.0

    # Dividend ex-date equal to entry open is NOT entitled.
    opens2 = np.full((1, 8), 5.0)
    closes2 = opens2.copy()
    panel2 = _synthetic_panel(sessions, opens2, closes2, dividends_by_ex_session={2: [(0, 1.0)]})
    interval2 = dict(interval, entry_session=2, entry_date=sessions[2], exit_session=3, exit_date=sessions[3])
    out2 = _run_slot(panel2, cfg, interval2, {"R": [0]})
    assert abs(out2["rules"]["R"]["base_0bp"][0] - 0.0) < 1e-12

    # Missing exit: last valid close strictly before exit is used in base; stress zeroes the claim.
    opens3 = np.array([[10.0, 10.0, 10.0, np.nan, np.nan, 10.0, 10.0, 10.0]])
    closes3 = np.array([[10.0, 9.0, 8.0, np.nan, np.nan, np.nan, np.nan, np.nan]])
    panel3 = _synthetic_panel(sessions, opens3, closes3)
    interval3 = dict(interval, exit_session=4, exit_date=sessions[4])
    out3 = _run_slot(panel3, cfg, interval3, {"R": [0]})
    # Base: qty=100 at 0bp, mark=8 -> 800, return -20%; stress: equity zero -> -100%.
    assert abs(out3["rules"]["R"]["base_0bp"][0] - (-0.20)) < 1e-12
    assert abs(out3["rules"]["R"]["stress_0bp"][0] - (-1.0)) < 1e-12
    assert out3["missing_exit_count"] == 1
    assert out3["cases"][0]["issue"] == "missing_exit"
    assert abs(out3["cases"][0]["base_value"] - 1000.0 / 1.001 * 0.8) < 1e-9

    # Missing entry leaves $1,000 cash, zero return under both policies.
    opens4 = np.array([[10.0, np.nan, 10.0, 10.0, 10.0, 10.0, 10.0, 10.0]])
    closes4 = opens4.copy()
    panel4 = _synthetic_panel(sessions, opens4, closes4)
    out4 = _run_slot(panel4, cfg, interval, {"R": [0]})
    assert out4["rules"]["R"]["base_10bp"][0] == 0.0
    assert out4["rules"]["R"]["stress_10bp"][0] == 0.0
    assert out4["missing_entry_count"] == 1
    assert out4["cases"][0]["issue"] == "missing_entry"

    # First-day/cohort loss is marked in the within-cohort drawdown path.
    opens5 = np.array([[10.0, 10.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0]])
    closes5 = np.array([[10.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0]])
    panel5 = _synthetic_panel(sessions, opens5, closes5)
    out5 = _run_slot(panel5, cfg, interval, {"R": [0]}, diagnostics=True)
    assert out5["rules"]["R"]["base_0bp"][0] < -0.49
    assert out5["daily_stats"]["R"]["worst_cohort_dd"] < -0.49


def test_future_mutation_does_not_change_earlier_interval_or_ranking():
    # Interval invariance: mutate all prices/actions after exit session.
    sessions = _sessions(8)
    opens = np.array([[10.0] * 8])
    closes = np.array([[10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0]])
    panel1 = _synthetic_panel(sessions, opens, closes)
    interval = {
        "period_index": 0, "signal_date": sessions[0], "entry_session": 1,
        "entry_date": sessions[1], "exit_session": 3, "exit_date": sessions[3],
        "exit_type": "next_rebalance_open", "partial": False,
    }
    cfg = _config()
    r1 = _run_slot(panel1, cfg, interval, {"R": [0]})
    opens_m = opens.copy()
    closes_m = closes.copy()
    opens_m[:, 4:] *= 10.0
    closes_m[:, 4:] *= 10.0
    panel2 = _synthetic_panel(sessions, opens_m, closes_m)
    r2 = _run_slot(panel2, cfg, interval, {"R": [0]})
    assert r1["rules"]["R"]["base_10bp"][0] == r2["rules"]["R"]["base_10bp"][0]

    # Ranking/scores invariance: mutate splits/closes after the signal session.
    T = 70
    ss = _sessions(T)
    A = 3
    base_closes = np.full((A, T), 10.0)
    base_closes[1] *= 1.10
    base_closes[2] *= 0.90
    # Add variation in the recent window for lowvol.
    rng = np.random.default_rng(1)
    base_closes *= (1.0 + rng.normal(0, 0.001, size=base_closes.shape)).cumprod(axis=1)
    base_closes[0] = 10.0
    base_closes[1] = 12.0
    base_closes[2] = 8.0
    opens_syn = base_closes.copy()
    signal_d = ss[65]
    end_d = ss[-1]
    candidates = pl.DataFrame({
        "signal_date": [signal_d] * 3,
        "eligible": [True] * 3,
        "asset_id": [0, 1, 2],
        "ticker": ["A", "B", "C"],
        "stable_id": ["SA", "SB", "SC"],
        "mom_12_1": [0.1, 0.2, 0.15],
        "mom_6_1": [0.1, 0.2, 0.15],
        "return_21": [0.05, -0.02, 0.01],
        "avg_dollar_volume_20d": [1e8, 2e8, 1.5e8],
    })
    primary = pl.DataFrame({"signal_date": [signal_d], "rank": [1], "asset_id": [1]})
    base_cfg = {
        "rules": ["M12", "M6", "REV", "LOWVOL", "PULLBACK", "LIQUID"],
        "signal": {"portfolio_size": 1, "lowvol_return_window": 63},
        "dates": {"first_entry_open": str(ss[66]), "end": str(end_d)},
    }
    p1 = {
        "sessions": ss, "s_idx": {d: i for i, d in enumerate(ss)}, "T": T, "A": A,
        "opens": opens_syn, "closes": base_closes, "candidates": candidates,
        "primary_selections": primary, "splits_by_session": {},
    }
    sel1 = build_rule_selections(p1, base_cfg)
    assert not sel1["m12_mismatches"]
    closes_mut = base_closes.copy()
    closes_mut[:, 66:] *= 100.0
    p2 = dict(p1)
    p2["closes"] = closes_mut
    sel2 = build_rule_selections(p2, base_cfg)
    for rule in base_cfg["rules"]:
        assert sel1["selections"][rule][signal_d] == sel2["selections"][rule][signal_d]


def test_real_panel_m12_match_spy_reconciliation_and_no_missing_lowvol():
    cfg = load_config("config/as07_rank_screen_v1.json")
    if not resolve_path(cfg, "as05_run_dir").exists():
        return
    panel = load_panel(cfg)
    assert not panel.get("blockers")
    assert panel["passed"], panel.get("issues")
    sel = build_rule_selections(panel, cfg)
    assert len(sel["m12_mismatches"]) == 0
    assert sel["lowvol_missing"] == 0
    spy = continuous_spy_account(panel, cfg, 10.0)
    assert abs(spy["ending_nav"] - 195733.18) <= 0.01
    assert abs(spy["cagr"] - 0.11961769788679333) < 1e-9
    assert abs(spy["max_drawdown_signed"] - (-0.2412162123488487)) < 1e-9
