"""AS05R attribution economics, diagnostics and decision logic."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, UTC
import json
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import object_hash, public_config, resolve_path, write_json
from .portfolio import simulate_benchmark, simulate_portfolio


def _year_metrics(dates: list[date], nav: np.ndarray, sessions: list[date], start_session: int, end_session: int) -> list[dict[str, Any]]:
    starting_capital = float(nav[0]) if False else None
    years = sorted({d.year for d in dates})
    rows = []
    start_date = sessions[start_session]
    end_date = sessions[end_session]
    for y in years:
        idx = [i for i, d in enumerate(dates) if d.year == y]
        if not idx:
            continue
        base = float(nav[idx[0] - 1]) if idx[0] > 0 else float(nav[0] / (nav[idx[0]] / 100000.0)) if False else None
        # Caller supplies starting capital separately; this helper is replaced by compute_metrics below.
    return rows


def compute_metrics(
    result: Mapping[str, Any],
    config: Mapping[str, Any],
    sessions: list[date],
    *,
    start_session: int,
    end_session: int,
    starting_capital: float | None = None,
    nav_override: np.ndarray | None = None,
    spy_nav: np.ndarray | None = None,
) -> dict[str, Any]:
    cap = float(starting_capital if starting_capital is not None else result.get("starting_capital", config["portfolio"]["starting_capital"]))
    nav = np.asarray(nav_override if nav_override is not None else result["daily_nav"], dtype=np.float64)
    dates = list(result["daily_dates"])
    if len(nav) != len(dates) or len(nav) == 0:
        raise ValueError("NAV path length mismatch")
    total_return = float(nav[-1] / cap - 1.0)
    elapsed_days = (dates[-1] - dates[0]).days + 1
    cagr = float((1.0 + total_return) ** (365.25 / elapsed_days) - 1.0) if total_return > -1.0 else -1.0
    daily_returns = np.diff(np.r_[cap, nav]) / np.r_[cap, nav][:-1]
    vol = float(np.std(daily_returns, ddof=1) * math.sqrt(252)) if len(daily_returns) > 1 else 0.0
    sharpe = float(np.mean(daily_returns) / np.std(daily_returns, ddof=1) * math.sqrt(252)) if len(daily_returns) > 1 and np.std(daily_returns, ddof=1) > 0 else 0.0
    peaks = np.maximum.accumulate(np.r_[cap, nav])[1:]
    max_dd = float(np.min(nav / peaks - 1.0))
    # Calendar-year decomposition with partial final year flagged.
    year_rows = []
    for y in sorted({d.year for d in dates}):
        idx = [i for i, d in enumerate(dates) if d.year == y]
        if not idx:
            continue
        y_start = float(nav[idx[0] - 1]) if idx[0] > 0 else cap
        y_end = float(nav[idx[-1]])
        partial = False
        if y == dates[-1].year and (dates[idx[-1]].month != 12 or dates[idx[-1]].day != 31):
            partial = True
        if y == dates[0].year:
            first_global = next((x for x in sessions if x.year == y), dates[0])
            if dates[0] != first_global:
                partial = True
        year_rows.append({"year": y, "return": float(y_end / y_start - 1.0), "partial": partial, "start_nav": y_start, "end_nav": y_end})
    worst_year = min(year_rows, key=lambda r: r["return"]) if year_rows else None
    def arr(key: str, default: float = 0.0) -> np.ndarray:
        if f"daily_{key}" in result:
            return np.asarray(result[f"daily_{key}"], dtype=np.float64)
        if key in result:
            return np.asarray(result[key], dtype=np.float64)
        return np.full(len(dates), default, dtype=np.float64)
    cash = arr("cash")
    receivables = arr("receivables")
    invested = arr("invested_value")
    tradable_val = arr("tradable_value")
    tradable_eq = arr("tradable_equities")
    suspended_eq = arr("suspended_equities")
    unresolved_claims = arr("unresolved_claims")
    unresolved_total = arr("unresolved_total_value")
    locked_val = arr("locked_value")
    positions = arr("positions_count")
    reserved_slots = arr("reserved_slots")
    missing_close_count = arr("missing_close_count")
    synthetic = arr("synthetic_cash_credited")
    denom = np.where(np.abs(nav) > 1e-12, nav, 1.0)
    annual_notional = result.get("annual_gross_traded_notional", {})
    annual_ratios = {}
    for y in sorted({d.year for d in dates}):
        idx = [i for i, d in enumerate(dates) if d.year == y]
        if idx:
            mean_nav = float(np.mean(nav[idx]))
            annual_ratios[str(y)] = float(annual_notional.get(str(y), 0.0) / mean_nav) if mean_nav else 0.0
    beta = None; corr = None
    if spy_nav is not None and len(spy_nav) == len(nav):
        r_s = np.diff(np.r_[cap, nav]) / np.r_[cap, nav][:-1]
        r_b = np.diff(np.r_[cap, spy_nav]) / np.r_[cap, spy_nav][:-1]
        var_b = float(np.var(r_b, ddof=1))
        if var_b > 0:
            beta = float(np.cov(r_s, r_b, ddof=1)[0, 1] / var_b)
            corr = float(np.corrcoef(r_s, r_b)[0, 1])
    metrics = {
        "label": result.get("label"), "mode": result.get("mode"),
        "diagnostic_mode": result.get("diagnostic_mode", "none"),
        "cost_bps": float(result.get("cost_bps", 0.0)),
        "start_date": str(dates[0]), "end_date": str(dates[-1]),
        "elapsed_days": int(elapsed_days), "starting_capital": cap,
        "ending_nav": float(nav[-1]), "total_return": total_return, "cagr": cagr,
        "annualized_volatility": vol, "sharpe_zero_rf": sharpe,
        "max_drawdown_signed": max_dd, "max_drawdown_abs": abs(max_dd),
        "annual_returns": year_rows, "worst_year": worst_year,
        "beta_vs_spy": beta, "correlation_vs_spy": corr,
        "mean_invested_exposure": float(np.mean(invested / denom)),
        "mean_tradable_exposure": float(np.mean((tradable_val if np.any(tradable_val) else tradable_eq) / denom)),
        "mean_idle_cash_fraction": float(np.mean(cash / denom)),
        "mean_cash_and_receivables_fraction": float(np.mean((cash + receivables) / denom)),
        "mean_locked_exposure": float(np.mean(locked_val / denom)),
        "mean_unresolved_exposure": float(np.mean(unresolved_total / denom)),
        "mean_unresolved_claims_exposure": float(np.mean(unresolved_claims / denom)),
        "mean_suspended_exposure": float(np.mean(suspended_eq / denom)),
        "mean_positions": float(np.mean(positions)),
        "mean_reserved_slots": float(np.mean(reserved_slots)),
        "mean_missing_close_count": float(np.mean(missing_close_count)),
        "ending_cash": float(cash[-1]) if len(cash) else 0.0,
        "ending_receivables": float(receivables[-1]) if len(receivables) else 0.0,
        "ending_tradable_equities": float((tradable_val if np.any(tradable_val) else tradable_eq)[-1]) if len(dates) else 0.0,
        "ending_suspended_equities": float(suspended_eq[-1]) if len(suspended_eq) else 0.0,
        "ending_unresolved_claims": float(unresolved_claims[-1]) if len(unresolved_claims) else 0.0,
        "ending_unresolved_value": float(unresolved_total[-1]) if len(unresolved_total) else 0.0,
        "ending_locked_value": float(locked_val[-1]) if len(locked_val) else 0.0,
        "ending_positions": int(positions[-1]) if len(positions) else 0,
        "ending_synthetic_cash_credited": float(synthetic[-1]) if len(synthetic) else 0.0,
        "unresolved_ending_fraction_of_nav": float(unresolved_total[-1] / nav[-1]) if abs(nav[-1]) > 1e-12 else None,
        "unresolved_claims_ending_fraction_of_nav": float(unresolved_claims[-1] / nav[-1]) if abs(nav[-1]) > 1e-12 else None,
        "annual_gross_traded_notional_over_mean_nav": annual_ratios,
        "mean_annual_turnover": float(np.mean(list(annual_ratios.values()))) if annual_ratios else 0.0,
        "total_gross_traded_notional": float(result.get("buy_notional", 0.0) + result.get("sell_notional", 0.0)),
        "gross_buy_notional": float(result.get("buy_notional", 0.0)),
        "gross_sell_notional": float(result.get("sell_notional", 0.0)),
        "costs_dollars": float(result.get("fees", 0.0)),
        "costs_by_year": result.get("annual_costs", {}),
        "dividends_accrued": float(result.get("dividends_accrued", 0.0)),
        "dividends_paid": float(result.get("dividends_paid", 0.0)),
        "total_fills": int(result.get("fills", 0)),
        "buys": int(result.get("buys", 0)), "sells": int(result.get("sells", 0)),
        "missing_trades": int(result.get("missing_entries", 0)),
        "skipped_fills": int(result.get("skipped_fills", 0)),
        "partial_fills": int(result.get("partial_fills", 0)),
        "locked_events": int(result.get("locked_events", 0)),
        "stale_mark_events": int(result.get("stale_mark_events", 0)),
        "terminal_events": int(result.get("terminal_events", 0)),
        "split_stale_mark_adjustments": int(result.get("split_stale_mark_adjustments", 0)),
        "settlement_events_applied": int(result.get("settlement_events_applied", 0)),
        "stock_conversions": int(result.get("stock_conversions", 0)),
        "extinguishments": int(result.get("extinguishments", 0)),
        "isolated_claims_events": int(result.get("isolated_claims_events", 0)),
        "hypothetical_settlements": int(result.get("hypothetical_settlements", 0)),
        "synthetic_cash_credited": float(result.get("synthetic_cash_credited", 0.0)),
        "daily_reconciliations": int(result.get("daily_reconciliations", 0)),
        "failed_reconciliations": int(result.get("failed_reconciliations", 0)),
    }
    # Compatibility aliases used by the report and decision record.
    metrics["ending_unresolved_fraction_of_nav"] = metrics["unresolved_ending_fraction_of_nav"]
    metrics["ending_unresolved_claims_fraction_of_nav"] = metrics["unresolved_claims_ending_fraction_of_nav"]
    return metrics


def classify_stage_a(metrics: Mapping[str, Any], spy_metrics: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    gates = config["gates"]
    full_years = [r for r in metrics["annual_returns"] if not r["partial"]]
    gap_points = (metrics["cagr"] - spy_metrics["cagr"]) * 100.0
    d_points = (metrics["max_drawdown_abs"] - spy_metrics["max_drawdown_abs"]) * 100.0
    net_cagr = metrics["cagr"]
    archive = (
        net_cagr <= float(gates["archive_if_net_cagr_le"])
        or gap_points < float(gates["archive_if_gap_lt_points"])
        or (bool(gates.get("archive_if_gap_le_zero_and_drawdown_ge_zero", True)) and gap_points <= 0.0 and d_points >= 0.0)
    )
    if len(full_years) < int(gates["minimum_full_calendar_years"]):
        classification = "INCONCLUSIVE"
    elif archive:
        classification = "ARCHIVE_EARLY"
    else:
        classification = "RUN_STAGE_B"
    return {
        "classification": classification,
        "net_cagr": net_cagr, "spy_cagr": spy_metrics["cagr"],
        "G_points": gap_points, "D_points": d_points,
        "full_calendar_years": len(full_years),
        "partial_years": [r["year"] for r in metrics["annual_returns"] if r["partial"]],
        "archive_flags": {
            "net_cagr_le_zero": bool(net_cagr <= float(gates["archive_if_net_cagr_le"])),
            "G_lt_minus_two": bool(gap_points < float(gates["archive_if_gap_lt_points"])),
            "G_le_zero_and_D_ge_zero": bool(gap_points <= 0.0 and d_points >= 0.0),
        },
    }


def slice_2024(dates: list[date], nav_s: np.ndarray, nav_b: np.ndarray, starting_capital: float) -> dict[str, Any]:
    prior = [i for i, d in enumerate(dates) if d.year < 2024]
    current = [i for i, d in enumerate(dates) if d.year == 2024]
    if not current:
        return {"available": False}
    base_s = float(nav_s[prior[-1]]) if prior else starting_capital
    base_b = float(nav_b[prior[-1]]) if prior else starting_capital
    end_s, end_b = float(nav_s[current[-1]]), float(nav_b[current[-1]])
    seq_s = np.r_[base_s, nav_s[current]]
    seq_b = np.r_[base_b, nav_b[current]]
    dd_s = float(np.min(seq_s / np.maximum.accumulate(seq_s) - 1.0))
    dd_b = float(np.min(seq_b / np.maximum.accumulate(seq_b) - 1.0))
    return {
        "available": True, "start_date": str(dates[current[0]]), "end_date": str(dates[current[-1]]),
        "base_strategy_nav": base_s, "base_spy_nav": base_b,
        "strategy_return": float(end_s / base_s - 1.0), "spy_return": float(end_b / base_b - 1.0),
        "strategy_max_drawdown": dd_s, "spy_max_drawdown": dd_b,
    }


def compute_frozen_row1_metrics(
    config: Mapping[str, Any],
    frozen_data: Mapping[str, Any],
    inventory_result: Mapping[str, Any],
) -> dict[str, Any]:
    """Metrics for the frozen AS05 carry row, using saved daily equity + summary + replay positions."""
    run_dir = frozen_data["run_dir"]
    summary = json.loads((run_dir / "summary.json").read_text())
    sm = summary["stage_a"]["policies"]["carry"]["10bp"]
    p = dict(sm["primary"]); s = dict(sm["spy"])
    daily = pl.read_parquet(run_dir / "stage_a" / "daily_carry_10bp.parquet")
    prim = daily.filter(pl.col("series") == "primary").sort("trade_date")
    spy = daily.filter(pl.col("series") == "spy").sort("trade_date")
    dates = prim["trade_date"].to_list()
    nav = prim["nav"].to_numpy().astype(float)
    spy_nav = spy["nav"].to_numpy().astype(float)
    cap = float(config["portfolio"]["starting_capital"])
    # Reconstruct daily tradable exposure and positions from replayed holdings.
    pos_list = inventory_result["positions"]
    sessions = frozen_data["sessions"]
    start_session = sessions.index(dates[0]); end_session = sessions.index(dates[-1])
    market = frozen_data["market"]
    tradable_frac = []
    tradable_values = []
    positions_count = []
    for idx, t in enumerate(range(start_session, end_session + 1)):
        pos = pos_list[idx]
        positions_count.append(len(pos))
        tv = 0.0
        for a, qty in pos.items():
            if np.isfinite(market.opens[a, t]) and market.opens[a, t] > 0 and np.isfinite(market.closes[a, t]) and market.closes[a, t] > 0:
                tv += qty * float(market.closes[a, t])
        tradable_values.append(tv)
        tradable_frac.append(tv / float(nav[idx]) if abs(nav[idx]) > 1e-12 else 0.0)
    unresolved_series = prim["unresolved_value"].to_numpy().astype(float)
    base = compute_metrics(
        {
            "label": "frozen_as05_carry", "mode": "frozen_fixed", "cost_bps": 10.0,
            "daily_dates": np.array(dates, dtype=object), "daily_nav": nav,
            "daily_cash": prim["cash"].to_numpy().astype(float),
            "daily_receivables": prim["receivables"].to_numpy().astype(float),
            "daily_invested_value": prim["invested_value"].to_numpy().astype(float),
            "daily_tradable_value": np.array(tradable_values, dtype=float),
            "daily_tradable_equities": np.array(tradable_values, dtype=float),
            "daily_locked_value": prim["locked_value"].to_numpy().astype(float),
            "daily_unresolved_value": unresolved_series,
            "daily_unresolved_claims": unresolved_series,
            "daily_unresolved_total_value": unresolved_series,
            "daily_suspended_equities": np.zeros(len(dates), dtype=float),
            "daily_positions_count": np.array(positions_count, dtype=float),
            "daily_cash_fraction": np.array(prim["cash"].to_numpy().astype(float) / np.where(np.abs(nav) > 1e-12, nav, 1.0)),
            "annual_gross_traded_notional": p.get("annual_gross_traded_notional_over_mean_nav", {}),
            "buy_notional": p.get("gross_buy_notional", 0.0), "sell_notional": p.get("gross_sell_notional", 0.0),
            "fees": p.get("costs_dollars", 0.0), "dividends_accrued": p.get("dividends_accrued", 0.0),
            "dividends_paid": p.get("dividends_paid", 0.0), "fills": p.get("total_fills", 0),
            "buys": p.get("buys", 0), "sells": p.get("sells", 0),
            "missing_entries": p.get("missing_trades", 0), "skipped_fills": p.get("skipped_fills", 0),
            "partial_fills": p.get("partial_fills", 0), "locked_events": p.get("locked_events", 0),
            "stale_mark_events": p.get("stale_mark_events", 0), "terminal_events": p.get("terminal_events", 0),
            "split_stale_mark_adjustments": 0,
        },
        config, sessions, start_session=start_session, end_session=end_session,
        starting_capital=cap, spy_nav=spy_nav,
    )
    # Fill metrics only present in frozen summary/daily layout.
    base["mean_tradable_exposure"] = float(np.mean(tradable_frac))
    base["mean_positions"] = float(np.mean(positions_count))
    base["mean_unresolved_exposure"] = float(np.mean(unresolved_series / np.where(np.abs(nav) > 1e-12, nav, 1.0)))
    base["ending_unresolved_value"] = float(unresolved_series[-1])
    frac = float(unresolved_series[-1] / nav[-1]) if abs(nav[-1]) > 1e-12 else None
    base["unresolved_ending_fraction_of_nav"] = frac
    base["ending_unresolved_fraction_of_nav"] = frac
    base["unresolved_claims_ending_fraction_of_nav"] = frac
    base["ending_unresolved_claims_fraction_of_nav"] = frac
    base["annual_gross_traded_notional_over_mean_nav"] = p.get("annual_gross_traded_notional_over_mean_nav", {})
    base["mean_annual_turnover"] = float(np.mean(list(base["annual_gross_traded_notional_over_mean_nav"].values()))) if base["annual_gross_traded_notional_over_mean_nav"] else 0.0
    base["frozen_summary_metrics"] = {"primary": p, "spy": s}
    spy_dates = spy["trade_date"].to_list()
    spy_full = compute_metrics(
        {"label": "frozen_as05_spy", "mode": "frozen_benchmark", "cost_bps": 10.0,
         "daily_dates": np.array(spy_dates, dtype=object), "daily_nav": spy_nav,
         "daily_cash": spy["cash"].to_numpy().astype(float),
         "daily_receivables": spy["receivables"].to_numpy().astype(float),
         "daily_invested_value": spy["invested_value"].to_numpy().astype(float),
         "daily_locked_value": spy["locked_value"].to_numpy().astype(float),
         "daily_unresolved_value": spy["unresolved_value"].to_numpy().astype(float),
         "annual_gross_traded_notional": {}},
        config, sessions, start_session=start_session, end_session=end_session,
        starting_capital=cap, spy_nav=spy_nav,
    )
    # Benchmark annual returns/drawdown are computed from the daily path; frozen summary metrics cover headline fields.
    return {"primary": base, "spy": spy_full}


def run_attribution(
    config: Mapping[str, Any],
    frozen_data: Mapping[str, Any],
    frozen_inventory: Mapping[str, Any],
    corrected_data: Mapping[str, Any],
    corrected_market: Any,
    mapped_schedule: Mapping[date, list[int]],
    mapping_flags: Mapping[str, Any],
    *,
    detailed_dir: Path | None = None,
) -> dict[str, Any]:
    sessions: list[date] = frozen_data["sessions"]
    start_session = sessions.index(date.fromisoformat(config["dates"]["first_entry_open"]))
    end_session = sessions.index(date.fromisoformat(config["dates"]["end"]))
    costs = config["costs_bps_per_side"]
    cap = float(config["portfolio"]["starting_capital"])
    # Benchmark corrected engine and compare to frozen SPY records.
    spy_results = {}
    for label, c in (("0bp", costs["zero"]), ("5bp_bridge", costs["bridge"]), ("10bp", costs["primary"]), ("25bp", costs["stress"])):
        spy_results[label] = simulate_benchmark(
            corrected_market, corrected_data["extra_map"]["SPY"],
            start_session=start_session, end_session=end_session,
            starting_capital=cap, cost_bps=float(c), record_details=(label == "10bp"),
        )
    # Compare SPY to frozen saved daily paths.
    spy_reconciliation = {}
    frozen_run = frozen_data["run_dir"]
    for label in ("0bp", "5bp_bridge", "10bp", "25bp"):
        p = frozen_run / "stage_a" / f"daily_carry_{label}.parquet"
        if p.exists():
            saved = pl.read_parquet(p).filter(pl.col("series") == "spy").sort("trade_date")["nav"].to_numpy().astype(float)
            new = np.asarray(spy_results[label]["daily_nav"], dtype=float)
            spy_reconciliation[label] = {
                "max_abs_difference": float(np.max(np.abs(saved - new))) if len(saved) == len(new) else None,
                "ending_saved": float(saved[-1]), "ending_corrected": float(new[-1]),
                "passed": len(saved) == len(new) and bool(np.max(np.abs(saved - new)) <= 0.01),
            }
    spy_10 = spy_results["10bp"]
    spy_10_nav = np.asarray(spy_10["daily_nav"], dtype=float)
    spy_metrics = {}
    for label in ("0bp", "5bp_bridge", "10bp", "25bp"):
        spy_metrics[label] = compute_metrics(
            spy_results[label], config, sessions, start_session=start_session,
            end_session=end_session, starting_capital=cap, spy_nav=np.asarray(spy_results[label]["daily_nav"]),
        )
    # Row 1 frozen.
    row1_metrics = compute_frozen_row1_metrics(config, frozen_data, frozen_inventory)
    # Row 2 corrected valuation/bookkeeping with original selections on AS05 asset universe.
    row2 = simulate_portfolio(
        frozen_data["market"], frozen_data["schedule"],
        start_session=start_session, end_session=end_session,
        starting_capital=cap, portfolio_size=int(config["portfolio"]["portfolio_size"]),
        weight_per_name=float(config["portfolio"]["target_weight"]),
        cost_bps=float(costs["primary"]), record_details=True, label="row2_corrected_bookkeeping",
    )
    row2_metrics = compute_metrics(row2, config, sessions, start_session=start_session, end_session=end_session, starting_capital=cap, spy_nav=spy_10_nav)
    row2_stress_metrics = compute_metrics(
        row2, config, sessions, start_session=start_session, end_session=end_session,
        starting_capital=cap, nav_override=np.asarray(row2["daily_nav_stress_zero"]), spy_nav=spy_10_nav,
    )
    # Row 3 corrected continuity/settlement with original selections mapped to economic IDs.
    row3 = simulate_portfolio(
        corrected_market, mapped_schedule,
        start_session=start_session, end_session=end_session,
        starting_capital=cap, portfolio_size=int(config["portfolio"]["portfolio_size"]),
        weight_per_name=float(config["portfolio"]["target_weight"]),
        cost_bps=float(costs["primary"]), record_details=True, label="row3_continuity_settlement",
    )
    row3_metrics = compute_metrics(row3, config, sessions, start_session=start_session, end_session=end_session, starting_capital=cap, spy_nav=spy_10_nav)
    row3_stress_metrics = compute_metrics(
        row3, config, sessions, start_session=start_session, end_session=end_session,
        starting_capital=cap, nav_override=np.asarray(row3["daily_nav_stress_zero"]), spy_nav=spy_10_nav,
    )
    # Row 4 corrected primary rebuilt eligibility/ranks; costs 0/5/10/25.
    row4_results: dict[str, Any] = {}
    row4_metrics: dict[str, Any] = {}
    row4_stress_metrics: dict[str, Any] = {}
    for label, c in (("0bp", costs["zero"]), ("5bp_bridge", costs["bridge"]), ("10bp", costs["primary"]), ("25bp", costs["stress"])):
        res = simulate_portfolio(
            corrected_market, corrected_data["corrected_schedule"],
            start_session=start_session, end_session=end_session,
            starting_capital=cap, portfolio_size=int(config["portfolio"]["portfolio_size"]),
            weight_per_name=float(config["portfolio"]["target_weight"]),
            cost_bps=float(c), record_details=(label == "10bp"),
            label=f"row4_corrected_primary_{label}",
        )
        row4_results[label] = res
        spy_nav_label = np.asarray(spy_results[label]["daily_nav"], dtype=float)
        row4_metrics[label] = compute_metrics(
            res, config, sessions, start_session=start_session, end_session=end_session,
            starting_capital=cap, spy_nav=spy_nav_label,
        )
        row4_stress_metrics[label] = compute_metrics(
            res, config, sessions, start_session=start_session, end_session=end_session,
            starting_capital=cap, nav_override=np.asarray(res["daily_nav_stress_zero"]), spy_nav=spy_nav_label,
        )
    # Diagnostics on corrected primary at 10 bp.
    diagnostics = {}
    diag_results = {}
    for mode in ("isolate_after_20", "hypothetical_settlement_after_20"):
        res = simulate_portfolio(
            corrected_market, corrected_data["corrected_schedule"],
            start_session=start_session, end_session=end_session,
            starting_capital=cap, portfolio_size=int(config["portfolio"]["portfolio_size"]),
            weight_per_name=float(config["portfolio"]["target_weight"]),
            cost_bps=float(costs["primary"]), diagnostic_mode=mode,
            missing_close_delay=int(config["gates"]["minimum_missing_sessions_for_diagnostic"]),
            record_details=True, label=f"diagnostic_{mode}",
        )
        diag_results[mode] = res
        diagnostics[mode] = compute_metrics(
            res, config, sessions, start_session=start_session, end_session=end_session,
            starting_capital=cap, spy_nav=spy_10_nav,
        )
    # 2024 continuous slices at 5bp and 10bp for all attribution rows.
    slices_2024 = {}
    # row1 frozen 5bp/10bp daily parquet
    for label in ("5bp_bridge", "10bp"):
        p_file = frozen_run / "stage_a" / f"daily_carry_{label}.parquet"
        if p_file.exists():
            df = pl.read_parquet(p_file)
            p_nav = df.filter(pl.col("series") == "primary").sort("trade_date")["nav"].to_numpy().astype(float)
            s_nav = df.filter(pl.col("series") == "spy").sort("trade_date")["nav"].to_numpy().astype(float)
            dates = df.filter(pl.col("series") == "primary").sort("trade_date")["trade_date"].to_list()
            slices_2024.setdefault(label, {})["row1_frozen"] = slice_2024(dates, p_nav, s_nav, cap)
    for row_name, results_for_row in (
        ("row2_corrected_bookkeeping", {"10bp": row2}),
        ("row3_continuity_settlement", {"10bp": row3}),
        ("row4_corrected_primary", row4_results),
    ):
        for label, res in results_for_row.items():
            spy_nav_label = np.asarray(spy_results[label]["daily_nav"], dtype=float)
            slices_2024.setdefault(label, {})[row_name] = slice_2024(
                list(res["daily_dates"]), np.asarray(res["daily_nav"]), spy_nav_label, cap,
            )
    # Fresh start January 2024 with December 2023 signals, through 2024-12-31, 5 bp.
    fresh = {}
    fresh_start_date = date(2024, 1, 2)
    fresh_end_date = date(2024, 12, 31)
    fs = sessions.index(fresh_start_date)
    fe = sessions.index(fresh_end_date)
    schedule_2024 = {
        sd: assets for sd, assets in corrected_data["corrected_schedule"].items()
        if date(2024, 1, 1) > sd or sd == date(2023, 12, 29) or sd.year == 2024
    }
    # Only signals whose entry session is within the fresh window; engine filters entry <= end/start.
    fresh_schedule = {
        sd: assets for sd, assets in corrected_data["corrected_schedule"].items()
        if sd >= date(2023, 12, 29) and sd <= date(2024, 11, 30)
    }
    fresh_res = simulate_portfolio(
        corrected_market, fresh_schedule,
        start_session=fs, end_session=fe, starting_capital=cap,
        portfolio_size=int(config["portfolio"]["portfolio_size"]),
        weight_per_name=float(config["portfolio"]["target_weight"]),
        cost_bps=float(costs["bridge"]), record_details=True, label="fresh_2024_corrected_primary_5bp",
    )
    fresh_spy = simulate_benchmark(
        corrected_market, corrected_data["extra_map"]["SPY"],
        start_session=fs, end_session=fe, starting_capital=cap,
        cost_bps=float(costs["bridge"]), record_details=True, label="fresh_2024_spy_5bp",
    )
    fresh["corrected_primary_5bp"] = compute_metrics(
        fresh_res, config, sessions, start_session=fs, end_session=fe,
        starting_capital=cap, spy_nav=np.asarray(fresh_spy["daily_nav"]),
    )
    fresh["spy_5bp"] = compute_metrics(
        fresh_spy, config, sessions, start_session=fs, end_session=fe,
        starting_capital=cap, spy_nav=np.asarray(fresh_spy["daily_nav"]),
    )
    # Same fresh-start check for row2 and row3 at 5bp for inherited effects context.
    for row_name, sched, mkt in (
        ("row2_corrected_bookkeeping_5bp", frozen_data["schedule"], frozen_data["market"]),
        ("row3_continuity_settlement_5bp", mapped_schedule, corrected_market),
    ):
        rr = simulate_portfolio(
            mkt, {sd: a for sd, a in sched.items() if date(2023, 12, 29) <= sd <= date(2024, 11, 30)},
            start_session=fs, end_session=fe, starting_capital=cap,
            portfolio_size=int(config["portfolio"]["portfolio_size"]),
            weight_per_name=float(config["portfolio"]["target_weight"]),
            cost_bps=float(costs["bridge"]), record_details=False, label=f"fresh_2024_{row_name}",
        )
        fresh[row_name] = compute_metrics(
            rr, config, sessions, start_session=fs, end_session=fe,
            starting_capital=cap, spy_nav=np.asarray(fresh_spy["daily_nav"]),
        )
    # Classifications.
    class_corrected_carry = classify_stage_a(row4_metrics["10bp"], spy_metrics["10bp"], config)
    class_corrected_stress = classify_stage_a(row4_stress_metrics["10bp"], spy_metrics["10bp"], config)
    class_row1 = classify_stage_a(row1_metrics["primary"], row1_metrics["spy"], config)
    class_row2 = classify_stage_a(row2_metrics, spy_metrics["10bp"], config)
    class_row3 = classify_stage_a(row3_metrics, spy_metrics["10bp"], config)
    class_row2_stress = classify_stage_a(row2_stress_metrics, spy_metrics["10bp"], config)
    class_row3_stress = classify_stage_a(row3_stress_metrics, spy_metrics["10bp"], config)
    class_diag = {mode: classify_stage_a(metrics, spy_metrics["10bp"], config) for mode, metrics in diagnostics.items()}
    attribution = {
        "evaluated_at": datetime.now(UTC).isoformat(),
        "spy_reconciliation": spy_reconciliation,
        "row1_frozen": {"metrics": row1_metrics["primary"], "spy": row1_metrics["spy"], "classification": class_row1},
        "row2_corrected_bookkeeping": {
            "metrics": row2_metrics, "stress_metrics": row2_stress_metrics,
            "classification": class_row2, "stress_classification": class_row2_stress,
        },
        "row3_continuity_settlement": {
            "metrics": row3_metrics, "stress_metrics": row3_stress_metrics,
            "classification": class_row3, "stress_classification": class_row3_stress,
            "mapping_flags": mapping_flags,
        },
        "row4_corrected_primary": {
            "metrics_at_10bp": row4_metrics["10bp"],
            "metrics_by_cost": row4_metrics,
            "stress_metrics_by_cost": row4_stress_metrics,
            "classification": class_corrected_carry,
            "stress_classification": class_corrected_stress,
        },
        "diagnostics": {
            mode: {"metrics": metrics, "classification": class_diag[mode]}
            for mode, metrics in diagnostics.items()
        },
        "slices_2024": slices_2024,
        "fresh_start_2024": fresh,
    }
    results = {
        "row2": row2, "row3": row3, "row4": row4_results, "diagnostics": diag_results,
        "fresh": fresh_res, "fresh_spy": fresh_spy,
    }
    if detailed_dir is not None:
        detailed_dir.mkdir(parents=True, exist_ok=True)
        _write_detailed_artifacts(detailed_dir, corrected_data, frozen_data, row2, row3, row4_results, diag_results, spy_results)
    return {"attribution": attribution, "results": results}


def _write_detailed_artifacts(
    out: Path,
    corrected_data: Mapping[str, Any],
    frozen_data: Mapping[str, Any],
    row2: Mapping[str, Any],
    row3: Mapping[str, Any],
    row4_results: Mapping[str, Any],
    diag_results: Mapping[str, Any],
    spy_results: Mapping[str, Any],
) -> None:
    def write_result(prefix: str, res: Mapping[str, Any]) -> None:
        # daily equity arrays for all runs
        pl.DataFrame({
            "session_index": np.arange(len(res["daily_dates"]), dtype=np.int32),
            "trade_date": list(res["daily_dates"]),
            "nav": np.asarray(res["daily_nav"], dtype=float),
            "nav_carry": np.asarray(res.get("daily_nav_carry", res["daily_nav"]), dtype=float),
            "nav_stress_zero": np.asarray(res.get("daily_nav_stress_zero", res["daily_nav"]), dtype=float),
            "cash": np.asarray(res["daily_cash"], dtype=float),
            "receivables": np.asarray(res.get("daily_receivables", np.zeros(len(res["daily_dates"]))), dtype=float),
            "tradable_equities": np.asarray(res.get("daily_tradable_equities", np.zeros(len(res["daily_dates"]))), dtype=float),
            "suspended_equities": np.asarray(res.get("daily_suspended_equities", np.zeros(len(res["daily_dates"]))), dtype=float),
            "unresolved_claims": np.asarray(res.get("daily_unresolved_claims", np.zeros(len(res["daily_dates"]))), dtype=float),
            "locked_value": np.asarray(res.get("daily_locked_value", np.zeros(len(res["daily_dates"]))), dtype=float),
            "positions_count": np.asarray(res.get("daily_positions_count", np.zeros(len(res["daily_dates"]))), dtype=float),
            "reserved_slots": np.asarray(res.get("daily_reserved_slots", np.zeros(len(res["daily_dates"]))), dtype=float),
            "synthetic_cash_credited": np.asarray(res.get("daily_synthetic_cash_credited", np.zeros(len(res["daily_dates"]))), dtype=float),
        }).write_parquet(out / f"{prefix}_daily.parquet", compression="zstd")
        for key in ("fills_df", "actions_df", "orders_df", "exceptions_df", "periods_df"):
            if key in res:
                res[key].write_parquet(out / f"{prefix}_{key.replace('_df', '')}.parquet", compression="zstd")
    write_result("row2_carry_10bp", row2)
    write_result("row3_carry_10bp", row3)
    for label, res in row4_results.items():
        write_result(f"row4_carry_{label}", res)
    for mode, res in diag_results.items():
        write_result(f"diagnostic_{mode}", res)
    write_result("spy_10bp", spy_results["10bp"])
    write_result("spy_5bp_bridge", spy_results["5bp_bridge"])
    write_result("spy_25bp", spy_results["25bp"])
    write_result("spy_0bp", spy_results["0bp"])
    # Corrected primary selections and mapping.
    corrected_data["corrected_selections"].write_parquet(out / "corrected_primary_selections.parquet", compression="zstd")
    corrected_data["original_asset_map"].write_parquet(out / "original_asset_economic_map.parquet", compression="zstd")
