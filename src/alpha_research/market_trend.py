"""AlphaStrategy02 fixed monthly SPY/SMA200 timing diagnostic."""
from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .canonical_trend import _benchmark_path, _path_metrics, _schedule
from .ledger import ExperimentLedger


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _hash_object(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def build_monthly_signals(prices: pl.DataFrame, sessions: pl.DataFrame, ticker: str, sma_sessions: int) -> pl.DataFrame:
    month_ends = (
        sessions.with_columns(pl.col("trade_date").dt.strftime("%Y-%m").alias("month"))
        .group_by("month")
        .agg(pl.col("trade_date").max().alias("signal_date"))
        .sort("signal_date")
    )
    signal = (
        prices.filter(pl.col("ticker") == ticker)
        .sort("trade_date")
        .with_columns(pl.col("close").rolling_mean(sma_sessions, min_samples=sma_sessions).alias("sma"))
        .select(pl.col("trade_date").alias("signal_date"), "close", "sma")
        .join(month_ends, on="signal_date", how="inner")
        .filter(pl.col("sma").is_not_null())
        .with_columns((pl.col("close") > pl.col("sma")).cast(pl.Int8).alias("long_state"))
    )
    return signal.select("signal_date", "close", "sma", "long_state")


def simulate_monthly_state(
    signals: Mapping[date, int],
    prices: pl.DataFrame,
    sessions: pl.DataFrame,
    *,
    ticker: str,
    stage_end: date,
    one_way_cost_bps: float,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    all_dates = sessions["trade_date"].to_list()
    schedule = _schedule(sorted(signals), all_dates, stage_end)
    spy = prices.filter(pl.col("ticker") == ticker).sort("session_no")
    opens = np.full(sessions.height, np.nan)
    closes = np.full(sessions.height, np.nan)
    for session_no, open_price, close_price in spy.select("session_no", "open", "close").iter_rows():
        opens[int(session_no)] = float(open_price)
        closes[int(session_no)] = float(close_price)
    if not np.all(np.isfinite(opens)) or not np.all(np.isfinite(closes)):
        raise ValueError("SPY does not cover every global session")

    cost_fraction = one_way_cost_bps / 10_000.0
    cash = 1.0
    shares = 0.0
    path_rows: list[dict[str, Any]] = []
    period_rows: list[dict[str, Any]] = []
    for index, (signal_date, entry_index, exit_index) in enumerate(schedule):
        open_price = opens[entry_index]
        current_risky = shares * open_price
        equity_before_cost = cash + current_risky
        state = int(signals[signal_date])
        net_equity = equity_before_cost
        for _ in range(100):
            target_risky = state * net_equity
            traded = abs(target_risky - current_risky)
            updated = equity_before_cost - cost_fraction * traded
            if abs(updated - net_equity) <= max(1e-12, equity_before_cost * 1e-12):
                net_equity = updated
                break
            net_equity = updated
        else:
            raise RuntimeError("market-trend cost sizing did not converge")
        transaction_cost = equity_before_cost - net_equity
        target_risky = state * net_equity
        shares = target_risky / open_price
        cash = net_equity - target_risky
        last_day = exit_index if index == len(schedule) - 1 else exit_index - 1
        for day_index in range(entry_index, last_day + 1):
            risky_value = shares * closes[day_index]
            path_rows.append(
                {
                    "trade_date": all_dates[day_index],
                    "equity": cash + risky_value,
                    "long_state": state,
                    "cash": cash,
                    "risky_value": risky_value,
                }
            )
        next_value = shares * (closes[exit_index] if index == len(schedule) - 1 else opens[exit_index])
        capital_after_period = cash + next_value
        if index == len(schedule) - 1 and shares:
            capital_after_period -= cost_fraction * next_value
            shares = 0.0
            cash = capital_after_period
            path_rows[-1]["equity"] = capital_after_period
            path_rows[-1]["cash"] = capital_after_period
            path_rows[-1]["risky_value"] = 0.0
        period_rows.append(
            {
                "signal_date": signal_date,
                "entry_date": all_dates[entry_index],
                "exit_date": all_dates[exit_index],
                "long_state": state,
                "capital_before_cost": equity_before_cost,
                "capital_after_period": capital_after_period,
                "period_return": capital_after_period / equity_before_cost - 1.0,
                "transaction_cost": transaction_cost,
                "membership_turnover": float(abs(state - (int(signals[schedule[index - 1][0]]) if index else 0))),
                "holdings": state,
            }
        )
    return pl.DataFrame(path_rows), pl.DataFrame(period_rows)


def run(config_path: Path, output: Path) -> dict[str, Any]:
    config = json.loads(config_path.read_text())
    source = Path(config["source_artifact"])
    price_path = source / "daily_prices.parquet"
    session_path = source / "sessions.parquet"
    quality_path = source / "quality.json"
    quality = json.loads(quality_path.read_text())
    if quality.get("includes_contextual_2025") or quality.get("end") > config["source_end"]:
        raise RuntimeError("AlphaStrategy02 refuses source containing sealed dates")
    prices = pl.read_parquet(price_path)
    sessions = pl.read_parquet(session_path)
    output.mkdir(parents=True, exist_ok=False)
    ledger = ExperimentLedger(output / "experiments.sqlite")
    config_hash = _hash_object(config)
    signals = build_monthly_signals(prices, sessions, config["ticker"], int(config["sma_sessions"]))
    all_sessions = sessions["trade_date"].to_list()
    last_index = {value: index for index, value in enumerate(all_sessions)}
    signals = signals.filter(
        pl.col("signal_date").map_elements(
            lambda value: last_index[value] + 1 < len(all_sessions), return_dtype=pl.Boolean
        )
    )
    state_map = dict(zip(signals["signal_date"].to_list(), signals["long_state"].to_list(), strict=True))
    stage_end = date.fromisoformat(config["source_end"])
    strategies: dict[str, tuple[pl.DataFrame, pl.DataFrame]] = {}
    for label, cost in (
        ("spy_sma200", float(config["base_one_way_cost_bps"])),
        ("spy_sma200_stress", float(config["stress_one_way_cost_bps"])),
    ):
        trial_id = f"{config['study_id']}:{label}"
        ledger.append(
            trial_id,
            "registered",
            {
                "study_id": config["study_id"],
                "trial_kind": "fixed_strategy",
                "label": label,
                "config_hash": config_hash,
                "one_way_cost_bps": cost,
            },
        )
        try:
            strategies[label] = simulate_monthly_state(
                state_map,
                prices,
                sessions,
                ticker=config["ticker"],
                stage_end=stage_end,
                one_way_cost_bps=cost,
            )
            ledger.outcome(trial_id, "completed", {"label": label})
        except Exception as exc:
            ledger.outcome(
                trial_id,
                "errored",
                {"label": label, "error_type": type(exc).__name__, "message": str(exc)},
            )
            raise
    primary_path, primary_periods = strategies["spy_sma200"]
    stress_path, stress_periods = strategies["spy_sma200_stress"]
    first_date = primary_path["trade_date"].min()
    benchmark_trial = f"{config['study_id']}:spy_buy_hold"
    ledger.append(
        benchmark_trial,
        "registered",
        {
            "study_id": config["study_id"],
            "trial_kind": "benchmark",
            "label": "spy_buy_hold",
            "config_hash": config_hash,
        },
    )
    try:
        benchmark_path = _benchmark_path(
            prices,
            sessions,
            config["ticker"],
            first_date,
            stage_end,
            float(config["base_one_way_cost_bps"]),
        )
        ledger.outcome(benchmark_trial, "completed", {"label": "spy_buy_hold"})
    except Exception as exc:
        ledger.outcome(
            benchmark_trial,
            "errored",
            {"label": "spy_buy_hold", "error_type": type(exc).__name__, "message": str(exc)},
        )
        raise
    empty_periods = pl.DataFrame(
        schema={"entry_date": pl.Date, "membership_turnover": pl.Float64, "holdings": pl.Int64}
    )
    full_primary = _path_metrics(primary_path, primary_periods, first_date, stage_end)
    full_stress = _path_metrics(stress_path, stress_periods, first_date, stage_end)
    full_benchmark = _path_metrics(benchmark_path, empty_periods, first_date, stage_end)

    yearly_rows: list[dict[str, Any]] = []
    for year in sorted(set(primary_path["trade_date"].dt.year().to_list())):
        year_start = max(first_date, date(year, 1, 1))
        year_end = min(stage_end, date(year, 12, 31))
        for label, path, periods in (
            ("spy_sma200", primary_path, primary_periods),
            ("spy_sma200_stress", stress_path, stress_periods),
            ("spy_buy_hold", benchmark_path, empty_periods),
        ):
            yearly_rows.append(
                {"strategy": label, "year": year, **_path_metrics(path, periods, year_start, year_end)}
            )
    yearly = pl.DataFrame(yearly_rows)

    rng = np.random.default_rng(int(config["control_seed"]))
    observed_states = signals["long_state"].to_numpy()
    signal_dates = signals["signal_date"].to_list()
    controls: list[dict[str, Any]] = []
    for control_id in range(int(config["control_count"])):
        trial_id = f"{config['study_id']}:control:{control_id:03d}"
        ledger.append(
            trial_id,
            "registered",
            {
                "study_id": config["study_id"],
                "trial_kind": "matched_control",
                "control_id": control_id,
                "config_hash": config_hash,
            },
        )
        permuted = rng.permutation(observed_states)
        control_map = dict(zip(signal_dates, permuted.tolist(), strict=True))
        try:
            path, periods = simulate_monthly_state(
                control_map,
                prices,
                sessions,
                ticker=config["ticker"],
                stage_end=stage_end,
                one_way_cost_bps=float(config["base_one_way_cost_bps"]),
            )
        except Exception as exc:
            ledger.outcome(
                trial_id,
                "errored",
                {"control_id": control_id, "error_type": type(exc).__name__, "message": str(exc)},
            )
            raise
        metrics = _path_metrics(path, periods, first_date, stage_end)
        ledger.outcome(
            trial_id,
            "completed",
            {"control_id": control_id, "total_return": metrics["total_return"]},
        )
        controls.append(
            {
                "control_id": control_id,
                "total_return": metrics["total_return"],
                "maximum_drawdown": metrics["maximum_drawdown"],
                "sharpe_zero_rf": metrics["sharpe_zero_rf"],
            }
        )
    control_frame = pl.DataFrame(controls)
    control_percentile = float((control_frame["total_return"] <= full_primary["total_return"]).mean())
    retention = full_primary["total_return"] / full_benchmark["total_return"] if full_benchmark["total_return"] > 0 else None
    drawdown_reduction = 1.0 - abs(full_primary["maximum_drawdown"]) / abs(full_benchmark["maximum_drawdown"])
    state_counts = {
        "long": int(signals["long_state"].sum()),
        "cash": int(signals.height - signals["long_state"].sum()),
    }
    gate_config = config["diagnostic_gates"]
    gates = {
        "net_return_positive": full_primary["total_return"] > float(gate_config["minimum_net_return"]),
        "stress_net_return_positive": full_stress["total_return"] > float(gate_config["minimum_stress_net_return"]),
        "return_retention_at_least_70pct": retention is not None and retention >= float(gate_config["minimum_return_retention_fraction"]),
        "drawdown_reduction_at_least_20pct": drawdown_reduction >= float(gate_config["minimum_drawdown_reduction_fraction"]),
        "sharpe_above_buy_hold": full_primary["sharpe_zero_rf"] > full_benchmark["sharpe_zero_rf"],
        "control_percentile_at_least_95": control_percentile >= float(gate_config["minimum_control_percentile"]),
        "both_states_observed": min(state_counts.values()) >= int(config["minimum_signals_per_state"]),
    }
    gates["passed"] = all(gates.values())

    signals.write_parquet(output / "monthly_signals.parquet", compression="zstd")
    primary_path.write_parquet(output / "strategy_path.parquet", compression="zstd")
    primary_periods.write_parquet(output / "monthly_ledger.parquet", compression="zstd")
    stress_path.write_parquet(output / "stress_path.parquet", compression="zstd")
    benchmark_path.write_parquet(output / "buy_hold_path.parquet", compression="zstd")
    control_frame.write_parquet(output / "control_metrics.parquet", compression="zstd")
    yearly.write_parquet(output / "yearly_metrics.parquet", compression="zstd")
    summary = {
        "study_id": config["study_id"],
        "evaluated_at": datetime.now(UTC).isoformat(),
        "interpretation_scope": "retrospective fixed-rule diagnostic; not independent proof",
        "sealed_2025_read": False,
        "config_hash": config_hash,
        "source_hashes": {
            "daily_prices.parquet": _hash_file(price_path),
            "sessions.parquet": _hash_file(session_path),
            "quality.json": _hash_file(quality_path),
        },
        "measurement_start": str(first_date),
        "measurement_end": str(stage_end),
        "signal_count": signals.height,
        "state_counts": state_counts,
        "primary": full_primary,
        "stress": full_stress,
        "buy_hold": full_benchmark,
        "return_retention_fraction": retention,
        "drawdown_reduction_fraction": drawdown_reduction,
        "control_count": control_frame.height,
        "experiment_ledger": {
            "path": "experiments.sqlite",
            "trial_count": 3 + control_frame.height,
            "event_count": 2 * (3 + control_frame.height),
            "append_only": True,
        },
        "control_return_p95": float(control_frame["total_return"].quantile(0.95, interpolation="linear")),
        "control_percentile": control_percentile,
        "gates": gates,
        "decision": "coherent_candidate" if gates["passed"] else "diagnostic_failure",
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True, default=str) + "\n")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/alphastrategy02_spy_sma200.json")
    parser.add_argument("--output", default="artifacts/alphastrategy02/diagnostic")
    args = parser.parse_args()
    print(json.dumps(run(Path(args.config), Path(args.output)), indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
