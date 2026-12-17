"""Read-only corrected AS05R stock panel adapter and historical label/SIC helpers."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import file_hash, object_hash, public_config, resolve_path


def _parse_date(v: Any) -> date | None:
    if v is None:
        return None
    if isinstance(v, date):
        return v
    s = str(v)[:10]
    try:
        return date.fromisoformat(s)
    except Exception:
        return None


def load_stock_market(config: Mapping[str, Any]) -> dict[str, Any]:
    from experiments.as05r.data import load_corrected_cache
    from experiments.as05r.common import load_config as load_as05r_config, public_config as as05r_public_config, object_hash as as05r_obj_hash

    as05r_cfg_path = config["_as05r_config_resolved"]
    as05r_cfg = load_as05r_config(as05r_cfg_path)
    run_dir = resolve_path(config, "as05r_run_dir")
    cache_dirs = sorted((run_dir / "cache").glob("corrected_*"))
    if not cache_dirs:
        return {"blockers": [f"missing AS05R corrected cache under {run_dir}"], "passed": False}
    cache_dir = cache_dirs[0]
    meta = json.loads((cache_dir / "meta.json").read_text())
    expected_cfg_hash = as05r_obj_hash(as05r_public_config(as05r_cfg))
    issues = []
    if meta.get("config_hash") != expected_cfg_hash:
        issues.append(f"AS05R cache config hash mismatch: {meta.get('config_hash')} != {expected_cfg_hash}")
    checks = []
    am_path = run_dir / "artifacts_manifest.json"
    if am_path.exists():
        am = json.loads(am_path.read_text())
        for art in am.get("artifacts", []):
            rel = str(art.get("path", ""))
            if "cache/" not in rel:
                continue
            p = run_dir / rel
            if not p.exists():
                issues.append(f"missing AS05R cache artifact {rel}")
                continue
            sha = file_hash(p)
            ok = sha == art.get("sha256")
            checks.append({"path": rel, "sha256": sha, "matches": ok})
            if not ok:
                issues.append(f"AS05R cache artifact hash mismatch {rel}")
    data = load_corrected_cache(cache_dir)
    sessions = data["sessions"]
    s_idx = {d: i for i, d in enumerate(sessions)}
    T = len(sessions)
    tickers = data["tickers"]
    A = len(tickers)
    closes = np.asarray(data["closes"], dtype=np.float64)
    opens = np.asarray(data["opens"], dtype=np.float64)
    volumes = np.asarray(data["volumes"], dtype=np.float64)
    splits_df = data["actions"]["splits_clean"].sort(["asset_id", "session_index", "source_id"])
    div_df = data["actions"]["dividends_clean"]
    spin_df = data["actions"]["spinoffs_clean"]
    # Causal split-consistent price: P[t] = raw_close[t] * cumulative split multiplier up to t.
    P = np.array(closes, dtype=np.float64, copy=True)
    splits_by_session: dict[int, list[tuple[int, float, str]]] = defaultdict(list)
    for r in splits_df.iter_rows(named=True):
        s = r.get("session_index")
        if s is None:
            continue
        a = int(r["asset_id"])
        ratio = float(r["ratio"])
        if a < A and 0 <= int(s) < T and np.isfinite(ratio) and ratio > 0:
            P[a, int(s):] *= ratio
            splits_by_session[int(s)].append((a, ratio, str(r["source_id"])))
    dividends_by_ex_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in div_df.iter_rows(named=True):
        if r.get("ex_session") is None:
            continue
        a = int(r["asset_id"])
        if a >= A:
            continue
        dividends_by_ex_session[int(r["ex_session"])].append({
            "asset_id": a, "ticker": str(r["ticker"]), "cash_per_share": float(r["cash_amount"]),
            "pay_session": int(r["pay_session"]) if r.get("pay_session") is not None else None,
            "event_id": str(r["source_id"]), "dividend_type": str(r.get("dividend_type") or "CD"),
        })
    spinoffs_by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in spin_df.iter_rows(named=True):
        if r.get("ex_session") is None:
            continue
        s = int(r["ex_session"])
        children = []
        if r.get("children_json"):
            for c in json.loads(r["children_json"]):
                children.append({
                    "asset_id": int(c["asset_id"]), "ticker": str(c.get("ticker") or ""),
                    "per_share": float(c.get("per_share") or 0.0), "type": str(c.get("type") or "equity"),
                })
        spinoffs_by_session[s].append({
            "event_id": str(r["event_id"]), "parent_asset": int(r["parent_asset"]),
            "parent_ticker": str(r.get("parent_ticker") or ""), "parent_multiplier": float(r.get("parent_multiplier") or 1.0),
            "children": children, "kind": str(r.get("kind") or "spinoff"),
        })
    candidates = data["candidates"].with_columns(
        pl.col("signal_date").cast(pl.Date).alias("signal_date"),
        pl.col("as_of_date").cast(pl.Date).alias("as_of_date"),
    )
    cessation = np.asarray(data["cessation_session"], dtype=np.int64)
    # Per-econ identity lookup.
    econ_tickers = data["econ_assets"].select("asset_id", "ticker", "tickers", "cik", "name", "kind")
    return {
        "passed": not issues, "issues": issues, "checks": checks,
        "as05r_config_hash": expected_cfg_hash, "cache_dir": str(cache_dir),
        "cache_config_hash": meta.get("config_hash"),
        "sessions": sessions, "s_idx": s_idx, "T": T, "A": A, "tickers": tickers,
        "opens": opens, "closes": closes, "volumes": volumes, "P": P,
        "candidates": candidates,
        "econ_assets": data["econ_assets"], "econ_tickers": econ_tickers,
        "cessation_session": cessation,
        "extra_map": {str(k): int(v) for k, v in data["extra_map"].items()},
        "splits_clean": splits_df, "dividends_clean": div_df, "spinoffs_clean": spin_df,
        "splits_by_session": dict(splits_by_session),
        "dividends_by_ex_session": dict(dividends_by_ex_session),
        "spinoffs_by_session": dict(spinoffs_by_session),
        "spy_asset": int(data["extra_map"]["SPY"]) if "SPY" in data["extra_map"] else None,
    }


def monthly_eligible(stock: Mapping[str, Any]) -> pl.DataFrame:
    return stock["candidates"].filter(pl.col("eligible")).sort(["signal_date", "asset_id"])


def signal_dates(stock: Mapping[str, Any]) -> list[date]:
    return sorted(stock["candidates"]["signal_date"].unique().to_list())


def load_monthly_labels(config: Mapping[str, Any]) -> dict[str, Any]:
    p = resolve_path(config, "industry_labels")
    labels = pl.read_parquet(p / "monthly_labels.parquet").with_columns(
        pl.col("as_of_date").cast(pl.Utf8).str.slice(0, 10).str.to_date().alias("as_of_date"),
    )
    manifest = json.loads((p / "manifest.json").read_text()) if (p / "manifest.json").exists() else {}
    return {"labels": labels, "path": str(p), "manifest": manifest}


def attach_sector_labels(eligible: pl.DataFrame, labels: pl.DataFrame, *, fields: tuple[str, ...] = ("sector", "sic", "industry")) -> pl.DataFrame:
    # Match by cik at the exact signal date (month-end label snapshot) and ticker fallback for missing CIK.
    lab = labels.select(["as_of_date", "ticker", "cik", *[f for f in fields if f in labels.columns]]).with_columns(
        pl.col("ticker").cast(pl.Utf8), pl.col("cik").cast(pl.Utf8),
    )
    out = eligible.join(
        lab.rename({"as_of_date": "signal_date", "ticker": "_label_ticker", "cik": "_label_cik"}),
        left_on=["signal_date", "cik"], right_on=["signal_date", "_label_cik"], how="left",
        suffix="_lab",
    )
    # If exact date missing, try ticker join for rows still null.
    missing = out["sector"].is_null() if "sector" in out.columns else pl.lit(True)
    ticker_join = eligible.select(["signal_date", "asset_id", "ticker"]).join(
        lab.rename({"as_of_date": "signal_date", "ticker": "_label_ticker"}),
        left_on=["signal_date", "ticker"], right_on=["signal_date", "_label_ticker"], how="left",
    ).select(["signal_date", "asset_id", *[f for f in fields if f in labels.columns]])
    out = out.drop([f for f in fields if f in out.columns] + ["_label_ticker"])
    return out.join(ticker_join, on=["signal_date", "asset_id"], how="left")


def historical_sector_coverage(eligible_with_labels: pl.DataFrame) -> dict[str, Any]:
    n = eligible_with_labels.height
    cov = {}
    for col in ("sector", "sic", "industry"):
        if col in eligible_with_labels.columns:
            cov[col] = float(eligible_with_labels[col].is_not_null().mean()) if n else 0.0
    by_month = []
    for sd, grp in eligible_with_labels.sort("signal_date").group_by("signal_date", maintain_order=True):
        if grp.height:
            by_month.append({
                "signal_date": str(sd[0]),
                "eligible": int(grp.height),
                "sector_coverage": float(grp["sector"].is_not_null().mean()) if "sector" in grp.columns else 0.0,
                "sic_coverage": float(grp["sic"].is_not_null().mean()) if "sic" in grp.columns else 0.0,
                "industry_coverage": float(grp["industry"].is_not_null().mean()) if "industry" in grp.columns else 0.0,
                "label_sources": {str(k): int(v) for k, v in grp["label_source"].value_counts().iter_rows()} if "label_source" in grp.columns else {},
            })
    return {"rows": n, "coverage": cov, "by_month": by_month}
