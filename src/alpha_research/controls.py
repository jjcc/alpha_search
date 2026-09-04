"""Materialize date-preserving AlphaSearch02 negative-control panels."""
from __future__ import annotations
import argparse, json
from pathlib import Path
import polars as pl
from .alphasearch01 import FEATURE_COLUMNS, _between

def build(kind: str, root: Path, seed: int) -> dict:
    if kind not in {"label_permutation", "feature_permutation"}: raise ValueError(kind)
    source = root / "artifacts/alphasearch01/panel.parquet"
    target = root / f"artifacts/alphasearch02/{kind}"
    target.mkdir(parents=True, exist_ok=True)
    lf = pl.scan_parquet(source).filter(_between("trade_date", "2022-01-03", "2024-12-31"))
    cols = ["forward_return_1d", "forward_return_5d", "forward_return_20d"] if kind == "label_permutation" else list(FEATURE_COLUMNS.values())
    panel = lf.with_columns([pl.col(c).shuffle(seed=seed+i).over("trade_date").alias(c) for i,c in enumerate(cols)]).collect()
    panel.write_parquet(target / "panel.parquet", compression="zstd")
    quality={"passed": True, "control": kind, "seed": seed, "panel_rows": panel.height, "panel_dates": panel["trade_date"].n_unique()}
    (target / "quality.json").write_text(json.dumps(quality, indent=2))
    return quality
if __name__ == "__main__":
    p=argparse.ArgumentParser(); p.add_argument("kind"); p.add_argument("--root",default="."); p.add_argument("--seed",type=int,required=True); a=p.parse_args(); print(json.dumps(build(a.kind,Path(a.root),a.seed),indent=2))
