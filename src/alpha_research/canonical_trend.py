"""AlphaSearch03 fixed canonical-trend portfolio study.

The module has no broker or live path. Stage one can read only source years up
to 2024. Contextual 2025 construction is a separate command guarded by the
persisted stage-one decision.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
from datetime import UTC, date, datetime
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Any, Mapping
from uuid import uuid4

import numpy as np
import polars as pl
from scipy.stats import spearmanr

from .ledger import ExperimentLedger


ARM_SCORE_COLUMNS = {
    "mom_12_1": "mom_12_1",
    "mom_6_1": "mom_6_1",
    "mom_12_1_above_sma200": "mom_12_1",
    "multi_horizon": "multi_horizon",
    "breakout_126": "breakout_126",
}


def load_config(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text())


def _hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_paths(config: Mapping[str, Any], include_contextual: bool) -> list[Path]:
    last_year = max(config["source_years"]) if include_contextual else date.fromisoformat(config["stage_one_end"]).year
    paths = [Path(f"shared/history/us-stocks-daily-adjusted-{year}.csv.gz") for year in config["source_years"] if year <= last_year]
    missing = [str(path) for path in paths if not path.exists()]
    if missing:
        raise FileNotFoundError(f"missing frozen source files: {missing}")
    return paths


def _between(column: str, period: list[str]) -> pl.Expr:
    return pl.col(column).is_between(date.fromisoformat(period[0]), date.fromisoformat(period[1]))


def build_panel(config: Mapping[str, Any], output: Path, *, include_contextual: bool = False) -> dict[str, Any]:
    """Build month-end candidate and daily-price artifacts."""
    paths = _source_paths(config, include_contextual)
    raw_all = pl.scan_csv([str(path) for path in paths], try_parse_dates=True).select(
        "ticker", "trade_date", "open", "high", "close", "volume"
    )
    raw_rows = int(raw_all.select(pl.len()).collect().item())
    duplicate_keys = int(
        raw_all.group_by("ticker", "trade_date").len().filter(pl.col("len") > 1)
        .select(pl.len()).collect().item()
    )
    invalid_rows = int(
        raw_all.filter(
            pl.col("ticker").is_null() | pl.col("trade_date").is_null()
            | ~pl.col("open").is_finite() | ~pl.col("high").is_finite()
            | ~pl.col("close").is_finite() | ~pl.col("volume").is_finite()
            | (pl.col("open") <= 0) | (pl.col("high") <= 0)
            | (pl.col("close") <= 0) | (pl.col("volume") < 0)
        ).select(pl.len()).collect().item()
    )
    raw = raw_all.filter(
        pl.col("ticker").is_not_null() & pl.col("trade_date").is_not_null()
        & pl.col("open").is_finite() & pl.col("high").is_finite()
        & pl.col("close").is_finite() & pl.col("volume").is_finite()
        & (pl.col("open") > 0) & (pl.col("high") > 0)
        & (pl.col("close") > 0) & (pl.col("volume") >= 0)
    )
    sessions = raw.select("trade_date").unique().sort("trade_date").with_row_index("session_no").collect()
    month_ends = (
        sessions.with_columns(
            pl.col("trade_date").dt.strftime("%Y-%m").alias("month")
        ).group_by("month").agg(pl.col("trade_date").max().alias("trade_date"))
        .sort("trade_date")["trade_date"].to_list()
    )
    frame = raw.join(sessions.lazy(), on="trade_date", how="inner").sort(["ticker", "trade_date"])
    close = pl.col("close")
    g = "ticker"
    features = frame.with_columns([
        close.shift(21).over(g).alias("_close_21"),
        close.shift(63).over(g).alias("_close_63"),
        close.shift(126).over(g).alias("_close_126"),
        close.shift(252).over(g).alias("_close_252"),
        pl.col("session_no").shift(252).over(g).alias("_session_252"),
        close.rolling_mean(200, min_samples=200).over(g).alias("sma_200"),
        pl.col("high").shift(1).rolling_max(126, min_samples=126).over(g).alias("_prior_high_126"),
        (close * pl.col("volume")).rolling_mean(20, min_samples=20).over(g).alias("avg_dollar_volume_20d"),
        pl.col("open").shift(-1).over(g).alias("_future_open_1"),
        pl.col("open").shift(-22).over(g).alias("_future_open_22"),
        pl.col("session_no").shift(-1).over(g).alias("_future_session_1"),
        pl.col("session_no").shift(-22).over(g).alias("_future_session_22"),
    ]).with_columns([
        (close / pl.col("_close_21") - 1).alias("return_21"),
        (close / pl.col("_close_63") - 1).alias("return_63"),
        (close / pl.col("_close_126") - 1).alias("return_126"),
        (pl.col("_close_21") / pl.col("_close_252") - 1).alias("mom_12_1"),
        (pl.col("_close_21") / pl.col("_close_126") - 1).alias("mom_6_1"),
        (close / pl.col("_prior_high_126") - 1).alias("breakout_126"),
        pl.when(
            (pl.col("_future_session_1") == pl.col("session_no") + 1)
            & (pl.col("_future_session_22") == pl.col("session_no") + 22)
        ).then(pl.col("_future_open_22") / pl.col("_future_open_1") - 1)
        .alias("forward_open_return_21"),
    ])
    excluded = list(config["excluded_candidate_tickers"])
    monthly = features.filter(
        pl.col("trade_date").is_in(month_ends)
        & (pl.col("session_no") - pl.col("_session_252") == int(config["required_exact_history_sessions"]))
        & (pl.col("close") >= float(config["minimum_close"]))
        & (pl.col("avg_dollar_volume_20d") >= float(config["minimum_avg_dollar_volume_20d"]))
        & (pl.col("volume") > float(config["minimum_volume"]))
        & ~pl.col("ticker").is_in(excluded)
        & pl.all_horizontal([
            pl.col(name).is_finite() for name in ("mom_12_1", "mom_6_1", "return_21", "return_63", "return_126", "sma_200", "breakout_126")
        ])
    ).with_columns([
        pl.col(name).rank(method="average").over("trade_date").truediv(pl.len().over("trade_date")).alias(f"_rank_{name}")
        for name in ("return_21", "return_63", "return_126", "mom_12_1")
    ]).with_columns(
        pl.mean_horizontal("_rank_return_21", "_rank_return_63", "_rank_return_126", "_rank_mom_12_1").alias("multi_horizon")
    ).select(
        "ticker", "trade_date", "session_no", "close", "volume", "avg_dollar_volume_20d",
        "sma_200", "mom_12_1", "mom_6_1", "return_21", "return_63", "return_126",
        "breakout_126", "multi_horizon", "forward_open_return_21"
    ).collect()
    output.mkdir(parents=True, exist_ok=True)
    monthly.write_parquet(output / "monthly_candidates.parquet", compression="zstd")
    prices = frame.select("ticker", "trade_date", "session_no", "open", "close").collect()
    prices.write_parquet(output / "daily_prices.parquet", compression="zstd")
    sessions.write_parquet(output / "sessions.parquet", compression="zstd")
    validation_counts = monthly.filter(_between("trade_date", config["validation"])).group_by("trade_date").len()
    benchmark_rows = prices.filter(pl.col("ticker") == config["benchmark"])
    quality = {
        "study_id": config["study_id"],
        "built_at": datetime.now(UTC).isoformat(),
        "includes_contextual_2025": include_contextual,
        "source_files": [path.name for path in paths],
        "source_file_sizes": {path.name: path.stat().st_size for path in paths},
        "source_file_sha256": {path.name: _file_hash(path) for path in paths},
        "raw_rows": raw_rows,
        "invalid_rows_excluded": invalid_rows,
        "duplicate_ticker_dates": duplicate_keys,
        "sessions": sessions.height,
        "start": str(sessions["trade_date"].min()),
        "end": str(sessions["trade_date"].max()),
        "candidate_rows": monthly.height,
        "candidate_tickers": monthly["ticker"].n_unique(),
        "candidate_signal_dates": monthly["trade_date"].n_unique(),
        "validation_signal_dates": validation_counts.height,
        "validation_mean_candidates": float(validation_counts["len"].mean()) if validation_counts.height else 0.0,
        "benchmark_rows": benchmark_rows.height,
        "benchmark_exact_calendar": benchmark_rows.height == sessions.height,
        "config_hash": _hash(config),
    }
    quality["passed"] = bool(
        duplicate_keys == 0
        and quality["benchmark_exact_calendar"]
        and quality["validation_signal_dates"] >= 10
        and quality["validation_mean_candidates"] >= float(config["validation_gates"]["minimum_mean_candidates"])
    )
    (output / "quality.json").write_text(json.dumps(quality, indent=2, sort_keys=True))
    return quality


def _next_session_map(sessions: list[date]) -> dict[date, date]:
    return dict(zip(sessions[:-1], sessions[1:]))


def select_arms(candidates: pl.DataFrame, config: Mapping[str, Any], stage_end: date) -> pl.DataFrame:
    sessions = sorted(candidates["trade_date"].unique().to_list())
    rows: list[dict[str, Any]] = []
    top_n = int(config["portfolio_size"])
    for signal_date in sessions:
        current = candidates.filter(pl.col("trade_date") == signal_date)
        for arm in config["arms"]:
            eligible = current
            if arm == "mom_12_1_above_sma200":
                eligible = eligible.filter(pl.col("close") > pl.col("sma_200"))
            score_column = ARM_SCORE_COLUMNS[arm]
            selected = eligible.sort([score_column, "ticker"], descending=[True, False]).head(top_n)
            rows.extend({
                "arm": arm,
                "signal_date": signal_date,
                "ticker": row["ticker"],
                "score": float(row[score_column]),
                "candidate_count": eligible.height,
                "rank": rank,
            } for rank, row in enumerate(selected.iter_rows(named=True), 1))
    return pl.DataFrame(rows)


def select_controls(candidates: pl.DataFrame, config: Mapping[str, Any]) -> pl.DataFrame:
    rows: list[dict[str, Any]] = []
    top_n = int(config["portfolio_size"])
    dates = sorted(candidates["trade_date"].unique().to_list())
    by_date = {d: candidates.filter(pl.col("trade_date") == d).sort("ticker")["ticker"].to_list() for d in dates}
    for control_id in range(int(config["control_count"])):
        rng = np.random.default_rng(int(config["control_seed"]) + control_id)
        for signal_date in dates:
            names = by_date[signal_date]
            take = min(top_n, len(names))
            chosen = rng.choice(len(names), size=take, replace=False)
            rows.extend({
                "control_id": control_id,
                "seed": int(config["control_seed"]) + control_id,
                "signal_date": signal_date,
                "ticker": names[int(index)],
                "rank": rank,
                "candidate_count": len(names),
            } for rank, index in enumerate(chosen, 1))
    return pl.DataFrame(rows)


def _price_matrices(prices: pl.DataFrame, tickers: set[str], sessions: pl.DataFrame) -> tuple[dict[str, int], np.ndarray, np.ndarray]:
    ordered = sorted(tickers)
    ticker_index = {ticker: index for index, ticker in enumerate(ordered)}
    n_sessions = sessions.height
    opens = np.full((len(ordered), n_sessions), np.nan)
    closes = np.full((len(ordered), n_sessions), np.nan)
    subset = prices.filter(pl.col("ticker").is_in(ordered)).select("ticker", "session_no", "open", "close")
    for ticker, session_no, open_price, close_price in subset.iter_rows():
        row = ticker_index[ticker]
        opens[row, int(session_no)] = float(open_price)
        closes[row, int(session_no)] = float(close_price)
    return ticker_index, opens, closes


def _schedule(signal_dates: list[date], all_sessions: list[date], stage_end: date) -> list[tuple[date, int, int]]:
    session_index = {d: i for i, d in enumerate(all_sessions)}
    usable = [(d, session_index[d] + 1) for d in signal_dates if session_index[d] + 1 < len(all_sessions) and all_sessions[session_index[d] + 1] <= stage_end]
    return [(signal_date, entry, usable[i + 1][1] if i + 1 < len(usable) else session_index[stage_end]) for i, (signal_date, entry) in enumerate(usable)]


def _selection_map(frame: pl.DataFrame, id_column: str, id_value: Any) -> dict[date, list[str]]:
    selected = frame.filter(pl.col(id_column) == id_value)
    return {
        d: selected.filter(pl.col("signal_date") == d).sort("rank")["ticker"].to_list()
        for d in sorted(selected["signal_date"].unique().to_list())
    }


def _exit_values(row_ids: np.ndarray, entry_prices: np.ndarray, exit_index: int, opens: np.ndarray, closes: np.ndarray) -> tuple[np.ndarray, int]:
    values = opens[row_ids, exit_index].copy()
    missing = ~np.isfinite(values)
    missing_count = int(missing.sum())
    if missing_count:
        for position in np.flatnonzero(missing):
            history = closes[row_ids[position], : exit_index + 1]
            valid = np.flatnonzero(np.isfinite(history))
            values[position] = history[valid[-1]] if len(valid) else entry_prices[position]
    return values, missing_count


def simulate_daily(
    selections: dict[date, list[str]], sessions: pl.DataFrame, ticker_index: dict[str, int],
    opens: np.ndarray, closes: np.ndarray, stage_end: date, portfolio_size: int,
    one_way_cost_bps: float,
) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    all_dates = sessions["trade_date"].to_list()
    schedule = _schedule(sorted(selections), all_dates, stage_end)
    capital = 1.0
    previous_names: set[str] = set()
    path_rows: list[dict[str, Any]] = []
    period_rows: list[dict[str, Any]] = []
    missing_entry = missing_exit = position_slots = 0
    for period_index, (signal_date, entry_index, exit_index) in enumerate(schedule):
        names = selections.get(signal_date, [])[:portfolio_size]
        row_ids = np.array([ticker_index[name] for name in names if name in ticker_index], dtype=int)
        chosen_names = [name for name in names if name in ticker_index]
        entry_prices = opens[row_ids, entry_index] if len(row_ids) else np.array([], dtype=float)
        valid_entry = np.isfinite(entry_prices)
        period_missing_entry = int((~valid_entry).sum()) + (portfolio_size - len(names))
        period_missing_exit = 0
        missing_entry += period_missing_entry
        position_slots += portfolio_size
        row_ids = row_ids[valid_entry]
        entry_prices = entry_prices[valid_entry]
        active_names = {name for name, valid in zip(chosen_names, valid_entry) if valid}
        if period_index == 0:
            traded_sides = len(active_names) / portfolio_size
        else:
            overlap = len(previous_names & active_names) / portfolio_size
            traded_sides = max(0.0, 2.0 * (1.0 - overlap))
        cost_rate = (one_way_cost_bps / 10_000.0) * traded_sides
        capital_before_cost = capital
        capital *= 1.0 - cost_rate
        cash_slots = portfolio_size - len(row_ids)
        last_marks = entry_prices.copy()
        last_day = exit_index if period_index == len(schedule) - 1 else exit_index - 1
        for day_index in range(entry_index, last_day + 1):
            if len(row_ids):
                marks = closes[row_ids, day_index]
                good = np.isfinite(marks)
                last_marks[good] = marks[good]
                factor = (float(np.sum(last_marks / entry_prices)) + cash_slots) / portfolio_size
            else:
                factor = 1.0
            path_rows.append({"trade_date": all_dates[day_index], "equity": capital * factor})
        if period_index < len(schedule) - 1:
            exit_values, misses = _exit_values(row_ids, entry_prices, exit_index, opens, closes)
            missing_exit += misses
            period_missing_exit = misses
            factor = (float(np.sum(exit_values / entry_prices)) + cash_slots) / portfolio_size if len(row_ids) else 1.0
            capital *= factor
        else:
            period_missing_exit = int((~np.isfinite(closes[row_ids, exit_index])).sum()) if len(row_ids) else 0
            missing_exit += period_missing_exit
            capital = path_rows[-1]["equity"] if path_rows else capital
            final_cost = one_way_cost_bps / 10_000.0 * (len(active_names) / portfolio_size)
            capital *= 1.0 - final_cost
            if path_rows:
                path_rows[-1]["equity"] = capital
        period_rows.append({
            "signal_date": signal_date,
            "entry_date": all_dates[entry_index],
            "exit_date": all_dates[exit_index],
            "holdings": len(active_names),
            "membership_turnover": traded_sides / 2.0 if period_index else traded_sides,
            "cost_rate": cost_rate,
            "capital_before_cost": capital_before_cost,
            "capital_after_period": capital,
            "position_slots": portfolio_size,
            "missing_entries": period_missing_entry,
            "missing_exits": period_missing_exit,
        })
        previous_names = active_names
    exception = {
        "position_slots": position_slots,
        "missing_entries": missing_entry,
        "missing_exits": missing_exit,
        "missing_entry_or_exit_fraction": (missing_entry + missing_exit) / position_slots if position_slots else 1.0,
    }
    return pl.DataFrame(path_rows), pl.DataFrame(period_rows), exception


def simulate_periodic(
    selections: dict[date, list[str]], sessions: pl.DataFrame, ticker_index: dict[str, int],
    opens: np.ndarray, closes: np.ndarray, stage_end: date, portfolio_size: int,
    one_way_cost_bps: float,
) -> float:
    all_dates = sessions["trade_date"].to_list()
    schedule = _schedule(sorted(selections), all_dates, stage_end)
    capital = 1.0
    previous_names: set[str] = set()
    for period_index, (signal_date, entry_index, exit_index) in enumerate(schedule):
        names = selections.get(signal_date, [])[:portfolio_size]
        row_ids = np.array([ticker_index[name] for name in names if name in ticker_index], dtype=int)
        chosen_names = [name for name in names if name in ticker_index]
        entry_prices = opens[row_ids, entry_index] if len(row_ids) else np.array([], dtype=float)
        valid = np.isfinite(entry_prices)
        row_ids, entry_prices = row_ids[valid], entry_prices[valid]
        active_names = {name for name, ok in zip(chosen_names, valid) if ok}
        traded_sides = len(active_names) / portfolio_size if period_index == 0 else 2.0 * (1.0 - len(previous_names & active_names) / portfolio_size)
        capital *= 1.0 - (one_way_cost_bps / 10_000.0) * max(0.0, traded_sides)
        cash_slots = portfolio_size - len(row_ids)
        if period_index < len(schedule) - 1:
            exit_values, _ = _exit_values(row_ids, entry_prices, exit_index, opens, closes)
        else:
            exit_values = closes[row_ids, exit_index].copy()
            bad = ~np.isfinite(exit_values)
            if bad.any():
                exit_values[bad], _ = _exit_values(row_ids[bad], entry_prices[bad], exit_index, opens, closes)
        factor = (float(np.sum(exit_values / entry_prices)) + cash_slots) / portfolio_size if len(row_ids) else 1.0
        capital *= factor
        previous_names = active_names
    capital *= 1.0 - (one_way_cost_bps / 10_000.0) * (len(previous_names) / portfolio_size)
    return capital - 1.0


def _path_metrics(path: pl.DataFrame, periods: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    before = path.filter(pl.col("trade_date") < start).sort("trade_date").tail(1)
    current = path.filter(pl.col("trade_date").is_between(start, end)).sort("trade_date")
    if current.is_empty():
        raise ValueError(f"no portfolio path between {start} and {end}")
    baseline = float(before["equity"][0]) if before.height else 1.0
    equity = current["equity"].to_numpy()
    returns = np.diff(np.r_[baseline, equity]) / np.r_[baseline, equity][:-1]
    total_return = float(equity[-1] / baseline - 1.0)
    elapsed_days = max((end - start).days + 1, 1)
    cagr = float((1.0 + total_return) ** (365.25 / elapsed_days) - 1.0) if total_return > -1 else -1.0
    volatility = float(np.std(returns, ddof=1) * math.sqrt(252)) if len(returns) > 1 else 0.0
    sharpe = float(np.mean(returns) / np.std(returns, ddof=1) * math.sqrt(252)) if len(returns) > 1 and np.std(returns, ddof=1) > 0 else 0.0
    normalized = equity / baseline
    drawdown = normalized / np.maximum.accumulate(normalized) - 1.0
    monthly = current.with_columns(pl.col("trade_date").dt.strftime("%Y-%m").alias("month")).group_by("month").agg(pl.col("equity").last()).sort("month")
    monthly_values = monthly["equity"].to_numpy()
    monthly_returns = np.diff(np.r_[baseline, monthly_values]) / np.r_[baseline, monthly_values][:-1]
    period_slice = periods.filter(pl.col("entry_date").is_between(start, end))
    return {
        "start": str(start), "end": str(end), "days": current.height,
        "total_return": total_return, "cagr": cagr, "annualized_volatility": volatility,
        "sharpe_zero_rf": sharpe, "maximum_drawdown": float(np.min(drawdown)),
        "monthly_hit_rate": float(np.mean(monthly_returns > 0)) if len(monthly_returns) else None,
        "mean_membership_turnover": float(period_slice["membership_turnover"].mean()) if period_slice.height else None,
        "mean_holdings": float(period_slice["holdings"].mean()) if period_slice.height else None,
    }


def _exception_summary(periods: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    """Summarize execution exceptions for the measurement period only."""
    current = periods.filter(pl.col("entry_date").is_between(start, end))
    position_slots = int(current["position_slots"].sum()) if current.height else 0
    missing_entries = int(current["missing_entries"].sum()) if current.height else 0
    missing_exits = int(current["missing_exits"].sum()) if current.height else 0
    return {
        "position_slots": position_slots,
        "missing_entries": missing_entries,
        "missing_exits": missing_exits,
        "missing_entry_or_exit_fraction": (
            (missing_entries + missing_exits) / position_slots if position_slots else 1.0
        ),
    }


def _benchmark_path(prices: pl.DataFrame, sessions: pl.DataFrame, ticker: str, first_date: date, end: date, one_way_bps: float) -> pl.DataFrame:
    first_index = sessions.filter(pl.col("trade_date") == first_date)["session_no"][0]
    bench = prices.filter((pl.col("ticker") == ticker) & pl.col("trade_date").is_between(first_date, end)).sort("trade_date")
    if bench.is_empty() or bench["session_no"][0] != first_index:
        raise ValueError("benchmark does not have the required entry session")
    entry = float(bench["open"][0])
    equity = (1.0 - one_way_bps / 10_000.0) * bench["close"].to_numpy() / entry
    equity[-1] *= 1.0 - one_way_bps / 10_000.0
    return pl.DataFrame({"trade_date": bench["trade_date"], "equity": equity})


def _monthly_ic(candidates: pl.DataFrame, period: list[str], config: Mapping[str, Any]) -> tuple[pl.DataFrame, dict[str, Any]]:
    rows = []
    eligible = candidates.filter(_between("trade_date", period) & pl.col("forward_open_return_21").is_finite())
    for signal_date in sorted(eligible["trade_date"].unique().to_list()):
        frame = eligible.filter(pl.col("trade_date") == signal_date)
        value = spearmanr(frame["mom_12_1"].to_numpy(), frame["forward_open_return_21"].to_numpy()).statistic
        rows.append({"signal_date": signal_date, "ic": float(value), "names": frame.height})
    daily = pl.DataFrame(rows)
    values = daily["ic"].to_numpy()
    rng = np.random.default_rng(int(config["bootstrap_seed"]))
    draws = np.mean(rng.choice(values, size=(int(config["bootstrap_draws"]), len(values)), replace=True), axis=1)
    summary = {
        "signal_dates": len(values), "mean_ic": float(np.mean(values)), "median_ic": float(np.median(values)),
        "positive_ic_fraction": float(np.mean(values > 0)),
        "bootstrap_draws": int(config["bootstrap_draws"]),
        "bootstrap_lower_95": float(np.quantile(draws, 0.025)),
        "bootstrap_upper_95": float(np.quantile(draws, 0.975)),
    }
    return daily, summary


def _register(ledger: ExperimentLedger, payload: Mapping[str, Any]) -> str:
    trial_id = str(uuid4())
    ledger.append(trial_id, "registered", payload)
    return trial_id


def evaluate(config: Mapping[str, Any], output: Path) -> dict[str, Any]:
    quality = json.loads((output / "quality.json").read_text())
    if not quality.get("passed"):
        raise RuntimeError("AlphaSearch03 source-quality gate failed")
    if quality.get("includes_contextual_2025"):
        raise RuntimeError("stage-one evaluator refuses a panel containing contextual 2025")
    ledger_path = output / "experiments.sqlite"
    if ledger_path.exists():
        with closing(sqlite3.connect(ledger_path)) as conn:
            if conn.execute("SELECT count(*) FROM experiment_events").fetchone()[0]:
                raise RuntimeError("stage-one ledger already contains events; results are immutable")
    ledger = ExperimentLedger(ledger_path)
    candidates = pl.read_parquet(output / "monthly_candidates.parquet")
    prices = pl.read_parquet(output / "daily_prices.parquet")
    sessions = pl.read_parquet(output / "sessions.parquet")
    stage_end = date.fromisoformat(config["stage_one_end"])
    arm_selections = select_arms(candidates, config, stage_end)
    control_selections = select_controls(candidates, config)
    arm_selections.write_parquet(output / "arm_selections.parquet", compression="zstd")
    control_selections.write_parquet(output / "control_selections.parquet", compression="zstd")
    required_tickers = set(arm_selections["ticker"].to_list()) | set(control_selections["ticker"].to_list()) | {config["benchmark"]}
    ticker_index, opens, closes = _price_matrices(prices, required_tickers, sessions)
    metric_rows, paths, periods_all, exceptions = [], [], [], {}
    config_hash = _hash(config)
    implementation_hash = _file_hash(Path(__file__))
    validation_start, validation_end = map(date.fromisoformat, config["validation"])
    development_start, development_end = map(date.fromisoformat, config["development"])
    for arm in config["arms"]:
        trial_id = _register(ledger, {
            "kind": "fixed_arm", "arm": arm, "config_hash": config_hash,
            "implementation_hash": implementation_hash,
        })
        try:
            selection = _selection_map(arm_selections, "arm", arm)
            path, periods, exception = simulate_daily(
                selection, sessions, ticker_index, opens, closes, stage_end,
                int(config["portfolio_size"]), float(config["one_way_cost_bps"]),
            )
            sensitivity_return = simulate_periodic(
                selection, sessions, ticker_index, opens, closes, stage_end,
                int(config["portfolio_size"]), float(config["sensitivity_one_way_cost_bps"]),
            )
            for split, start, end in (("development", development_start, development_end), ("validation", validation_start, validation_end)):
                metrics = _path_metrics(path, periods, start, end)
                metric_rows.append({"arm": arm, "split": split, **metrics, "sensitivity_full_path_return_10bps_side": sensitivity_return})
            paths.append(path.with_columns(pl.lit(arm).alias("arm")))
            periods_all.append(periods.with_columns(pl.lit(arm).alias("arm")))
            exceptions[arm] = exception
            ledger.outcome(trial_id, "completed", {"arm": arm, "exception_summary": exception})
        except Exception as exc:
            ledger.outcome(trial_id, "errored", {"arm": arm, "error_type": type(exc).__name__, "message": str(exc)})
            raise
    path_frame = pl.concat(paths).select("arm", "trade_date", "equity")
    period_frame = pl.concat(periods_all).select("arm", pl.exclude("arm"))
    path_frame.write_parquet(output / "daily_capital_paths.parquet", compression="zstd")
    period_frame.write_parquet(output / "rebalance_ledger.parquet", compression="zstd")
    benchmark_path = _benchmark_path(
        prices, sessions, config["benchmark"], path_frame["trade_date"].min(), stage_end,
        float(config["one_way_cost_bps"]),
    )
    benchmark_path.write_parquet(output / "benchmark_path.parquet", compression="zstd")
    benchmark_metrics = {
        "development": _path_metrics(benchmark_path, pl.DataFrame(schema={"entry_date": pl.Date, "membership_turnover": pl.Float64, "holdings": pl.Int64}), development_start, development_end),
        "validation": _path_metrics(benchmark_path, pl.DataFrame(schema={"entry_date": pl.Date, "membership_turnover": pl.Float64, "holdings": pl.Int64}), validation_start, validation_end),
    }
    metrics_frame = pl.DataFrame(metric_rows)
    metrics_frame.write_parquet(output / "arm_metrics.parquet", compression="zstd")
    monthly_ic, ic_summary = _monthly_ic(candidates, config["validation"], config)
    monthly_ic.write_parquet(output / "monthly_ic.parquet", compression="zstd")
    primary_validation = metrics_frame.filter((pl.col("arm") == config["primary_arm"]) & (pl.col("split") == "validation")).row(0, named=True)
    control_rows = []
    for control_id in range(int(config["control_count"])):
        trial_id = _register(ledger, {
            "kind": "negative_control", "control_id": control_id,
            "seed": int(config["control_seed"]) + control_id,
            "config_hash": config_hash, "implementation_hash": implementation_hash,
        })
        try:
            selection = _selection_map(control_selections, "control_id", control_id)
            full_return = simulate_periodic(
                selection, sessions, ticker_index, opens, closes, stage_end,
                int(config["portfolio_size"]), float(config["one_way_cost_bps"]),
            )
            # The validation return comes from the same continuous daily path
            # as the fixed arms. This preserves the prior-month overnight move
            # and exact turnover at the first 2024 rebalance.
            control_path, control_periods, _ = simulate_daily(
                selection, sessions, ticker_index, opens, closes, stage_end,
                int(config["portfolio_size"]), float(config["one_way_cost_bps"]),
            )
            validation_return = _path_metrics(
                control_path, control_periods, validation_start, validation_end
            )["total_return"]
            control_rows.append({"control_id": control_id, "seed": int(config["control_seed"]) + control_id, "full_path_return": full_return, "validation_return": validation_return})
            ledger.outcome(trial_id, "completed", {"control_id": control_id, "validation_return": validation_return})
        except Exception as exc:
            ledger.outcome(trial_id, "errored", {"control_id": control_id, "error_type": type(exc).__name__, "message": str(exc)})
    controls = pl.DataFrame(control_rows)
    controls.write_parquet(output / "control_returns.parquet", compression="zstd")
    control_percentile = float((controls["validation_return"] <= primary_validation["total_return"]).mean())
    gates_cfg = config["validation_gates"]
    primary_exception = exceptions[config["primary_arm"]]
    primary_validation_exception = _exception_summary(
        period_frame.filter(pl.col("arm") == config["primary_arm"]),
        validation_start,
        validation_end,
    )
    spy_validation = benchmark_metrics["validation"]
    gates = {
        "quality_passed": bool(quality["passed"]),
        "mean_candidates_at_least_minimum": quality["validation_mean_candidates"] >= float(gates_cfg["minimum_mean_candidates"]),
        "missing_entry_or_exit_fraction_at_most_maximum": primary_validation_exception["missing_entry_or_exit_fraction"] <= float(gates_cfg["maximum_missing_entry_or_exit_fraction"]),
        "mean_ic_positive": ic_summary["mean_ic"] > float(gates_cfg["minimum_mean_monthly_ic"]),
        "ic_bootstrap_lower_positive": ic_summary["bootstrap_lower_95"] > float(gates_cfg["minimum_ic_bootstrap_lower_95"]),
        "net_return_positive": primary_validation["total_return"] > float(gates_cfg["minimum_net_return"]),
        "excess_return_vs_spy_positive": primary_validation["total_return"] - spy_validation["total_return"] > float(gates_cfg["minimum_excess_return_vs_spy"]),
        "maximum_drawdown_no_worse_than_spy": primary_validation["maximum_drawdown"] >= spy_validation["maximum_drawdown"] + float(gates_cfg["maximum_drawdown_relative_to_spy"]),
        "control_percentile_at_least_95": control_percentile >= float(gates_cfg["minimum_control_percentile"]),
    }
    gates["passed"] = all(gates.values())
    summary = {
        "study_id": config["study_id"], "evaluated_at": datetime.now(UTC).isoformat(),
        "config_hash": config_hash, "implementation_hash": implementation_hash,
        "primary_arm": config["primary_arm"],
        "quality": quality, "primary_validation": primary_validation,
        "benchmark_validation": spy_validation, "primary_ic": ic_summary,
        "primary_exception_summary": primary_exception,
        "primary_validation_exception_summary": primary_validation_exception,
        "controls": {
            "count": controls.height,
            "validation_return_p95": float(controls["validation_return"].quantile(0.95, interpolation="linear")),
            "primary_percentile": control_percentile,
        },
        "gates": gates,
        "decision": "eligible_for_contextual_2025" if gates["passed"] else "stop_before_contextual_2025",
    }
    (output / "stage_one_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True, default=str))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("build-stage-one", "evaluate-stage-one"))
    parser.add_argument("--config", default="config/alphasearch03_canonical_trend.json")
    parser.add_argument("--output", default="artifacts/alphasearch03/stage_one")
    args = parser.parse_args()
    config = load_config(args.config)
    output = Path(args.output)
    result = build_panel(config, output, include_contextual=False) if args.command == "build-stage-one" else evaluate(config, output)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
