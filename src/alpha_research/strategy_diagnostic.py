"""AlphaStrategy01 retrospective diagnostic for the frozen risk-managed trend rule."""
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

from .canonical_trend import _benchmark_path, _path_metrics, _price_matrices, _schedule
from .ledger import ExperimentLedger


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _object_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def selection_map(frame: pl.DataFrame, id_column: str, id_value: Any) -> dict[date, list[str]]:
    selected = frame.filter(pl.col(id_column) == id_value)
    return {
        signal_date: selected.filter(pl.col("signal_date") == signal_date)
        .sort("rank")["ticker"]
        .to_list()
        for signal_date in sorted(selected["signal_date"].unique().to_list())
    }


def exposure_schedule(
    selections: Mapping[date, list[str]],
    sessions: pl.DataFrame,
    ticker_index: Mapping[str, int],
    closes: np.ndarray,
    *,
    lookback_sessions: int,
    annualization_sessions: int,
    target_annualized_volatility: float,
    maximum_exposure: float,
) -> pl.DataFrame:
    """Calculate the frozen exposure using closes ending at each signal date."""
    session_index = dict(
        zip(sessions["trade_date"].to_list(), sessions["session_no"].to_list(), strict=True)
    )
    rows: list[dict[str, Any]] = []
    for signal_date, names in selections.items():
        signal_no = int(session_index[signal_date])
        start = signal_no - lookback_sessions
        status = "scaled"
        volatility: float | None = None
        exposure = 0.0
        if start < 0 or not names or any(name not in ticker_index for name in names):
            status = "cash_invalid_or_incomplete_basket_history"
        else:
            row_ids = np.array([ticker_index[name] for name in names], dtype=int)
            history = closes[row_ids, start : signal_no + 1]
            if (
                history.shape != (len(names), lookback_sessions + 1)
                or not np.all(np.isfinite(history))
                or np.any(history <= 0)
            ):
                status = "cash_invalid_or_incomplete_basket_history"
            else:
                basket_returns = np.mean(history[:, 1:] / history[:, :-1] - 1.0, axis=0)
                volatility = float(np.std(basket_returns, ddof=1) * math.sqrt(annualization_sessions))
                if not math.isfinite(volatility) or volatility <= 0:
                    status = "cash_nonpositive_volatility"
                    volatility = volatility if math.isfinite(volatility) else None
                else:
                    exposure = float(min(maximum_exposure, target_annualized_volatility / volatility))
        rows.append(
            {
                "signal_date": signal_date,
                "selected_names": len(names),
                "estimated_annualized_volatility": volatility,
                "target_exposure": exposure,
                "status": status,
            }
        )
    return pl.DataFrame(rows).sort("signal_date")


def _last_close(closes: np.ndarray, row_id: int, before_index: int, fallback: float) -> float:
    history = closes[row_id, : before_index + 1]
    valid = np.flatnonzero(np.isfinite(history) & (history > 0))
    return float(history[valid[-1]]) if len(valid) else fallback


def simulate_scaled(
    selections: Mapping[date, list[str]],
    exposures: Mapping[date, float],
    sessions: pl.DataFrame,
    ticker_index: Mapping[str, int],
    opens: np.ndarray,
    closes: np.ndarray,
    *,
    stage_end: date,
    portfolio_size: int,
    one_way_cost_bps: float,
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """Simulate monthly target weights with exact exposure and notional costs.

    Historical missing exits use the AlphaSearch03 last-observed-close exception
    so scaled and unscaled diagnostics remain comparable on the same source.
    """
    all_dates = sessions["trade_date"].to_list()
    schedule = _schedule(sorted(selections), all_dates, stage_end)
    cash = 1.0
    shares: dict[str, float] = {}
    last_marks: dict[str, float] = {}
    path_rows: list[dict[str, Any]] = []
    period_rows: list[dict[str, Any]] = []
    contribution_rows: list[dict[str, Any]] = []
    total_missing_entries = total_missing_exits = total_slots = 0
    cost_fraction = one_way_cost_bps / 10_000.0
    previous_names: set[str] = set()

    for period_index, (signal_date, entry_index, exit_index) in enumerate(schedule):
        current_values: dict[str, float] = {}
        period_missing_exits = 0
        for ticker, quantity in shares.items():
            row_id = ticker_index[ticker]
            price = float(opens[row_id, entry_index])
            if not math.isfinite(price) or price <= 0:
                # This unavailable open was already counted as the preceding
                # period's terminal exit exception.  Use the same fallback for
                # valuation without counting the event twice.
                price = _last_close(closes, row_id, entry_index - 1, last_marks[ticker])
            current_values[ticker] = quantity * price
        equity_before_cost = cash + sum(current_values.values())

        names = selections.get(signal_date, [])[:portfolio_size]
        valid_entries: dict[str, float] = {}
        for ticker in names:
            if ticker not in ticker_index:
                continue
            price = float(opens[ticker_index[ticker], entry_index])
            if math.isfinite(price) and price > 0:
                valid_entries[ticker] = price
        missing_entries = portfolio_size - len(valid_entries)
        active_names = set(valid_entries)
        membership_turnover = (
            len(active_names) / portfolio_size
            if period_index == 0
            else 1.0 - len(previous_names & active_names) / portfolio_size
        )
        target_exposure = float(exposures.get(signal_date, 0.0))
        net_equity = equity_before_cost
        target_values: dict[str, float] = {}
        traded_notional = 0.0
        for _ in range(100):
            per_slot = target_exposure * net_equity / portfolio_size
            target_values = {ticker: per_slot for ticker in valid_entries}
            all_names = set(current_values) | set(target_values)
            traded_notional = sum(
                abs(target_values.get(ticker, 0.0) - current_values.get(ticker, 0.0))
                for ticker in all_names
            )
            updated = equity_before_cost - cost_fraction * traded_notional
            if updated <= 0:
                raise ValueError("transaction costs exhausted diagnostic equity")
            if abs(updated - net_equity) <= max(1e-12, equity_before_cost * 1e-12):
                net_equity = updated
                break
            net_equity = updated
        else:
            raise RuntimeError("diagnostic transaction-cost sizing did not converge")

        transaction_cost = equity_before_cost - net_equity
        shares = {
            ticker: target_values[ticker] / valid_entries[ticker] for ticker in valid_entries
        }
        cash = net_equity - sum(target_values.values())
        last_marks = dict(valid_entries)
        last_day = exit_index if period_index == len(schedule) - 1 else exit_index - 1
        for day_index in range(entry_index, last_day + 1):
            risky_value = 0.0
            for ticker, quantity in shares.items():
                close = float(closes[ticker_index[ticker], day_index])
                if math.isfinite(close) and close > 0:
                    last_marks[ticker] = close
                risky_value += quantity * last_marks[ticker]
            path_rows.append(
                {
                    "trade_date": all_dates[day_index],
                    "equity": cash + risky_value,
                    "cash": cash,
                    "risky_value": risky_value,
                    "target_exposure": target_exposure,
                }
            )

        end_values: dict[str, float] = {}
        terminal_missing = 0
        for ticker, quantity in shares.items():
            row_id = ticker_index[ticker]
            price = float(
                closes[row_id, exit_index]
                if period_index == len(schedule) - 1
                else opens[row_id, exit_index]
            )
            if not math.isfinite(price) or price <= 0:
                terminal_missing += 1
                price = _last_close(closes, row_id, exit_index, last_marks[ticker])
            end_values[ticker] = quantity * price
            contribution_rows.append(
                {
                    "signal_date": signal_date,
                    "entry_date": all_dates[entry_index],
                    "exit_date": all_dates[exit_index],
                    "ticker": ticker,
                    "target_value": target_values[ticker],
                    "end_value": end_values[ticker],
                    "gross_pnl": end_values[ticker] - target_values[ticker],
                }
            )
        period_missing_exits += terminal_missing
        capital_after_period = cash + sum(end_values.values())

        if period_index == len(schedule) - 1:
            liquidation_cost = cost_fraction * sum(end_values.values())
            capital_after_period -= liquidation_cost
            cash = capital_after_period
            shares = {}
            if path_rows:
                path_rows[-1]["equity"] = capital_after_period
                path_rows[-1]["cash"] = capital_after_period
                path_rows[-1]["risky_value"] = 0.0
        total_missing_entries += missing_entries
        total_missing_exits += period_missing_exits
        total_slots += portfolio_size
        period_rows.append(
            {
                "signal_date": signal_date,
                "entry_date": all_dates[entry_index],
                "exit_date": all_dates[exit_index],
                "target_exposure": target_exposure,
                "holdings": len(valid_entries),
                "traded_notional": traded_notional,
                "transaction_cost": transaction_cost,
                "capital_before_cost": equity_before_cost,
                "capital_after_period": capital_after_period,
                "period_return": capital_after_period / equity_before_cost - 1.0,
                "position_slots": portfolio_size,
                "missing_entries": missing_entries,
                "missing_exits": period_missing_exits,
                "membership_turnover": membership_turnover,
            }
        )
        previous_names = active_names

    exceptions = {
        "position_slots": total_slots,
        "missing_entries": total_missing_entries,
        "missing_exits": total_missing_exits,
        "missing_entry_or_exit_fraction": (
            (total_missing_entries + total_missing_exits) / total_slots if total_slots else 1.0
        ),
    }
    return (
        pl.DataFrame(path_rows),
        pl.DataFrame(period_rows),
        pl.DataFrame(contribution_rows),
        exceptions,
    )


def _slice_exceptions(periods: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    frame = periods.filter(pl.col("entry_date").is_between(start, end))
    slots = int(frame["position_slots"].sum()) if frame.height else 0
    entries = int(frame["missing_entries"].sum()) if frame.height else 0
    exits = int(frame["missing_exits"].sum()) if frame.height else 0
    return {
        "position_slots": slots,
        "missing_entries": entries,
        "missing_exits": exits,
        "missing_entry_or_exit_fraction": (entries + exits) / slots if slots else 1.0,
    }


def _regime_rows(
    periods: pl.DataFrame, prices: pl.DataFrame, *, benchmark: str, sma_sessions: int
) -> pl.DataFrame:
    benchmark_state = (
        prices.filter(pl.col("ticker") == benchmark)
        .sort("trade_date")
        .with_columns(
            pl.col("close").rolling_mean(sma_sessions, min_samples=sma_sessions).alias("sma")
        )
        .select(
            pl.col("trade_date").alias("signal_date"),
            pl.when(pl.col("close") > pl.col("sma"))
            .then(pl.lit("above_sma200"))
            .otherwise(pl.lit("at_or_below_sma200"))
            .alias("regime"),
        )
    )
    return periods.join(benchmark_state, on="signal_date", how="left")


def _concentration(contributions: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    grouped = (
        contributions.filter(pl.col("entry_date").is_between(start, end))
        .group_by("ticker")
        .agg(pl.col("gross_pnl").sum())
        .sort("gross_pnl", descending=True)
    )
    positive = grouped.filter(pl.col("gross_pnl") > 0)
    total_positive = float(positive["gross_pnl"].sum()) if positive.height else 0.0
    top = positive.row(0, named=True) if positive.height else None
    return {
        "positive_gross_profit": total_positive,
        "top_positive_ticker": top["ticker"] if top else None,
        "top_positive_gross_pnl": float(top["gross_pnl"]) if top else 0.0,
        "top_positive_share": float(top["gross_pnl"] / total_positive)
        if top and total_positive > 0
        else 0.0,
        "definition": "largest ticker gross profit divided by total positive gross ticker profit",
    }


def run(config_path: Path, output: Path) -> dict[str, Any]:
    config = json.loads(config_path.read_text())
    source = Path(config["source_artifact"])
    required = {
        name: source / name
        for name in (
            "daily_prices.parquet",
            "sessions.parquet",
            "arm_selections.parquet",
            "control_selections.parquet",
            "quality.json",
        )
    }
    missing = [str(path) for path in required.values() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"missing AlphaSearch03 evidence: {missing}")
    quality = json.loads(required["quality.json"].read_text())
    if quality.get("includes_contextual_2025") or quality.get("end") > config["source_end"]:
        raise RuntimeError("AlphaStrategy01 refuses source containing sealed dates")

    prices = pl.read_parquet(required["daily_prices.parquet"])
    sessions = pl.read_parquet(required["sessions.parquet"])
    arms = pl.read_parquet(required["arm_selections.parquet"])
    controls = pl.read_parquet(required["control_selections.parquet"])
    primary_selections = selection_map(arms, "arm", config["primary_arm"])
    required_tickers = set(arms.filter(pl.col("arm") == config["primary_arm"])["ticker"].to_list())
    required_tickers.update(controls["ticker"].to_list())
    required_tickers.add(config["regime_benchmark"])
    ticker_index, opens, closes = _price_matrices(prices, required_tickers, sessions)
    output.mkdir(parents=True, exist_ok=False)
    ledger = ExperimentLedger(output / "experiments.sqlite")
    config_hash = _object_hash(config)

    exposure_frame = exposure_schedule(
        primary_selections,
        sessions,
        ticker_index,
        closes,
        lookback_sessions=int(config["volatility_lookback_sessions"]),
        annualization_sessions=int(config["annualization_sessions"]),
        target_annualized_volatility=float(config["target_annualized_volatility"]),
        maximum_exposure=float(config["maximum_exposure"]),
    )
    primary_exposures = dict(
        zip(exposure_frame["signal_date"].to_list(), exposure_frame["target_exposure"].to_list(), strict=True)
    )
    full_exposures = {signal_date: 1.0 for signal_date in primary_selections}
    stage_end = date.fromisoformat(config["source_end"])
    simulations: dict[str, tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, dict[str, Any]]] = {}
    for label, exposure_map, cost in (
        ("scaled_10bps", primary_exposures, float(config["base_one_way_cost_bps"])),
        ("scaled_25bps", primary_exposures, float(config["stress_one_way_cost_bps"])),
        ("unscaled_10bps", full_exposures, float(config["base_one_way_cost_bps"])),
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
            simulations[label] = simulate_scaled(
                primary_selections,
                exposure_map,
                sessions,
                ticker_index,
                opens,
                closes,
                stage_end=stage_end,
                portfolio_size=int(config["portfolio_size"]),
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

    development = tuple(map(date.fromisoformat, config["development"]))
    validation = tuple(map(date.fromisoformat, config["validation"]))
    metrics_rows: list[dict[str, Any]] = []
    for label, (path, periods, _, _) in simulations.items():
        for split, bounds in (("development", development), ("validation", validation)):
            metrics_rows.append(
                {"strategy": label, "split": split, **_path_metrics(path, periods, *bounds)}
            )
    first_date = simulations["scaled_10bps"][0]["trade_date"].min()
    benchmark_trial = f"{config['study_id']}:spy_10bps"
    ledger.append(
        benchmark_trial,
        "registered",
        {
            "study_id": config["study_id"],
            "trial_kind": "benchmark",
            "label": "spy_10bps",
            "config_hash": config_hash,
        },
    )
    try:
        benchmark_path = _benchmark_path(
            prices,
            sessions,
            config["regime_benchmark"],
            first_date,
            stage_end,
            float(config["base_one_way_cost_bps"]),
        )
        ledger.outcome(benchmark_trial, "completed", {"label": "spy_10bps"})
    except Exception as exc:
        ledger.outcome(
            benchmark_trial,
            "errored",
            {"label": "spy_10bps", "error_type": type(exc).__name__, "message": str(exc)},
        )
        raise
    empty_periods = pl.DataFrame(
        schema={"entry_date": pl.Date, "membership_turnover": pl.Float64, "holdings": pl.Int64}
    )
    for split, bounds in (("development", development), ("validation", validation)):
        metrics_rows.append(
            {
                "strategy": "spy_10bps",
                "split": split,
                **_path_metrics(benchmark_path, empty_periods, *bounds),
            }
        )
    metrics = pl.DataFrame(metrics_rows)

    control_rows: list[dict[str, Any]] = []
    for control_id in sorted(controls["control_id"].unique().to_list()):
        trial_id = f"{config['study_id']}:control:{int(control_id):03d}"
        ledger.append(
            trial_id,
            "registered",
            {
                "study_id": config["study_id"],
                "trial_kind": "matched_control",
                "control_id": int(control_id),
                "config_hash": config_hash,
            },
        )
        control_selection = selection_map(controls, "control_id", control_id)
        control_exposure_frame = exposure_schedule(
            control_selection,
            sessions,
            ticker_index,
            closes,
            lookback_sessions=int(config["volatility_lookback_sessions"]),
            annualization_sessions=int(config["annualization_sessions"]),
            target_annualized_volatility=float(config["target_annualized_volatility"]),
            maximum_exposure=float(config["maximum_exposure"]),
        )
        control_exposure = dict(
            zip(
                control_exposure_frame["signal_date"].to_list(),
                control_exposure_frame["target_exposure"].to_list(),
                strict=True,
            )
        )
        try:
            path, periods, _, exceptions = simulate_scaled(
                control_selection,
                control_exposure,
                sessions,
                ticker_index,
                opens,
                closes,
                stage_end=stage_end,
                portfolio_size=int(config["portfolio_size"]),
                one_way_cost_bps=float(config["base_one_way_cost_bps"]),
            )
        except Exception as exc:
            ledger.outcome(
                trial_id,
                "errored",
                {"control_id": int(control_id), "error_type": type(exc).__name__, "message": str(exc)},
            )
            raise
        validation_metrics = _path_metrics(path, periods, *validation)
        ledger.outcome(
            trial_id,
            "completed",
            {
                "control_id": int(control_id),
                "validation_return": validation_metrics["total_return"],
            },
        )
        control_rows.append(
            {
                "control_id": int(control_id),
                "validation_return": validation_metrics["total_return"],
                "validation_maximum_drawdown": validation_metrics["maximum_drawdown"],
                "validation_sharpe": validation_metrics["sharpe_zero_rf"],
                "mean_exposure": float(control_exposure_frame["target_exposure"].mean()),
                "missing_fraction": exceptions["missing_entry_or_exit_fraction"],
            }
        )
    control_metrics = pl.DataFrame(control_rows)

    primary_path, primary_periods, primary_contributions, _ = simulations["scaled_10bps"]
    regime_detail = _regime_rows(
        primary_periods,
        prices,
        benchmark=config["regime_benchmark"],
        sma_sessions=int(config["regime_sma_sessions"]),
    )
    regime_summary = (
        regime_detail.filter(pl.col("entry_date").is_between(*validation))
        .group_by("regime")
        .agg(
            pl.len().alias("signals"),
            pl.col("period_return").mean().alias("mean_period_return"),
            ((pl.col("period_return") + 1).product() - 1).alias("compounded_period_return"),
            pl.col("target_exposure").mean().alias("mean_target_exposure"),
        )
        .sort("regime")
    )
    concentration = _concentration(primary_contributions, *validation)
    validation_exceptions = _slice_exceptions(primary_periods, *validation)

    def metric(label: str) -> dict[str, Any]:
        return metrics.filter(
            (pl.col("strategy") == label) & (pl.col("split") == "validation")
        ).row(0, named=True)

    scaled = metric("scaled_10bps")
    stress = metric("scaled_25bps")
    unscaled = metric("unscaled_10bps")
    spy = metric("spy_10bps")
    drawdown_reduction = 1.0 - abs(scaled["maximum_drawdown"]) / abs(unscaled["maximum_drawdown"])
    retention = scaled["total_return"] / unscaled["total_return"] if unscaled["total_return"] > 0 else None
    control_percentile = float((control_metrics["validation_return"] <= scaled["total_return"]).mean())
    gates_config = config["diagnostic_gates"]
    gates = {
        "validation_net_return_positive": scaled["total_return"] > float(gates_config["minimum_validation_net_return"]),
        "stress_validation_net_return_positive": stress["total_return"] > float(gates_config["minimum_stress_validation_net_return"]),
        "drawdown_reduction_at_least_20pct": drawdown_reduction >= float(gates_config["minimum_drawdown_reduction_fraction"]),
        "return_retention_at_least_70pct": retention is not None and retention >= float(gates_config["minimum_return_retention_fraction"]),
        "sharpe_above_unscaled": scaled["sharpe_zero_rf"] > unscaled["sharpe_zero_rf"],
        "drawdown_no_worse_than_spy": scaled["maximum_drawdown"] >= spy["maximum_drawdown"],
        "control_percentile_at_least_95": control_percentile >= float(gates_config["minimum_control_percentile"]),
        "missing_fraction_at_most_0_5pct": validation_exceptions["missing_entry_or_exit_fraction"] <= float(gates_config["maximum_missing_entry_or_exit_fraction"]),
        "single_name_positive_profit_share_at_most_20pct": concentration["top_positive_share"] <= float(gates_config["maximum_single_name_share_of_positive_gross_profit"]),
    }
    gates["passed"] = all(gates.values())

    metrics.write_parquet(output / "strategy_metrics.parquet", compression="zstd")
    exposure_frame.write_parquet(output / "primary_exposures.parquet", compression="zstd")
    control_metrics.write_parquet(output / "control_metrics.parquet", compression="zstd")
    regime_detail.write_parquet(output / "regime_detail.parquet", compression="zstd")
    regime_summary.write_parquet(output / "regime_summary.parquet", compression="zstd")
    primary_contributions.write_parquet(output / "primary_contributions.parquet", compression="zstd")
    benchmark_path.write_parquet(output / "spy_path.parquet", compression="zstd")
    for label, (path, periods, _, _) in simulations.items():
        path.write_parquet(output / f"{label}_path.parquet", compression="zstd")
        periods.write_parquet(output / f"{label}_periods.parquet", compression="zstd")

    summary = {
        "study_id": config["study_id"],
        "evaluated_at": datetime.now(UTC).isoformat(),
        "interpretation_scope": "retrospective implementation diagnostic; exposed history; not independent proof",
        "sealed_2025_read": False,
        "config_hash": config_hash,
        "source_hashes": {name: _file_hash(path) for name, path in required.items()},
        "primary_validation": scaled,
        "stress_validation": stress,
        "unscaled_validation": unscaled,
        "spy_validation": spy,
        "drawdown_reduction_fraction": drawdown_reduction,
        "return_retention_fraction": retention,
        "control_count": control_metrics.height,
        "experiment_ledger": {
            "path": "experiments.sqlite",
            "trial_count": 4 + control_metrics.height,
            "event_count": 2 * (4 + control_metrics.height),
            "append_only": True,
        },
        "control_validation_return_p95": float(
            control_metrics["validation_return"].quantile(0.95, interpolation="linear")
        ),
        "control_percentile": control_percentile,
        "validation_exceptions": validation_exceptions,
        "concentration": concentration,
        "exposure": {
            "signals": exposure_frame.height,
            "cash_signals": exposure_frame.filter(pl.col("target_exposure") == 0).height,
            "minimum": float(exposure_frame["target_exposure"].min()),
            "median": float(exposure_frame["target_exposure"].median()),
            "mean": float(exposure_frame["target_exposure"].mean()),
            "maximum": float(exposure_frame["target_exposure"].max()),
        },
        "regimes_validation": regime_summary.to_dicts(),
        "gates": gates,
        "decision": "coherent_candidate" if gates["passed"] else "diagnostic_failure",
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True, default=str) + "\n")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/alphastrategy01_retrospective_diagnostic.json")
    parser.add_argument("--output", default="artifacts/alphastrategy01/diagnostic")
    args = parser.parse_args()
    result = run(Path(args.config), Path(args.output))
    print(json.dumps(result, indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
