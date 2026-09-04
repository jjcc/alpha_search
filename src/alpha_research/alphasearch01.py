"""AlphaSearch01: reproducible price/volume formula tournament.

Requires polars and pyarrow.  It intentionally has no broker, execution, or
portfolio code.  Run from this repository with the frozen config file.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import UTC, date, datetime
import hashlib
import json
from pathlib import Path
import random
import sqlite3
from typing import Any, Iterable, Mapping

import polars as pl

from .formula import Formula
from .ledger import ExperimentLedger


FEATURE_COLUMNS = {
    "price.return_1d": "return_1d",
    "price.return_5d": "return_5d",
    "price.return_20d": "return_20d",
    "price.return_60d": "return_60d",
    "price.return_126d": "return_126d",
    "price.volatility_20d": "volatility_20d",
    "price.range_pct": "range_pct",
    "volume.relative": "relative_volume_20d",
    "volume.change_5d": "volume_change_5d",
}
DIRECTION_FEATURES = {
    "momentum": ("price.return_5d", "price.return_20d", "price.return_60d", "price.return_126d", "price.volatility_20d"),
    "reversal": ("price.return_1d", "price.return_5d", "price.volatility_20d", "price.range_pct"),
    "participation": ("price.return_1d", "price.return_5d", "price.return_20d", "volume.relative", "volume.change_5d"),
    "volatility_state": ("price.volatility_20d", "price.range_pct", "price.return_5d", "price.return_20d", "volume.relative"),
}


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def load_config(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text())


def _between(column: str, start: str, end: str) -> pl.Expr:
    return pl.col(column).is_between(date.fromisoformat(start), date.fromisoformat(end))


def _sources(config: Mapping[str, Any]) -> list[str]:
    files = sorted(str(p) for p in Path().glob(str(config["source_glob"])) if "2026" not in p.name)
    if not files:
        raise FileNotFoundError(f"no source files match {config['source_glob']}")
    return files


def build_panel(config: Mapping[str, Any], output_dir: Path) -> dict[str, Any]:
    """Build a causal, exact-session panel and its source-quality record."""
    paths = _sources(config)
    raw = pl.scan_csv(paths, try_parse_dates=True).select(
        "ticker", "trade_date", "open", "high", "low", "close", "volume"
    ).filter(
        pl.col("ticker").is_not_null() & pl.col("trade_date").is_not_null()
        & pl.col("close").is_finite() & pl.col("volume").is_finite()
        & (pl.col("close") > 0) & (pl.col("volume") >= 0)
    )
    sessions = raw.select("trade_date").unique().sort("trade_date").with_row_index("session_no").collect()
    duplicate_keys = raw.group_by("ticker", "trade_date").len().filter(pl.col("len") > 1).select(pl.len().alias("n")).collect().item()
    g = "ticker"
    frame = raw.join(sessions.lazy(), on="trade_date", how="inner").sort([g, "trade_date"])
    close = pl.col("close")
    log_return = (close / close.shift(1).over(g)).log()
    dv20 = (close * pl.col("volume")).rolling_mean(20, min_samples=20).over(g)
    base = frame.with_columns([
        (close / close.shift(h).over(g) - 1).alias(f"return_{h}d") for h in (1, 5, 20, 60, 126)
    ] + [
        (log_return.rolling_std(20, min_samples=20).over(g) * (252 ** 0.5)).alias("volatility_20d"),
        ((pl.col("high") - pl.col("low")) / close).alias("range_pct"),
        (pl.col("volume") / pl.col("volume").rolling_mean(20, min_samples=20).over(g)).alias("relative_volume_20d"),
        (pl.col("volume") / pl.col("volume").shift(5).over(g) - 1).alias("volume_change_5d"),
        dv20.alias("avg_dollar_volume_20d"),
        pl.col("session_no").shift(126).over(g).alias("_session_126"),
        *[close.shift(-h).over(g).alias(f"_future_close_{h}") for h in config["horizons"]],
        *[pl.col("session_no").shift(-h).over(g).alias(f"_future_session_{h}") for h in config["horizons"]],
    ])
    base = base.with_columns([
        pl.when(pl.col(f"_future_session_{h}") == pl.col("session_no") + h)
        .then(pl.col(f"_future_close_{h}") / close - 1)
        .alias(f"forward_return_{h}d")
        for h in config["horizons"]
    ])
    required = [pl.col(name).is_not_null() & pl.col(name).is_finite() for name in FEATURE_COLUMNS.values()]
    required += [pl.col(f"forward_return_{h}d").is_not_null() for h in config["horizons"]]
    panel = base.filter(
        (pl.col("_session_126") == pl.col("session_no") - 126)
        & (close >= float(config["minimum_close"]))
        & (pl.col("avg_dollar_volume_20d") >= float(config["minimum_avg_dollar_volume_20d"]))
        & pl.all_horizontal(required)
    ).select("ticker", "trade_date", "session_no", *FEATURE_COLUMNS.values(), *[f"forward_return_{h}d" for h in config["horizons"]])
    output_dir.mkdir(parents=True, exist_ok=True)
    panel_path = output_dir / "panel.parquet"
    panel.collect().write_parquet(panel_path, compression="zstd")
    complete = pl.scan_parquet(panel_path)
    quality = {
        "study_id": config["study_id"], "built_at": datetime.now(UTC).isoformat(),
        "source_files": [Path(p).name for p in paths], "source_file_sizes": {Path(p).name: Path(p).stat().st_size for p in paths},
        "source_duplicate_ticker_dates": int(duplicate_keys),
        "global_sessions": sessions.height,
        "global_start": str(sessions["trade_date"].min()), "global_end": str(sessions["trade_date"].max()),
        "panel_rows": int(complete.select(pl.len()).collect().item()),
        "panel_tickers": int(complete.select(pl.col("ticker").n_unique()).collect().item()),
        "panel_dates": int(complete.select(pl.col("trade_date").n_unique()).collect().item()),
        "development_rows": int(complete.filter(_between("trade_date", *config["development"])).select(pl.len()).collect().item()),
        "holdout_rows": int(complete.filter(_between("trade_date", *config["holdout"])).select(pl.len()).collect().item()),
        "config_hash": _hash(config),
    }
    quality["passed"] = bool(duplicate_keys == 0 and quality["development_rows"] > 100_000 and quality["holdout_rows"] > 10_000)
    (output_dir / "quality.json").write_text(json.dumps(quality, indent=2, sort_keys=True))
    return quality


def _sample_formula(rng: random.Random, features: tuple[str, ...], depth: int = 0) -> Formula:
    if depth >= 2 or rng.random() < 0.4:
        return Formula.feature(rng.choice(features))
    if rng.random() < 0.45:
        op = rng.choice(("neg", "abs", "cs_rank", "cs_zscore"))
        return Formula(op, (_sample_formula(rng, features, depth + 1),), {})
    op = rng.choice(("add", "sub", "mul", "safe_div", "min", "max"))
    return Formula(op, (_sample_formula(rng, features, depth + 1), _sample_formula(rng, features, depth + 1)), {})


def _formula_expr(formula: Formula) -> pl.Expr:
    if formula.op == "feature":
        return pl.col(FEATURE_COLUMNS[formula.params["name"]])
    args = [_formula_expr(arg) for arg in formula.args]
    if formula.op == "neg": return -args[0]
    if formula.op == "abs": return args[0].abs()
    if formula.op == "cs_rank": return args[0].rank(method="average").over("trade_date")
    if formula.op == "cs_zscore": return ((args[0] - args[0].mean().over("trade_date")) / args[0].std().over("trade_date")).fill_nan(None)
    if formula.op == "add": return args[0] + args[1]
    if formula.op == "sub": return args[0] - args[1]
    if formula.op == "mul": return args[0] * args[1]
    if formula.op == "min": return pl.min_horizontal(args[0], args[1])
    if formula.op == "max": return pl.max_horizontal(args[0], args[1])
    if formula.op == "safe_div": return pl.when(args[1].abs() > 1e-12).then(args[0] / args[1]).otherwise(None)
    raise ValueError(f"operator is not in AlphaSearch01 executable grammar: {formula.op}")


def _metrics(frame: pl.LazyFrame, expr: pl.Expr, target: str, start: str, end: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows = frame.filter(_between("trade_date", start, end)).with_columns(expr.alias("_signal")).filter(pl.col("_signal").is_finite())
    # Decile return uses an independent row-level rank calculation.
    ranked = rows.with_columns((pl.col("_signal").rank(method="average").over("trade_date") / pl.len().over("trade_date")).alias("_pct"))
    deciles = ranked.group_by("trade_date").agg([
        pl.len().alias("n"),
        pl.when(pl.col("_pct") >= 0.9).then(pl.col(target)).mean().alias("top"),
        pl.when(pl.col("_pct") <= 0.1).then(pl.col(target)).mean().alias("bottom"),
    ]).with_columns((pl.col("top") - pl.col("bottom")).alias("spread"))
    # collect daily IC separately: group aggregation above keeps no row duplication.
    ics = rows.group_by("trade_date").agg([pl.len().alias("n"), pl.corr(pl.col("_signal").rank(method="average"), pl.col(target).rank(method="average")).alias("ic")]).filter(pl.col("n") >= 10).collect()
    spreads = deciles.filter(pl.col("n") >= 10).collect()
    ic_values = ics.get_column("ic").drop_nulls()
    metrics = {
        "dates": int(ics.height), "observations": int(ics.get_column("n").sum()) if ics.height else 0,
        "mean_ic": float(ic_values.mean()) if ic_values.len() else None,
        "median_ic": float(ic_values.median()) if ic_values.len() else None,
        "positive_ic_fraction": float((ic_values > 0).mean()) if ic_values.len() else None,
        "mean_top_minus_bottom": float(spreads.get_column("spread").mean()) if spreads.height else None,
    }
    daily_rows = [{"trade_date": str(row[0]), "daily_ic": row[2], "n": row[1]} for row in ics.iter_rows()]
    return metrics, daily_rows


def run_tournament(config: Mapping[str, Any], output_dir: Path) -> dict[str, Any]:
    panel_path = output_dir / "panel.parquet"
    if not panel_path.exists():
        raise FileNotFoundError("build the quality-passed panel before search")
    quality = json.loads((output_dir / "quality.json").read_text())
    if not quality.get("passed"):
        raise RuntimeError("source-quality gate failed; tournament not run")
    ledger_path = output_dir / "experiments.sqlite"
    ledger = ExperimentLedger(ledger_path)
    frame = pl.scan_parquet(panel_path)
    config_hash = _hash(config)
    with closing(sqlite3.connect(ledger_path)) as conn:
        raw_events = conn.execute("SELECT trial_id,event_type,payload_json FROM experiment_events ORDER BY recorded_at").fetchall()
    registrations = {tid: json.loads(payload) for tid, kind, payload in raw_events if kind == "registered"}
    outcomes = {tid: (kind, json.loads(payload)) for tid, kind, payload in raw_events if kind != "registered"}
    directions = list(config["directions"])
    base_seed = int(config["seed"])
    # A managed process may end between registration and outcome. Preserve that
    # attempt as an error, then deterministically resume from the next ordinal.
    for trial_id, registration in registrations.items():
        if trial_id not in outcomes:
            idx = int(registration["seed"]) - base_seed
            direction = directions[idx] if 0 <= idx < len(directions) else "unknown"
            payload = {"direction": direction, "error_type": "InterruptedRun", "message": "process ended after registration; retained before deterministic resume", "stage": "runtime_interruption"}
            ledger.outcome(trial_id, "errored", payload)
            outcomes[trial_id] = ("errored", payload)
    if registrations:
        run_id = next(iter(registrations.values()))["tournament_id"]
    else:
        run_id = f"{config['study_id']}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    existing_by_key = {(int(p["seed"]), int(p["ordinal"])): (tid, p) for tid, p in registrations.items()}
    seen = {p["formula_hash"] for p in registrations.values()}
    metric_rows, daily_rows = [], []
    for trial_id, (kind, payload) in outcomes.items():
        if kind != "completed":
            continue
        registration = registrations[trial_id]
        for key, result in payload.get("metrics", {}).items():
            split, horizon_text = key.rsplit("_", 1)
            metric_rows.append({"trial_id": trial_id, "direction": payload["direction"], "formula_hash": registration["formula_hash"], "split": split, "horizon": int(horizon_text.removesuffix("d")), **result})
    for direction_index, direction in enumerate(config["directions"]):
        rng = random.Random(int(config["seed"]) + direction_index)
        seed = base_seed + direction_index
        for ordinal in range(int(config["trials_per_direction"])):
            formula = _sample_formula(rng, DIRECTION_FEATURES[direction]).canonical()
            existing = existing_by_key.get((seed, ordinal))
            if existing is not None:
                if existing[1]["formula_hash"] != formula.formula_hash:
                    raise RuntimeError(f"resume replay mismatch for {direction} ordinal {ordinal}")
                continue
            trial_id = ledger.register(formula, tournament_id=run_id, seed=int(config["seed"]) + direction_index, ordinal=ordinal, config_hash=config_hash)
            if formula.formula_hash in seen:
                ledger.outcome(trial_id, "rejected", {"reason": "duplicate_canonical_formula", "direction": direction})
                continue
            seen.add(formula.formula_hash)
            try:
                expr = _formula_expr(formula)
                summary: dict[str, Any] = {"direction": direction, "formula_hash": formula.formula_hash, "metrics": {}}
                # Holdout is deliberately not touched here. It is evaluated only
                # after a development-only diversity-selection step.
                for horizon in config["horizons"]:
                    result, daily = _metrics(frame, expr, f"forward_return_{horizon}d", *config["development"])
                    metric_rows.append({"trial_id": trial_id, "direction": direction, "formula_hash": formula.formula_hash, "split": "development", "horizon": horizon, **result})
                    summary["metrics"][f"development_{horizon}d"] = result
                    daily_rows.extend({"trial_id": trial_id, "direction": direction, "formula_hash": formula.formula_hash, "split": "development", "horizon": horizon, **row} for row in daily)
                ledger.outcome(trial_id, "completed", summary)
            except Exception as exc:
                ledger.outcome(trial_id, "errored", {"direction": direction, "error_type": type(exc).__name__, "message": str(exc), "stage": "formula_evaluation"})
    pl.DataFrame(metric_rows).write_parquet(output_dir / "trial_metrics.parquet", compression="zstd")
    if daily_rows:
        pl.DataFrame(daily_rows).write_parquet(output_dir / "daily_ic_resume_tail.parquet", compression="zstd")
    summary = {"run_id": run_id, "config_hash": config_hash, "registered_unique_formulae": len(seen), "metric_rows": len(metric_rows), "daily_ic_rows_from_resume_tail": len(daily_rows), "resumed": bool(registrations)}
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/alphasearch01_daily_price_volume.json")
    parser.add_argument("--output", default="artifacts/alphasearch01")
    parser.add_argument("command", choices=("build-panel", "run"))
    args = parser.parse_args()
    config, output = load_config(args.config), Path(args.output)
    result = build_panel(config, output) if args.command == "build-panel" else run_tournament(config, output)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
