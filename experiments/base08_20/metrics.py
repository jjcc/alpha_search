"""Shared performance metrics, stress comparison and evidence labels."""
from __future__ import annotations

from datetime import date
import math
from typing import Any, Mapping

import numpy as np
import polars as pl


def _arrays(result: Mapping[str, Any]) -> dict[str, np.ndarray]:
    if "daily" in result and isinstance(result["daily"], list):
        rows = result["daily"]
        dates = np.array([r["trade_date"] for r in rows], dtype=object)
        return {
            "dates": dates,
            "nav": np.array([r["nav"] for r in rows], dtype=float),
            "nav_stress_zero": np.array([r.get("nav_stress_zero", r["nav"]) for r in rows], dtype=float),
            "cash": np.array([r["cash"] for r in rows], dtype=float),
            "receivables": np.array([r["receivables"] for r in rows], dtype=float),
            "tradable": np.array([r["tradable_equities"] for r in rows], dtype=float),
            "suspended": np.array([r["suspended_equities"] for r in rows], dtype=float),
            "unresolved_claims": np.array([r["unresolved_claims"] for r in rows], dtype=float),
            "unresolved_total": np.array([r["unresolved_total_value"] for r in rows], dtype=float),
            "equity": np.array([r["equity"] for r in rows], dtype=float),
            "locked": np.array([r["locked_value"] for r in rows], dtype=float),
            "positions": np.array([r["positions_count"] for r in rows], dtype=float),
            "missing_close": np.array([r["missing_close_count"] for r in rows], dtype=float),
        }
    dates = np.array(result.get("daily_dates", []), dtype=object)
    nav = np.asarray(result.get("daily_nav", []), dtype=float)
    cash = np.asarray(result.get("daily_cash", np.zeros(len(nav))), dtype=float)
    recv = np.asarray(result.get("daily_receivables", np.zeros(len(nav))), dtype=float)
    eq = np.asarray(result.get("daily_equity", np.zeros(len(nav))), dtype=float)
    return {
        "dates": dates, "nav": nav,
        "nav_stress_zero": np.asarray(result.get("daily_nav_stress_zero", nav), dtype=float),
        "cash": cash, "receivables": recv,
        "tradable": np.asarray(result.get("daily_tradable_equities", eq), dtype=float),
        "suspended": np.asarray(result.get("daily_suspended_equities", np.zeros(len(nav))), dtype=float),
        "unresolved_claims": np.asarray(result.get("daily_unresolved_claims", np.zeros(len(nav))), dtype=float),
        "unresolved_total": np.asarray(result.get("daily_unresolved_total_value", np.zeros(len(nav))), dtype=float),
        "equity": eq,
        "locked": np.asarray(result.get("daily_locked_value", np.zeros(len(nav))), dtype=float),
        "positions": np.asarray(result.get("daily_positions", np.zeros(len(nav))), dtype=float),
        "missing_close": np.asarray(result.get("daily_missing_close_count", np.zeros(len(nav))), dtype=float),
    }


def _series_metrics(nav: np.ndarray, dates: np.ndarray, cap: float) -> dict[str, Any]:
    if len(nav) == 0 or len(nav) != len(dates):
        return {}
    end_nav = float(nav[-1])
    total_return = end_nav / cap - 1.0
    elapsed = int((dates[-1] - dates[0]).days) + 1
    cagr = (1.0 + total_return) ** (365.25 / elapsed) - 1.0 if total_return > -1.0 else -1.0
    daily_returns = np.diff(np.r_[cap, nav]) / np.r_[cap, nav][:-1]
    vol = float(np.std(daily_returns, ddof=1) * math.sqrt(252.0)) if len(daily_returns) > 1 else 0.0
    peaks = np.maximum.accumulate(np.r_[cap, nav])[1:]
    max_dd = float(np.min(nav / peaks - 1.0))
    years = []
    for y in sorted({d.year for d in dates}):
        idx = [i for i, d in enumerate(dates) if d.year == y]
        if not idx:
            continue
        start_nav = float(nav[idx[0] - 1]) if idx[0] > 0 else cap
        end_y = float(nav[idx[-1]])
        partial = bool(y == dates[-1].year and (dates[idx[-1]].month != 12 or dates[idx[-1]].day != 31))
        years.append({"year": int(y), "return": float(end_y / start_nav - 1.0), "pnl_dollars": float(end_y - start_nav), "start_nav": start_nav, "end_nav": end_y, "partial": partial})
    worst_year = min(years, key=lambda r: r["return"]) if years else None
    total_pnl = end_nav - cap
    best_year = max(years, key=lambda r: r["pnl_dollars"]) if years else None
    return {
        "ending_nav": end_nav, "total_return": float(total_return), "cagr": float(cagr),
        "elapsed_days": elapsed, "annualized_volatility": vol,
        "max_drawdown_signed": max_dd, "max_drawdown_abs": abs(max_dd),
        "annual_returns": years, "worst_year": worst_year,
        "best_year_pnl_share": float(best_year["pnl_dollars"] / total_pnl) if best_year and abs(total_pnl) > 1e-9 else None,
    }


def compute_account_metrics(result: Mapping[str, Any], *, starting_capital: float = 100000.0, spy_nav: np.ndarray | None = None) -> dict[str, Any]:
    a = _arrays(result)
    nav, dates = a["nav"], a["dates"]
    cap = float(starting_capital)
    base = _series_metrics(nav, dates, cap)
    if not base:
        return {}
    stress = _series_metrics(a["nav_stress_zero"], dates, cap)
    denom = np.where(np.abs(nav) > 1e-12, nav, 1.0)
    util = float(np.mean(a["equity"] / denom))
    util_ex = float(np.mean(a["tradable"] / denom))
    unresolved_frac = float(np.mean(a["unresolved_total"] / denom))
    ending_unresolved_frac = float(a["unresolved_total"][-1] / denom[-1]) if len(nav) else 0.0
    elapsed_years = base["elapsed_days"] / 365.25 if base["elapsed_days"] > 0 else 0.0
    mean_nav = float(np.mean(nav))
    total_notional = float(result.get("total_gross_traded_notional", 0.0))
    turnover = total_notional / mean_nav / elapsed_years if mean_nav > 0 and elapsed_years > 0 else 0.0
    out = dict(base)
    out.update({
        "cost_bps": float(result.get("cost_bps", 0.0)),
        "label": result.get("label"),
        "start_date": str(dates[0]), "end_date": str(dates[-1]), "starting_capital": cap,
        "daily_observations": int(len(nav)),
        "ending_nav_stress_zero": stress.get("ending_nav"),
        "cagr_stress_zero": stress.get("cagr"),
        "max_drawdown_abs_stress_zero": stress.get("max_drawdown_abs"),
        "ending_cash": float(a["cash"][-1]),
        "ending_receivables": float(a["receivables"][-1]),
        "ending_tradable_equities": float(a["tradable"][-1]),
        "ending_suspended_equities": float(a["suspended"][-1]),
        "ending_unresolved_claims": float(a["unresolved_claims"][-1]),
        "ending_unresolved_total": float(a["unresolved_total"][-1]),
        "ending_unresolved_fraction_of_nav": ending_unresolved_frac,
        "mean_unresolved_exposure": unresolved_frac,
        "mean_utilization": util, "mean_utilization_excluding_locked": util_ex,
        "mean_cash_fraction": float(np.mean(a["cash"] / denom)),
        "mean_receivables_fraction": float(np.mean(a["receivables"] / denom)),
        "mean_locked_exposure": float(np.mean(a["locked"] / denom)),
        "mean_positions": float(np.mean(a["positions"])),
        "mean_missing_close_count": float(np.mean(a["missing_close"])),
        "annualized_traded_notional_over_mean_nav": float(turnover),
        "total_gross_traded_notional": total_notional,
        "fees": float(result.get("total_fees", 0.0)),
        "dividends_accrued": float(result.get("dividends_accrued", 0.0)),
        "dividends_paid": float(result.get("dividends_paid", 0.0)),
        "terminal_receivables": float(result.get("terminal_receivables", 0.0)),
        "fills": int(result.get("fills", 0)), "buys": int(result.get("buys", 0)), "sells": int(result.get("sells", 0)),
        "daily_reconciliations": int(result.get("daily_reconciliations", 0)),
        "failed_reconciliations": int(result.get("failed_reconciliations", 0)),
    })
    if spy_nav is not None and len(spy_nav) == len(nav):
        sm = _series_metrics(np.asarray(spy_nav, dtype=float), dates, cap)
        out["spy_cagr"] = sm.get("cagr")
        out["spy_max_drawdown_abs"] = sm.get("max_drawdown_abs")
        out["spy_ending_nav"] = sm.get("ending_nav")
        out["gap_vs_spy_pp"] = (out["cagr"] - sm["cagr"]) * 100.0
        out["drawdown_difference_vs_spy_pp"] = (out["max_drawdown_abs"] - sm["max_drawdown_abs"]) * 100.0
    out["daily_nav"] = nav
    out["daily_nav_stress_zero"] = a["nav_stress_zero"]
    out["daily_dates"] = dates
    return out


def monthly_returns(dates: np.ndarray, nav: np.ndarray, starting_capital: float = 100000.0) -> tuple[list[date], np.ndarray]:
    """Complete calendar-month account returns from month-end NAVs (partial final month excluded)."""
    if len(dates) == 0:
        return [], np.array([], dtype=float)
    by_month: dict[tuple[int, int], int] = {}
    for i, d in enumerate(dates):
        by_month[(d.year, d.month)] = i
    keys = sorted(by_month)
    # exclude final month if not a calendar month-end session
    last_d = dates[-1]
    if keys and (last_d.month != 12 or last_d.day != 31):
        # check if last month end date; we only exclude if last date is not last session of month; approximate by last date day < 28? We'll use dates list monthly known; check if last date is month end by next month availability.
        pass
    out_dates = []
    rets = []
    prev_nav = starting_capital
    for idx_k, key in enumerate(keys):
        i = by_month[key]
        d = dates[i]
        # Partial final month: exclude only when the final observed session is materially before month end.
        if idx_k == len(keys) - 1:
            import calendar
            last_day = calendar.monthrange(d.year, d.month)[1]
            if (last_day - d.day) > 4:
                continue
        out_dates.append(d)
        rets.append(float(nav[i] / prev_nav - 1.0))
        prev_nav = float(nav[i])
    return out_dates, np.array(rets, dtype=float)


def best_year_excluded(metrics: Mapping[str, Any], dates: np.ndarray, nav: np.ndarray, spy_nav: np.ndarray, starting_capital: float = 100000.0) -> dict[str, Any]:
    years = metrics.get("annual_returns", [])
    full = [r for r in years if not r.get("partial")]
    if not full:
        return {"available": False}
    # Need spy annual returns; compute from spy_nav aligned dates.
    spy_m = _series_metrics(spy_nav, dates, starting_capital)
    spy_by_year = {r["year"]: r["return"] for r in spy_m.get("annual_returns", [])}
    excess = {r["year"]: r["return"] - spy_by_year.get(r["year"], 0.0) for r in full}
    best_y = max(excess, key=lambda y: excess[y])
    p_ret = np.diff(np.r_[starting_capital, nav]) / np.r_[starting_capital, nav][:-1]
    s_ret = np.diff(np.r_[starting_capital, spy_nav]) / np.r_[starting_capital, spy_nav][:-1]
    keep = np.array([d.year != best_y for d in dates])
    p_cum = float(np.prod(1.0 + p_ret[keep]) - 1.0) if keep.any() else 0.0
    s_cum = float(np.prod(1.0 + s_ret[keep]) - 1.0) if keep.any() else 0.0
    return {
        "available": True, "removed_year": int(best_y), "removed_year_excess_pp": float(excess[best_y] * 100.0),
        "primary_cumulative": p_cum, "spy_cumulative": s_cum,
        "remaining_cumulative_advantage_pp": float((p_cum - s_cum) * 100.0),
    }


def period_slices(dates: np.ndarray, nav: np.ndarray, starting_capital: float = 100000.0) -> dict[str, Any]:
    out = {}
    for label, lo, hi in (("2021_23", 2021, 2023), ("2024_26", 2024, 2026)):
        idx = [i for i, d in enumerate(dates) if lo <= d.year <= hi]
        if not idx:
            out[label] = None
            continue
        start_nav = float(nav[idx[0] - 1]) if idx[0] > 0 else float(starting_capital)
        end_nav = float(nav[idx[-1]])
        out[label] = {"start_date": str(dates[idx[0]]), "end_date": str(dates[idx[-1]]), "return": float(end_nav / start_nav - 1.0)}
    return out


def evidence_status(*, passed: bool, blockers: list[str], unresolved_ending: float, unresolved_mean: float, limited_history: bool = False) -> tuple[str, list[str]]:
    reasons = []
    if blockers:
        return "DATA_BLOCKED", list(blockers)
    if not passed:
        return "AUDIT_FAILED", ["required invariant or reconciliation failed"]
    if unresolved_ending > 0.01 or unresolved_mean > 0.01:
        reasons.append(f"ending unresolved exposure {unresolved_ending:.2%} or mean unresolved exposure {unresolved_mean:.2%} exceeds 1%")
        return "DATA_LIMITED", reasons
    if limited_history:
        return "LIMITED_HISTORY", ["fewer than four full calendar years of essential history"]
    return "VERIFIED_REPLAY", []
