"""Development-only AlphaSearch02 diversity artifacts."""
from __future__ import annotations

import argparse, json, sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any
import numpy as np
import polars as pl

from .alphasearch01 import _between, _formula_expr
from .formula import Formula


def _tokens(f: Formula) -> set[str]:
    out = {f.op, *(f"{k}={v}" for k, v in f.params.items())}
    for a in f.args: out |= _tokens(a)
    return out

def _corr(a: np.ndarray, b: np.ndarray) -> float:
    ok = np.isfinite(a) & np.isfinite(b)
    return float(np.corrcoef(a[ok], b[ok])[0, 1]) if ok.sum() > 2 else 0.0

def _daily(frame: pl.LazyFrame, formula: Formula) -> pl.DataFrame:
    rows = frame.with_columns(_formula_expr(formula).alias("signal")).filter(pl.col("signal").is_finite()).with_columns(
        (pl.col("signal").rank(method="average").over("trade_date") / pl.len().over("trade_date")).alias("_pct")
    )
    return rows.group_by("trade_date").agg([
        pl.corr(pl.col("signal").rank(), pl.col("forward_return_5d").rank()).alias("ic"),
        pl.when(pl.col("_pct") >= .9).then(pl.col("forward_return_5d")).mean().alias("top"),
        pl.when(pl.col("_pct") <= .1).then(pl.col("forward_return_5d")).mean().alias("bottom"),
    ]).with_columns((pl.col("top")-pl.col("bottom")).alias("spread")).sort("trade_date").collect()

def diversity(root: Path) -> dict[str, Any]:
    out = root / "artifacts/alphasearch01"
    metrics = pl.read_parquet(out / "trial_metrics.parquet").filter(
        (pl.col("horizon") == 5) & pl.col("mean_ic").is_finite() &
        (pl.col("mean_ic") > 0) & (pl.col("mean_top_minus_bottom") > 0) & (pl.col("dates") >= 700)
    ).sort(["mean_ic", "formula_hash"], descending=[True, False])
    with closing(sqlite3.connect(out / "experiments.sqlite")) as conn:
        formulas = {tid: Formula.from_dict(json.loads(payload)["formula"]) for tid, payload in conn.execute(
            "select trial_id,payload_json from experiment_events where event_type='registered'"
        )}
    panel = pl.scan_parquet(out / "panel.parquet").filter(_between("trade_date", "2022-01-03", "2024-12-31"))
    dates = panel.select("trade_date").unique().sort("trade_date").collect()["trade_date"].to_list()
    selected_dates = dates[::max(1, len(dates)//80)][:80]
    sample = panel.filter(pl.col("trade_date").is_in(selected_dates)).sort(["trade_date", "ticker"]).with_columns(
        pl.int_range(pl.len()).over("trade_date").alias("_n")
    ).filter(pl.col("_n") < 250).select("trade_date", "ticker")
    profiles, artifacts = {}, []
    for row in metrics.iter_rows(named=True):
        f, expr = formulas[row["trial_id"]], _formula_expr(formulas[row["trial_id"]])
        rows = panel.with_columns(expr.alias("signal")).filter(pl.col("signal").is_finite())
        daily = _daily(panel, f)
        signals = rows.join(sample, on=["trade_date", "ticker"], how="inner").select("trade_date", "ticker", "signal").sort(["trade_date", "ticker"]).collect()
        profiles[row["trial_id"]] = {"tokens": _tokens(f), "ic": daily["ic"].to_numpy(), "spread": daily["spread"].to_numpy(), "signal": {(d, t): v for d, t, v in signals.select("trade_date", "ticker", "signal").iter_rows()}}
        artifacts.extend({"trial_id": row["trial_id"], "formula_hash": row["formula_hash"], "direction": row["direction"], "trade_date": str(d), "daily_ic": i, "daily_spread": s} for d,i,s in daily.select("trade_date", "ic", "spread").iter_rows())
    retained, audits, directions = [], [], set()
    for row in metrics.iter_rows(named=True):
        p, allowed, reason = profiles[row["trial_id"]], True, "retained"
        if row["direction"] in directions:
            allowed, reason = False, "direction_already_represented"
        elif len(retained) >= 4:
            allowed, reason = False, "representative_limit_reached"
        else:
            for keep in retained:
                q = profiles[keep["trial_id"]]; tok = len(p["tokens"] & q["tokens"]) / len(p["tokens"] | q["tokens"])
                keys = sorted(set(p["signal"]) & set(q["signal"]))
                vals = {"signal": abs(_corr(np.array([p["signal"][k] for k in keys]), np.array([q["signal"][k] for k in keys]))), "ic": abs(_corr(p["ic"], q["ic"])), "spread": abs(_corr(p["spread"], q["spread"])), "ast": tok}
                if max(vals.values()) >= .85 or vals["ast"] >= .80: allowed, reason = False, f"similar_to:{keep['formula_hash']}"; break
        audits.append({"trial_id": row["trial_id"], "formula_hash": row["formula_hash"], "direction": row["direction"], "mean_ic": row["mean_ic"], "decision": reason if allowed else reason})
        if allowed: retained.append(dict(row)); directions.add(row["direction"])
    proof = root / "artifacts/alphasearch02"; proof.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(artifacts).write_parquet(proof / "development_daily_series.parquet", compression="zstd")
    (proof / "diversity_manifest.json").write_text(json.dumps({"retained": retained, "audit": audits}, indent=2, default=str))
    return {"eligible": metrics.height, "retained": len(retained), "representatives": [x["formula_hash"] for x in retained]}

def full_daily(root: Path) -> dict[str, Any]:
    out, target = root / "artifacts/alphasearch01", root / "artifacts/alphasearch02/full_tournament_daily.parquet"
    metrics = pl.read_parquet(out / "trial_metrics.parquet").filter((pl.col("horizon") == 5) & pl.col("mean_ic").is_finite())
    with closing(sqlite3.connect(out / "experiments.sqlite")) as conn:
        formulas = {tid: Formula.from_dict(json.loads(payload)["formula"]) for tid, payload in conn.execute("select trial_id,payload_json from experiment_events where event_type='registered'")}
    frame = pl.scan_parquet(out / "panel.parquet").filter(_between("trade_date", "2022-01-03", "2024-12-31"))
    parts=[]
    for row in metrics.iter_rows(named=True):
        daily=_daily(frame, formulas[row["trial_id"]]).select("trade_date","ic","spread").with_columns([
            pl.lit(row["trial_id"]).alias("trial_id"), pl.lit(row["formula_hash"]).alias("formula_hash"), pl.lit(row["direction"]).alias("direction")
        ])
        parts.append(daily)
    result=pl.concat(parts).select("trial_id","formula_hash","direction","trade_date","ic","spread")
    result.write_parquet(target, compression="zstd")
    return {"formulas": metrics.height, "rows": result.height, "dates": result["trade_date"].n_unique()}

if __name__ == "__main__":
    p=argparse.ArgumentParser(); p.add_argument("command", choices=("diversity","full-daily"), nargs="?", default="diversity"); p.add_argument("--root", default="."); a=p.parse_args(); fn=diversity if a.command=="diversity" else full_daily; print(json.dumps(fn(Path(a.root)), indent=2))
