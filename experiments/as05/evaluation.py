"""AS05 panel loading, schedules, metrics, Stage A/B evaluation and decision rules."""
from __future__ import annotations

from bisect import bisect_left
from datetime import date, datetime, UTC
import json
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .config import canonical_json, object_hash, public_config, write_json
from .portfolio import (
    DividendEvent,
    MarketData,
    SpinChild,
    SpinEvent,
    SplitEvent,
    simulate_benchmark,
    simulate_portfolio,
)


def load_panel(cache_dir: Path, config: Mapping[str, Any]) -> dict[str, Any]:
    sessions_df = pl.read_parquet(cache_dir / "sessions.parquet").sort("session_no")
    sessions = sessions_df["trade_date"].to_list()
    assets = pl.read_parquet(cache_dir / "assets.parquet").sort("asset_id")
    asset_count = assets.height
    opens = np.load(cache_dir / "asset_opens.npy")
    closes = np.load(cache_dir / "asset_closes.npy")
    last_bar_session = np.load(cache_dir / "last_bar_session.npy")
    tickers = assets["ticker"].to_list()
    candidates = pl.read_parquet(cache_dir / "monthly_candidates.parquet")
    splits_df = pl.read_parquet(cache_dir / "splits_clean.parquet")
    dividends_df = pl.read_parquet(cache_dir / "dividends_clean.parquet")
    spins_df = pl.read_parquet(cache_dir / "spinoffs_clean.parquet")

    splits_by_session: dict[int, list[SplitEvent]] = {}
    for row in splits_df.iter_rows(named=True):
        s = row.get("session_index")
        if s is None:
            continue
        a = int(row["asset_id"])
        if a >= asset_count:
            continue
        splits_by_session.setdefault(int(s), []).append(
            SplitEvent(event_id=str(row["source_id"]), asset_id=a, ratio=float(row["ratio"]))
        )
    dividends_by_ex_session: dict[int, list[DividendEvent]] = {}
    for row in dividends_df.iter_rows(named=True):
        ex_s = row.get("ex_session")
        if ex_s is None:
            continue
        a = int(row["asset_id"])
        if a >= asset_count:
            continue
        pay_s = row.get("pay_session")
        dividends_by_ex_session.setdefault(int(ex_s), []).append(
            DividendEvent(
                event_id=str(row["source_id"]), asset_id=a,
                cash_per_share=float(row["cash_amount"]),
                pay_session=int(pay_s) if pay_s is not None else None,
            )
        )
    spins_by_session: dict[int, list[SpinEvent]] = {}
    for row in spins_df.iter_rows(named=True):
        if row.get("ex_session") is None:
            continue
        children_payload = json.loads(row["children_json"]) if row.get("children_json") else []
        children = tuple(
            SpinChild(
                asset_id=int(c["asset_id"]), ticker=str(c["ticker"]),
                per_share=float(c["per_share"]), type=str(c.get("type") or "equity"),
            )
            for c in children_payload
            if int(c["asset_id"]) < asset_count
        )
        spins_by_session.setdefault(int(row["ex_session"]), []).append(
            SpinEvent(
                event_id=str(row["event_id"]), parent_asset=int(row["parent_asset"]),
                parent_multiplier=float(row["parent_multiplier"]), children=children,
                kind=str(row["kind"]),
            )
        )
    delist_session = np.full(asset_count, len(sessions), dtype=np.int64)
    for row in assets.select("asset_id", "delist_date").iter_rows(named=True):
        if row["delist_date"] is not None:
            idx = bisect_left(sessions, row["delist_date"])
            delist_session[int(row["asset_id"])] = idx
    market = MarketData(
        sessions=sessions, tickers=tickers, opens=opens, closes=closes,
        last_bar_session=last_bar_session, splits_by_session=splits_by_session,
        spins_by_session=spins_by_session, dividends_by_ex_session=dividends_by_ex_session,
        delist_session=delist_session,
    )
    spy_rows = assets.filter(pl.col("kind") == "benchmark")
    if spy_rows.is_empty():
        raise RuntimeError("benchmark asset SPY missing from panel")
    spy_asset = int(spy_rows["asset_id"][0])
    return {
        "sessions": sessions, "sessions_df": sessions_df, "assets": assets,
        "tickers": tickers, "asset_count": asset_count, "candidates": candidates,
        "market": market, "spy_asset": spy_asset,
        "splits_df": splits_df, "dividends_df": dividends_df, "spins_df": spins_df,
    }


def _ranked_selection(candidates: pl.DataFrame, config: Mapping[str, Any], score_column: str, size: int) -> pl.DataFrame:
    eligible = candidates.filter(pl.col("eligible"))
    ranked = eligible.sort(
        ["signal_date", score_column, "stable_id", "asset_id"],
        descending=[False, True, False, False],
    )
    selected = ranked.with_columns(
        pl.col("signal_date").cum_count().over("signal_date").cast(pl.Int32).alias("rank")
    ).filter(pl.col("rank") <= size)
    return selected.with_columns(pl.col(score_column).alias("score")).select(
        "signal_date", "rank", "asset_id", "ticker", "stable_id", "issuer_id",
        score_column, "close_raw", "avg_dollar_volume_20d",
        pl.col("eligible").alias("eligible"),
    )


def primary_schedule(candidates: pl.DataFrame, config: Mapping[str, Any]) -> tuple[dict[date, list[int]], pl.DataFrame]:
    size = int(config["portfolio"]["portfolio_size"])
    selected = _ranked_selection(candidates, config, "mom_12_1", size)
    schedule: dict[date, list[int]] = {}
    for signal_date in selected["signal_date"].unique().sort().to_list():
        rows = selected.filter(pl.col("signal_date") == signal_date).sort("rank")
        schedule[signal_date] = [int(x) for x in rows["asset_id"].to_list()]
    return schedule, selected


def diagnostic_schedules(candidates: pl.DataFrame, config: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    n = int(config["portfolio"]["portfolio_size"])
    neighbor_sizes = [int(x) for x in config["gates"]["neighbor_sizes"]]
    diagnostics: dict[str, dict[str, Any]] = {}
    configs = {
        "top50_equal": ("mom_12_1", neighbor_sizes[0], 1.0 / neighbor_sizes[0]),
        "top150_equal": ("mom_12_1", neighbor_sizes[1], 1.0 / neighbor_sizes[1]),
        "mom_6_1": ("mom_6_1", n, float(config["portfolio"]["target_weight"])),
        "multi_horizon": ("multi_horizon", n, float(config["portfolio"]["target_weight"])),
    }
    for name in config["stage_b"]["diagnostics"]:
        score_column, size, weight = configs[name]
        selected = _ranked_selection(candidates, config, score_column, size)
        schedule: dict[date, list[int]] = {}
        for signal_date in selected["signal_date"].unique().sort().to_list():
            rows = selected.filter(pl.col("signal_date") == signal_date).sort("rank")
            schedule[signal_date] = [int(x) for x in rows["asset_id"].to_list()]
        diagnostics[name] = {
            "name": name, "score_column": score_column, "portfolio_size": size,
            "weight_per_name": weight, "schedule": schedule, "selections": selected,
        }
    return diagnostics


def eligible_pool_by_date(candidates: pl.DataFrame) -> dict[date, list[int]]:
    eligible = candidates.filter(pl.col("eligible")).sort(["signal_date", "asset_id"])
    result: dict[date, list[int]] = {}
    for signal_date in eligible["signal_date"].unique().sort().to_list():
        result[signal_date] = [int(x) for x in eligible.filter(pl.col("signal_date") == signal_date)["asset_id"].to_list()]
    return result


def generate_control_schedule(
    eligible_by_date: Mapping[date, list[int]], config: Mapping[str, Any], control_id: int,
) -> tuple[int, dict[date, list[int]]]:
    seed = int(config["stage_b"]["control_seed"]) + int(control_id)
    rng = np.random.default_rng(seed)
    size = int(config["portfolio"]["portfolio_size"])
    schedule: dict[date, list[int]] = {}
    for signal_date in sorted(eligible_by_date):
        pool = np.asarray(eligible_by_date[signal_date], dtype=np.int64)
        take = min(size, len(pool))
        chosen = rng.choice(len(pool), size=take, replace=False)
        schedule[signal_date] = [int(pool[i]) for i in chosen]
    return seed, schedule


def compute_metrics(
    result: Mapping[str, Any],
    config: Mapping[str, Any],
    *,
    spy_result: Mapping[str, Any] | None = None,
    all_sessions: list[date] | None = None,
) -> dict[str, Any]:
    nav = np.asarray(result["daily_nav"], dtype=np.float64)
    dates = list(result["daily_dates"])
    starting_capital = float(result.get("starting_capital", config["portfolio"]["starting_capital"]))
    if len(nav) == 0:
        raise ValueError("empty daily path")
    total_return = float(nav[-1] / starting_capital - 1.0)
    elapsed_days = (dates[-1] - dates[0]).days + 1
    cagr = float((1.0 + total_return) ** (365.25 / elapsed_days) - 1.0) if total_return > -1.0 else -1.0
    daily_returns = np.diff(np.r_[starting_capital, nav]) / np.r_[starting_capital, nav][:-1]
    vol = float(np.std(daily_returns, ddof=1) * math.sqrt(252)) if len(daily_returns) > 1 else 0.0
    sharpe = float(np.mean(daily_returns) / np.std(daily_returns, ddof=1) * math.sqrt(252)) if len(daily_returns) > 1 and np.std(daily_returns, ddof=1) > 0 else 0.0
    peaks = np.maximum.accumulate(np.r_[starting_capital, nav])[1:]
    drawdowns = nav / peaks - 1.0
    max_dd = float(np.min(drawdowns))
    # Annual returns from the continuous account.
    year_rows = []
    years = sorted({d.year for d in dates})
    for year in years:
        idx = [i for i, d in enumerate(dates) if d.year == year]
        if not idx:
            continue
        year_start_nav = float(nav[idx[0] - 1]) if idx[0] > 0 else starting_capital
        year_end_nav = float(nav[idx[-1]])
        year_return = year_end_nav / year_start_nav - 1.0
        first_d = dates[idx[0]]
        last_d = dates[idx[-1]]
        partial = False
        if year == dates[-1].year and (last_d.month != 12 or last_d.day != 31):
            partial = True
        if year == dates[0].year and first_d > date(year, 1, 1):
            # Jan 1 is normally a holiday; use all_sessions when supplied.
            if all_sessions is not None:
                first_session = next((x for x in all_sessions if x.year == year), first_d)
                partial = first_d != first_session
            else:
                partial = first_d.month != 1 or first_d.day > 4
        year_rows.append({
            "year": year, "return": float(year_return), "partial": bool(partial),
            "start_nav": year_start_nav, "end_nav": year_end_nav,
        })
    worst_year = min(year_rows, key=lambda x: x["return"]) if year_rows else None
    annual_notional = result.get("annual_gross_traded_notional", {})
    annual_ratios = {}
    for year in years:
        idx = [i for i, d in enumerate(dates) if d.year == year]
        if idx:
            mean_nav = float(np.mean(nav[idx]))
            annual_ratios[str(year)] = float(annual_notional.get(str(year), 0.0) / mean_nav) if mean_nav else 0.0
    gross_exposure = np.asarray(result["daily_gross_exposure"], dtype=np.float64)
    locked_exposure = np.asarray(result["daily_locked_exposure"], dtype=np.float64)
    unresolved_exposure = np.asarray(result["daily_unresolved_exposure"], dtype=np.float64)
    beta = None
    correlation = None
    if spy_result is not None:
        spy_nav = np.asarray(spy_result["daily_nav"], dtype=np.float64)
        if len(spy_nav) == len(nav):
            r_s = np.diff(np.r_[starting_capital, nav]) / np.r_[starting_capital, nav][:-1]
            r_b = np.diff(np.r_[starting_capital, spy_nav]) / np.r_[starting_capital, spy_nav][:-1]
            var_b = float(np.var(r_b, ddof=1))
            if var_b > 0:
                beta = float(np.cov(r_s, r_b, ddof=1)[0, 1] / var_b)
                correlation = float(np.corrcoef(r_s, r_b)[0, 1])
    metrics = {
        "label": result.get("label"), "mode": result.get("mode"),
        "unresolved_policy": result.get("unresolved_policy"),
        "cost_bps": float(result.get("cost_bps", 0.0)),
        "start_date": str(dates[0]), "end_date": str(dates[-1]),
        "elapsed_days": int(elapsed_days),
        "starting_capital": float(starting_capital), "ending_nav": float(nav[-1]),
        "total_return": total_return, "cagr": cagr,
        "annualized_volatility": vol, "sharpe_zero_rf": sharpe,
        "max_drawdown_signed": max_dd, "max_drawdown_abs": abs(max_dd),
        "mean_daily_invested_value_over_nav": float(np.mean(gross_exposure)),
        "mean_daily_locked_exposure": float(np.mean(locked_exposure)),
        "mean_daily_unresolved_exposure": float(np.mean(unresolved_exposure)),
        "ending_cash": float(result.get("cash", 0.0)),
        "ending_receivables": float(result.get("receivables", 0.0)),
        "ending_market_value": float(result.get("market_value", 0.0)),
        "ending_unresolved_value": float(result.get("unresolved_value", 0.0)),
        "ending_unresolved_carry_value": float(result.get("unresolved_carry_value", 0.0)),
        "annual_gross_traded_notional_over_mean_nav": annual_ratios,
        "annual_returns": year_rows,
        "worst_year": worst_year,
        "costs_dollars": float(result.get("fees", 0.0)),
        "costs_by_year": result.get("annual_costs", {}),
        "gross_buy_notional": float(result.get("buy_notional", 0.0)),
        "gross_sell_notional": float(result.get("sell_notional", 0.0)),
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
        "splits_applied": int(result.get("splits_applied", 0)),
        "spinoffs_applied": int(result.get("spinoffs_applied", 0)),
        "receivables_unpaid_end": int(result.get("receivables_unpaid_end", 0)),
        "beta_vs_spy": beta, "correlation_vs_spy": correlation,
    }
    if "delayed_intended_buy_notional" in result:
        intended = float(result.get("delayed_intended_buy_notional", 0.0))
        filled = float(result.get("delayed_filled_buy_notional", 0.0))
        metrics["delayed_intended_buy_notional"] = intended
        metrics["delayed_filled_buy_notional"] = filled
        metrics["delayed_buy_utilization"] = float(filled / intended) if intended > 0 else None
    return metrics


def _short_metrics(m: Mapping[str, Any]) -> dict[str, Any]:
    keys = [
        "label", "mode", "unresolved_policy", "cost_bps", "start_date", "end_date",
        "elapsed_days", "ending_nav", "total_return", "cagr", "annualized_volatility",
        "sharpe_zero_rf", "max_drawdown_signed", "max_drawdown_abs",
        "mean_daily_invested_value_over_nav", "mean_daily_locked_exposure",
        "mean_daily_unresolved_exposure", "ending_cash", "ending_receivables",
        "ending_market_value", "ending_unresolved_value", "ending_unresolved_carry_value",
        "annual_gross_traded_notional_over_mean_nav", "annual_returns", "worst_year",
        "costs_dollars", "costs_by_year", "gross_buy_notional", "gross_sell_notional",
        "dividends_accrued", "dividends_paid", "total_fills", "buys", "sells",
        "missing_trades", "skipped_fills", "partial_fills", "locked_events",
        "stale_mark_events", "terminal_events", "splits_applied", "spinoffs_applied",
        "receivables_unpaid_end", "beta_vs_spy", "correlation_vs_spy",
        "delayed_intended_buy_notional", "delayed_filled_buy_notional", "delayed_buy_utilization",
    ]
    return {k: m[k] for k in keys if k in m}


def _jsonify(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonify(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonify(v) for v in value]
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, (date, datetime)):
        return str(value)
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def _stage_a_classification(metrics: Mapping[str, Any], spy: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    gates = config["gates"]
    full_years = [r for r in metrics["annual_returns"] if not r["partial"]]
    gap_points = (metrics["cagr"] - spy["cagr"]) * 100.0
    d_points = (metrics["max_drawdown_abs"] - spy["max_drawdown_abs"]) * 100.0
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
        "net_cagr": net_cagr,
        "spy_cagr": spy["cagr"],
        "G_points": gap_points,
        "D_points": d_points,
        "full_calendar_years": len(full_years),
        "partial_years": [r["year"] for r in metrics["annual_returns"] if r["partial"]],
        "archive_flags": {
            "net_cagr_le_zero": bool(net_cagr <= float(gates["archive_if_net_cagr_le"])),
            "G_lt_minus_two": bool(gap_points < float(gates["archive_if_gap_lt_points"])),
            "G_le_zero_and_D_ge_zero": bool(gap_points <= 0.0 and d_points >= 0.0),
        },
    }


def run_stage_a(
    config: Mapping[str, Any],
    panel: Mapping[str, Any],
    output_dir: Path,
    *,
    sample_run: bool = False,
) -> dict[str, Any]:
    """Run primary and SPY at 0/10/25/5 bps under both unresolved assumptions."""
    market: MarketData = panel["market"]
    sessions: list[date] = panel["sessions"]
    start_session = sessions.index(date.fromisoformat(config["dates"]["first_entry_open"]))
    end_session = sessions.index(date.fromisoformat(config["dates"]["end"]))
    schedule, primary_selections = primary_schedule(panel["candidates"], config)
    primary_selections.write_parquet(output_dir / "primary_selections.parquet", compression="zstd")
    costs_cfg = config["costs_bps_per_side"]
    cost_map = {
        "0bp": float(costs_cfg["zero"]),
        "10bp": float(costs_cfg["primary"]),
        "25bp": float(costs_cfg["stress"]),
        "5bp_bridge": float(costs_cfg["bridge"]),
    }
    primary_results: dict[str, Any] = {}
    spy_results: dict[str, Any] = {}
    metrics: dict[str, Any] = {}
    for policy in ("carry", "zero"):
        for cost_label, cost_bps in cost_map.items():
            res = simulate_portfolio(
                market, schedule, start_session=start_session, end_session=end_session,
                starting_capital=float(config["portfolio"]["starting_capital"]),
                portfolio_size=int(config["portfolio"]["portfolio_size"]),
                weight_per_name=float(config["portfolio"]["target_weight"]),
                cost_bps=cost_bps, mode="primary", unresolved_policy=policy,
                record_details=(cost_label == "10bp"), label=f"primary_{policy}_{cost_label}",
            )
            spy = simulate_benchmark(
                market, panel["spy_asset"], start_session=start_session, end_session=end_session,
                starting_capital=float(config["portfolio"]["starting_capital"]),
                cost_bps=cost_bps, unresolved_policy=policy,
                record_details=(cost_label == "10bp"), label=f"spy_{policy}_{cost_label}",
            )
            primary_results[(policy, cost_label)] = res
            spy_results[(policy, cost_label)] = spy
            metrics[(policy, cost_label)] = {
                "primary": compute_metrics(res, config, spy_result=spy, all_sessions=sessions),
                "spy": compute_metrics(spy, config, spy_result=spy, all_sessions=sessions),
            }
    stage_a = {
        "evaluated_at": datetime.now(UTC).isoformat(),
        "costs_bps": cost_map,
        "policies": {},
        "classification_by_policy": {},
    }
    for policy in ("carry", "zero"):
        policy_out: dict[str, Any] = {}
        for cost_label in cost_map:
            pm = metrics[(policy, cost_label)]["primary"]
            sm = metrics[(policy, cost_label)]["spy"]
            policy_out[cost_label] = {
                "primary": _short_metrics(pm),
                "spy": _short_metrics(sm),
                "gross_primary_0bp": _short_metrics(metrics[(policy, "0bp")]["primary"]) if cost_label == "10bp" else None,
                "gross_spy_0bp": _short_metrics(metrics[(policy, "0bp")]["spy"]) if cost_label == "10bp" else None,
            }
        stage_a["policies"][policy] = policy_out
        stage_a["classification_by_policy"][policy] = _stage_a_classification(
            metrics[(policy, "10bp")]["primary"], metrics[(policy, "10bp")]["spy"], config
        )
    carry_class = stage_a["classification_by_policy"]["carry"]["classification"]
    zero_class = stage_a["classification_by_policy"]["zero"]["classification"]
    if carry_class != zero_class:
        decision = "INCONCLUSIVE"
        reason = "unresolved-value assumptions changed Stage A economic classification"
    elif carry_class == "INCONCLUSIVE":
        decision = "INCONCLUSIVE"
        reason = "fewer than four full calendar years or unresolved classification uncertainty"
    elif carry_class == "ARCHIVE_EARLY":
        decision = "ARCHIVE_EARLY"
        reason = "frozen Stage A early-rejection rule triggered under both unresolved-value assumptions"
    else:
        decision = "RUN_STAGE_B"
        reason = "Stage A passed under both unresolved-value assumptions"
    stage_a["decision"] = decision
    stage_a["reason"] = reason
    stage_a["same_classification_both_policies"] = carry_class == zero_class
    stage_a["unresolved_policy_difference"] = {
        "ending_nav_10bp_carry": metrics[("carry", "10bp")]["primary"]["ending_nav"],
        "ending_nav_10bp_zero": metrics[("zero", "10bp")]["primary"]["ending_nav"],
        "ending_nav_difference": metrics[("carry", "10bp")]["primary"]["ending_nav"] - metrics[("zero", "10bp")]["primary"]["ending_nav"],
        "G_points_carry": stage_a["classification_by_policy"]["carry"]["G_points"],
        "G_points_zero": stage_a["classification_by_policy"]["zero"]["G_points"],
        "D_points_carry": stage_a["classification_by_policy"]["carry"]["D_points"],
        "D_points_zero": stage_a["classification_by_policy"]["zero"]["D_points"],
    }
    stage_a["slice_2024"] = {}
    for cost_label in ("5bp_bridge", "10bp"):
        stage_a["slice_2024"][cost_label] = {}
        for policy in ("carry", "zero"):
            pres = primary_results[(policy, cost_label)]
            spyres = spy_results[(policy, cost_label)]
            stage_a["slice_2024"][cost_label][policy] = _calendar_slice_2024(
                list(pres["daily_dates"]),
                np.asarray(pres["daily_nav"], dtype=np.float64),
                np.asarray(spyres["daily_nav"], dtype=np.float64),
                float(config["portfolio"]["starting_capital"]),
            )
    write_json(output_dir / "stage_a_summary.json", _jsonify(stage_a))
    # Expose metrics in memory for Stage B without leaking arrays into JSON.
    stage_a["_metrics"] = metrics
    stage_a["_primary_results"] = primary_results
    stage_a["_spy_results"] = spy_results
    stage_a["_schedule"] = schedule
    return stage_a


def _monthly_returns(dates: list[date], nav: np.ndarray, starting_capital: float) -> tuple[list[str], np.ndarray]:
    series = pl.DataFrame({"trade_date": dates, "nav": nav})
    series = series.with_columns(pl.col("trade_date").dt.strftime("%Y-%m").alias("month"))
    month_ends = series.group_by("month").agg(pl.col("nav").last(), pl.col("trade_date").last().alias("last_date")).sort("month")
    # Exclude an incomplete final month (last date is not calendar month-end).
    complete_rows = []
    prev_nav = starting_capital
    returns = []
    months = []
    for row in month_ends.iter_rows(named=True):
        d: date = row["last_date"]
        from calendar import monthrange
        is_month_end = d.day == monthrange(d.year, d.month)[1] or (
            d.month == 12 and d.day == 31
        )
        if not is_month_end:
            # A month whose last session is a Friday before a weekend month-end still is complete
            # if the next session enters a new month; use the original session calendar below.
            pass
        nav_value = float(row["nav"])
        returns.append(nav_value / prev_nav - 1.0)
        months.append(row["month"])
        prev_nav = nav_value
    return months, np.asarray(returns, dtype=np.float64)


def _complete_month_returns(sessions: list[date], dates: list[date], nav: np.ndarray, starting_capital: float) -> tuple[list[str], np.ndarray]:
    """Monthly returns for calendar months that are complete within the simulation window."""
    by_month: dict[str, list[tuple[int, date, float]]] = {}
    for i, (d, v) in enumerate(zip(dates, nav)):
        by_month.setdefault(d.strftime("%Y-%m"), []).append((i, d, float(v)))
    months = sorted(by_month)
    result_months: list[str] = []
    result_returns: list[float] = []
    prev_nav = starting_capital
    from calendar import monthrange
    last_month = dates[-1].strftime("%Y-%m")
    first_month = dates[0].strftime("%Y-%m")
    for month in months:
        rows = by_month[month]
        last_idx, last_date, last_nav = rows[-1]
        if month == last_month and last_date.day != monthrange(last_date.year, last_date.month)[1]:
            continue
        if month == first_month:
            # The first observed session must be the first global session of that month.
            first_global = next((d for d in sessions if d.strftime("%Y-%m") == month), None)
            if first_global != dates[0]:
                continue
        result_months.append(month)
        result_returns.append(last_nav / prev_nav - 1.0)
        prev_nav = last_nav
    return result_months, np.asarray(result_returns, dtype=np.float64)


def _rolling_12m(dates: list[date], nav: np.ndarray, cells: int = 12) -> list[dict[str, Any]]:
    df = pl.DataFrame({"trade_date": dates, "nav": nav})
    df = df.with_columns(pl.col("trade_date").dt.strftime("%Y-%m").alias("month"))
    month_ends = df.group_by("month").agg(pl.col("nav").last(), pl.col("trade_date").last().alias("last_date")).sort("month")
    navs = month_ends["nav"].to_numpy()
    months = month_ends["month"].to_list()
    rows = []
    for i in range(cells, len(navs)):
        rows.append({
            "end_month": months[i], "start_month": months[i - cells],
            "return": float(navs[i] / navs[i - cells] - 1.0),
        })
    return rows


def _drop_best_year(
    dates: list[date], nav_s: np.ndarray, nav_b: np.ndarray, starting_capital: float,
    sessions: list[date] | None = None,
) -> dict[str, Any]:
    years = sorted({d.year for d in dates})
    year_returns = {}
    for year in years:
        idx = [i for i, d in enumerate(dates) if d.year == year]
        if not idx:
            continue
        base = float(nav_s[idx[0] - 1]) if idx[0] > 0 else starting_capital
        base_b = float(nav_b[idx[0] - 1]) if idx[0] > 0 else starting_capital
        rs = float(nav_s[idx[-1]] / base - 1.0)
        rb = float(nav_b[idx[-1]] / base_b - 1.0)
        first_d, last_d = dates[idx[0]], dates[idx[-1]]
        partial = False
        if year == dates[-1].year and (last_d.month != 12 or last_d.day != 31):
            partial = True
        if year == dates[0].year:
            if sessions is not None:
                first_global = next((x for x in sessions if x.year == year), first_d)
                partial = partial or first_d != first_global
            else:
                partial = partial or first_d > date(year, 1, 4)
        year_returns[year] = {
            "strategy": rs, "spy": rb, "difference": rs - rb, "partial": partial,
        }
    eligible_years = [y for y in year_returns if not year_returns[y]["partial"]] or list(year_returns)
    best_year = max(eligible_years, key=lambda y: year_returns[y]["difference"]) if eligible_years else None
    r_s = np.diff(np.r_[starting_capital, nav_s]) / np.r_[starting_capital, nav_s][:-1]
    r_b = np.diff(np.r_[starting_capital, nav_b]) / np.r_[starting_capital, nav_b][:-1]
    keep = np.array([d.year != best_year for d in dates], dtype=bool)
    cum_s = float(np.prod(1.0 + r_s[keep]) - 1.0)
    cum_b = float(np.prod(1.0 + r_b[keep]) - 1.0)
    return {
        "best_relative_year": best_year,
        "year_returns": year_returns,
        "remaining_days": int(keep.sum()),
        "remaining_strategy_cumulative_return": cum_s,
        "remaining_spy_cumulative_return": cum_b,
        "remaining_excess_return": cum_s - cum_b,
        "primary_beats_spy_after_drop": bool(cum_s > cum_b),
    }


def _calendar_slice_2024(
    dates: list[date], nav_s: np.ndarray, nav_b: np.ndarray, starting_capital: float,
) -> dict[str, Any]:
    prior = [i for i, d in enumerate(dates) if d.year < 2024]
    current = [i for i, d in enumerate(dates) if d.year == 2024]
    if not current:
        return {"available": False}
    base_s = float(nav_s[prior[-1]]) if prior else starting_capital
    base_b = float(nav_b[prior[-1]]) if prior else starting_capital
    end_s = float(nav_s[current[-1]])
    end_b = float(nav_b[current[-1]])
    # Max drawdown within 2024 relative to prior closing NAV.
    seq_s = np.r_[base_s, nav_s[current]]
    seq_b = np.r_[base_b, nav_b[current]]
    dd_s = float(np.min(seq_s / np.maximum.accumulate(seq_s) - 1.0))
    dd_b = float(np.min(seq_b / np.maximum.accumulate(seq_b) - 1.0))
    return {
        "available": True, "start_date": str(dates[current[0]]), "end_date": str(dates[current[-1]]),
        "base_strategy_nav": base_s, "base_spy_nav": base_b,
        "strategy_return": float(end_s / base_s - 1.0),
        "spy_return": float(end_b / base_b - 1.0),
        "strategy_max_drawdown": dd_s, "spy_max_drawdown": dd_b,
    }


def _block_bootstrap(
    sessions: list[date], dates: list[date], nav_s: np.ndarray, nav_b: np.ndarray,
    starting_capital: float, config: Mapping[str, Any],
) -> dict[str, Any]:
    months, r_s = _complete_month_returns(sessions, dates, nav_s, starting_capital)
    _, r_b = _complete_month_returns(sessions, dates, nav_b, starting_capital)
    n = len(r_s)
    block = int(config["stage_b"]["bootstrap_block_months"])
    draws = int(config["stage_b"]["bootstrap_draws"])
    rng = np.random.default_rng(int(config["bootstrap_seed"]))
    if n == 0:
        return {"available": False, "months": 0, "draws": draws}
    n_blocks = int(math.ceil(n / block))
    diffs = np.empty(draws, dtype=np.float64)
    for d in range(draws):
        starts = rng.integers(0, n, size=n_blocks)
        idx = np.concatenate([(start + np.arange(block)) % n for start in starts])[:n]
        prod_s = float(np.prod(1.0 + r_s[idx]))
        prod_b = float(np.prod(1.0 + r_b[idx]))
        ann_s = prod_s ** (12.0 / n) - 1.0 if prod_s > 0 else -1.0
        ann_b = prod_b ** (12.0 / n) - 1.0 if prod_b > 0 else -1.0
        diffs[d] = ann_s - ann_b
    return {
        "available": True, "months": n, "block_months": block, "draws": draws,
        "seed": int(config["bootstrap_seed"]),
        "mean_annualized_difference": float(np.mean(diffs)),
        "lower_95": float(np.quantile(diffs, 0.025)),
        "upper_95": float(np.quantile(diffs, 0.975)),
        "probability_positive": float(np.mean(diffs > 0)),
        "observed_annualized_difference": float(( (np.prod(1.0 + r_s) ** (12.0 / n) - 1.0) - (np.prod(1.0 + r_b) ** (12.0 / n) - 1.0) )),
    }


def run_stage_b(
    config: Mapping[str, Any],
    panel: Mapping[str, Any],
    stage_a: Mapping[str, Any],
    output_dir: Path,
) -> dict[str, Any]:
    market: MarketData = panel["market"]
    sessions: list[date] = panel["sessions"]
    start_session = sessions.index(date.fromisoformat(config["dates"]["first_entry_open"]))
    end_session = sessions.index(date.fromisoformat(config["dates"]["end"]))
    schedule = stage_a["_schedule"]
    primary_results = stage_a["_primary_results"]
    spy_results = stage_a["_spy_results"]
    metrics_by_key = stage_a["_metrics"]
    stage_b: dict[str, Any] = {
        "evaluated_at": datetime.now(UTC).isoformat(),
        "policies": {},
        "diagnostics": {},
        "controls": {},
        "delayed": {},
        "bootstrap": {},
        "nomination_gates": {},
    }
    # Diagnostics (four fixed one-change rules) at 10bp.
    diag_defs = diagnostic_schedules(panel["candidates"], config)
    diag_output: dict[str, Any] = {}
    for name, dcfg in diag_defs.items():
        dcfg["selections"].write_parquet(output_dir / f"diagnostic_{name}_selections.parquet", compression="zstd")
        diag_output[name] = {}
        for policy in ("carry", "zero"):
            res = simulate_portfolio(
                market, dcfg["schedule"], start_session=start_session, end_session=end_session,
                starting_capital=float(config["portfolio"]["starting_capital"]),
                portfolio_size=int(dcfg["portfolio_size"]), weight_per_name=float(dcfg["weight_per_name"]),
                cost_bps=float(config["costs_bps_per_side"]["primary"]), mode="primary",
                unresolved_policy=policy, record_details=False,
                label=f"diagnostic_{name}_{policy}",
            )
            spy = spy_results[(policy, "10bp")]
            diag_output[name][policy] = _short_metrics(compute_metrics(res, config, spy_result=spy, all_sessions=sessions))
    stage_b["diagnostics"] = diag_output

    # Delayed purchases at 10bp.
    delayed_output: dict[str, Any] = {}
    for policy in ("carry", "zero"):
        res = simulate_portfolio(
            market, schedule, start_session=start_session, end_session=end_session,
            starting_capital=float(config["portfolio"]["starting_capital"]),
            portfolio_size=int(config["portfolio"]["portfolio_size"]),
            weight_per_name=float(config["portfolio"]["target_weight"]),
            cost_bps=float(config["costs_bps_per_side"]["primary"]), mode="delayed",
            unresolved_policy=policy, record_details=True, label=f"primary_delayed_{policy}_10bp",
        )
        spy = spy_results[(policy, "10bp")]
        dm = compute_metrics(res, config, spy_result=spy, all_sessions=sessions)
        delayed_output[policy] = {**_short_metrics(dm)}
        if policy == "carry":
            res["daily_df"].write_parquet(output_dir / "delayed_daily_carry.parquet", compression="zstd")
            res["fills_df"].write_parquet(output_dir / "delayed_fills_carry.parquet", compression="zstd")
            res["orders_df"].write_parquet(output_dir / "delayed_orders_carry.parquet", compression="zstd")
            res["actions_df"].write_parquet(output_dir / "delayed_actions_carry.parquet", compression="zstd")
        # Implementation drag: primary net CAGR minus delayed net CAGR, in percentage points.
        primary_cagr = metrics_by_key[(policy, "10bp")]["primary"]["cagr"]
        delayed_output[policy]["implementation_drag_points_primary_minus_delayed"] = float((primary_cagr - dm["cagr"]) * 100.0)
    stage_b["delayed"] = delayed_output

    # Yearly/rolling/drop-best/2024 slices and bootstrap for each policy.
    for policy in ("carry", "zero"):
        p_res = primary_results[(policy, "10bp")]
        s_res = spy_results[(policy, "10bp")]
        p_nav = np.asarray(p_res["daily_nav"], dtype=np.float64)
        s_nav = np.asarray(s_res["daily_nav"], dtype=np.float64)
        dates = list(p_res["daily_dates"])
        years = sorted({d.year for d in dates})
        rolling_rows = []
        yearly_rows = []
        for y in years:
            idx = [i for i, d in enumerate(dates) if d.year == y]
            if not idx:
                continue
            base_s = float(p_nav[idx[0] - 1]) if idx[0] > 0 else float(config["portfolio"]["starting_capital"])
            base_b = float(s_nav[idx[0] - 1]) if idx[0] > 0 else float(config["portfolio"]["starting_capital"])
            yearly_rows.append({
                "year": y,
                "strategy_return": float(p_nav[idx[-1]] / base_s - 1.0),
                "spy_return": float(s_nav[idx[-1]] / base_b - 1.0),
                "excess_return": float(p_nav[idx[-1]] / base_s - s_nav[idx[-1]] / base_b),
            })
        rolling_s = _rolling_12m(dates, p_nav, int(config["stage_b"]["rolling_return_months"]))
        rolling_b = _rolling_12m(dates, s_nav, int(config["stage_b"]["rolling_return_months"]))
        rolling_b_map = {r["end_month"]: r["return"] for r in rolling_b}
        for r in rolling_s:
            r["spy_return"] = rolling_b_map.get(r["end_month"])
        drop = _drop_best_year(dates, p_nav, s_nav, float(config["portfolio"]["starting_capital"]), sessions)
        slice_2024 = _calendar_slice_2024(dates, p_nav, s_nav, float(config["portfolio"]["starting_capital"]))
        bootstrap = _block_bootstrap(sessions, dates, p_nav, s_nav, float(config["portfolio"]["starting_capital"]), config)
        stage_b["policies"][policy] = {
            "yearly": yearly_rows, "rolling_12m_monthly": rolling_s,
            "drop_best_relative_year": drop, "slice_2024": slice_2024,
            "bootstrap": bootstrap,
        }
    # 5bp bridge 2024 slice.
    p5 = primary_results[("carry", "5bp_bridge")]
    s5 = spy_results[("carry", "5bp_bridge")]
    dates = list(p5["daily_dates"])
    stage_b["slice_2024_5bp_bridge"] = _calendar_slice_2024(
        dates, np.asarray(p5["daily_nav"]), np.asarray(s5["daily_nav"]),
        float(config["portfolio"]["starting_capital"]),
    )
    # Controls: 200 random portfolios from each same-date eligible set.
    eligible_by_date = eligible_pool_by_date(panel["candidates"])
    control_count = int(config["stage_b"]["control_count"])
    control_rows: list[dict[str, Any]] = []
    control_selection_chunks: list[pl.DataFrame] = []
    cost_primary = float(config["costs_bps_per_side"]["primary"])
    cost_zero = float(config["costs_bps_per_side"]["zero"])
    control_dir = output_dir / "controls"
    control_dir.mkdir(parents=True, exist_ok=True)
    for control_id in range(control_count):
        seed, ctrl_schedule = generate_control_schedule(eligible_by_date, config, control_id)
        row = {"control_id": control_id, "seed": seed}
        for policy in ("carry", "zero"):
            net = simulate_portfolio(
                market, ctrl_schedule, start_session=start_session, end_session=end_session,
                starting_capital=float(config["portfolio"]["starting_capital"]),
                portfolio_size=int(config["portfolio"]["portfolio_size"]),
                weight_per_name=float(config["portfolio"]["target_weight"]),
                cost_bps=cost_primary, mode="primary", unresolved_policy=policy,
                record_details=False, label=f"control_{control_id}_{policy}_net",
            )
            gross = simulate_portfolio(
                market, ctrl_schedule, start_session=start_session, end_session=end_session,
                starting_capital=float(config["portfolio"]["starting_capital"]),
                portfolio_size=int(config["portfolio"]["portfolio_size"]),
                weight_per_name=float(config["portfolio"]["target_weight"]),
                cost_bps=cost_zero, mode="primary", unresolved_policy=policy,
                record_details=False, label=f"control_{control_id}_{policy}_gross",
            )
            nm = compute_metrics(net, config, all_sessions=sessions)
            gm = compute_metrics(gross, config, all_sessions=sessions)
            row[f"net_cagr_{policy}"] = nm["cagr"]
            row[f"gross_cagr_{policy}"] = gm["cagr"]
            row[f"net_total_return_{policy}"] = nm["total_return"]
            row[f"gross_total_return_{policy}"] = gm["total_return"]
            row[f"net_costs_{policy}"] = nm["costs_dollars"]
            row[f"turnover_{policy}"] = float(net.get("buy_notional", 0.0) + net.get("sell_notional", 0.0)) / float(np.mean(net["daily_nav"]))
            row[f"fills_{policy}"] = int(net.get("fills", 0))
            row[f"unresolved_end_{policy}"] = float(net.get("unresolved_value", 0.0))
        control_rows.append(row)
        sel_dates = []
        sel_ranks = []
        sel_assets = []
        sel_tickers = []
        for signal_date in sorted(ctrl_schedule):
            for rank, a in enumerate(ctrl_schedule[signal_date], 1):
                sel_dates.append(signal_date)
                sel_ranks.append(rank)
                sel_assets.append(int(a))
                sel_tickers.append(market.tickers[int(a)])
        control_selection_chunks.append(pl.DataFrame({
            "control_id": np.full(len(sel_assets), control_id, dtype=np.int32),
            "signal_date": pl.Series(sel_dates, dtype=pl.Date),
            "rank": np.asarray(sel_ranks, dtype=np.int16),
            "asset_id": np.asarray(sel_assets, dtype=np.int32),
            "ticker": sel_tickers,
        }))
    controls_df = pl.DataFrame(control_rows).sort("control_id")
    controls_df.write_parquet(output_dir / "control_returns.parquet", compression="zstd")
    if control_selection_chunks:
        pl.concat(control_selection_chunks, how="vertical").write_parquet(
            output_dir / "control_selections.parquet", compression="zstd"
        )
    for policy in ("carry", "zero"):
        net_vals = controls_df[f"net_cagr_{policy}"].to_numpy()
        gross_vals = controls_df[f"gross_cagr_{policy}"].to_numpy()
        primary_net_cagr = metrics_by_key[(policy, "10bp")]["primary"]["cagr"]
        primary_gross_cagr = metrics_by_key[(policy, "0bp")]["primary"]["cagr"]
        p95 = float(np.quantile(net_vals, 0.95))
        stage_b["controls"][policy] = {
            "count": len(net_vals), "seed": int(config["stage_b"]["control_seed"]),
            "net_cagr_median": float(np.median(net_vals)),
            "net_cagr_p95": p95,
            "net_cagr_min": float(np.min(net_vals)),
            "net_cagr_max": float(np.max(net_vals)),
            "primary_net_cagr": primary_net_cagr,
            "primary_net_percentile": float(np.mean(net_vals <= primary_net_cagr)),
            "primary_exceeds_net_p95": bool(primary_net_cagr > p95),
            "gross_cagr_median": float(np.median(gross_vals)),
            "gross_cagr_p95": float(np.quantile(gross_vals, 0.95)),
            "primary_gross_cagr": primary_gross_cagr,
            "primary_gross_percentile": float(np.mean(gross_vals <= primary_gross_cagr)),
            "primary_turnover_ratio": float(metrics_by_key[(policy, "10bp")]["primary"]["gross_buy_notional"] + metrics_by_key[(policy, "10bp")]["primary"]["gross_sell_notional"]) / float(np.mean(primary_results[(policy, "10bp")]["daily_nav"])),
            "control_turnover_median": float(np.median(controls_df[f"turnover_{policy}"].to_numpy())),
            "control_turnover_p95": float(np.quantile(controls_df[f"turnover_{policy}"].to_numpy(), 0.95)),
        }

    # Beta/issuer concentration/contributors are added by verification/report helpers.
    # Stage B nomination gates under each policy.
    gates_cfg = config["gates"]
    nomination_by_policy: dict[str, Any] = {}
    for policy in ("carry", "zero"):
        m10 = metrics_by_key[(policy, "10bp")]["primary"]
        s10 = metrics_by_key[(policy, "10bp")]["spy"]
        m25 = metrics_by_key[(policy, "25bp")]["primary"]
        s25 = metrics_by_key[(policy, "25bp")]["spy"]
        classa = stage_a["classification_by_policy"][policy]
        G = classa["G_points"]
        D = classa["D_points"]
        delayed_cagr = stage_b["delayed"][policy]["cagr"]
        drop = stage_b["policies"][policy]["drop_best_relative_year"]
        controls = stage_b["controls"][policy]
        # Neighboring portfolio size beats SPY at 10bp.
        neighbor_names = ["top50_equal", "top150_equal"]
        neighbor_beats = {
            name: bool(stage_b["diagnostics"][name][policy]["cagr"] > s10["cagr"])
            for name in neighbor_names
        }
        conditions = {
            "G_at_least_2_points": bool(G >= float(gates_cfg["nomination_min_gap_points"])),
            "G_at_least_half_positive_D": bool(G >= float(gates_cfg["nomination_gap_drawdown_ratio"]) * max(D, 0.0)),
            "beats_spy_at_25bp": bool(m25["cagr"] > s25["cagr"]),
            "beats_spy_delayed_purchases": bool(delayed_cagr > s10["cagr"]),
            "beats_spy_after_dropping_best_relative_year": bool(drop["primary_beats_spy_after_drop"]),
            "primary_exceeds_net_control_p95": bool(controls["primary_exceeds_net_p95"]),
            "at_least_one_neighbor_size_beats_spy": bool(any(neighbor_beats.values())),
        }
        passed = all(conditions.values())
        nomination_by_policy[policy] = {
            "conditions": conditions, "passed": passed,
            "G_points": G, "D_points": D,
            "neighbor_beats_spy": neighbor_beats,
            "failed_conditions": [k for k, v in conditions.items() if not v],
        }
    stage_b["nomination_gates"]["by_policy"] = nomination_by_policy
    carry_pass = nomination_by_policy["carry"]["passed"]
    zero_pass = nomination_by_policy["zero"]["passed"]
    if carry_pass != zero_pass:
        action = "INCONCLUSIVE"
        reason = "zero-recovery unresolved-value assumption changed the Stage B decision"
    elif carry_pass and zero_pass:
        action = "NOMINATE_FOR_INDEPENDENT_REVIEW"
        reason = "all frozen Stage A and Stage B conditions hold under both unresolved-value assumptions"
    else:
        action = "NO_ADVANCE"
        reason = "at least one frozen Stage B condition failed under both unresolved-value assumptions"
    stage_b["decision"] = action
    stage_b["reason"] = reason
    write_json(output_dir / "stage_b_summary.json", _jsonify(stage_b))
    return stage_b
