"""Validate AlphaSearch02 evidence and write the development-gate decision."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import math
import sqlite3
from pathlib import Path
from typing import Any

import polars as pl


TERMINAL_EVENTS = {"completed", "rejected", "errored"}


def audit_ledger(path: Path, expected_attempts: int = 800) -> dict[str, Any]:
    """Require one registration and one terminal event for every trial."""
    with closing(sqlite3.connect(path)) as conn:
        rows = conn.execute(
            "SELECT trial_id, event_type, payload_json FROM experiment_events "
            "ORDER BY recorded_at, event_id"
        ).fetchall()
    by_trial: dict[str, list[str]] = {}
    registrations: dict[tuple[int, int], str] = {}
    counts = {"registered": 0, "completed": 0, "rejected": 0, "errored": 0}
    for trial_id, event_type, payload_json in rows:
        if event_type not in counts:
            raise ValueError(f"unexpected event type {event_type!r} in {path}")
        counts[event_type] += 1
        by_trial.setdefault(trial_id, []).append(event_type)
        if event_type == "registered":
            payload = json.loads(payload_json)
            key = (int(payload["seed"]), int(payload["ordinal"]))
            if key in registrations:
                raise ValueError(f"duplicate seed/ordinal {key} in {path}")
            registrations[key] = payload["formula_hash"]
    malformed = {
        trial_id: events
        for trial_id, events in by_trial.items()
        if events.count("registered") != 1
        or sum(event in TERMINAL_EVENTS for event in events) != 1
        or len(events) != 2
    }
    if counts["registered"] != expected_attempts or malformed:
        raise ValueError(
            f"incomplete or malformed ledger {path}: counts={counts}, "
            f"malformed_trials={len(malformed)}"
        )
    return {
        "path": str(path),
        "event_counts": counts,
        "trials": len(by_trial),
        "valid": True,
        "registration_sequence": registrations,
    }


def tournament_yield(path: Path, minimum_dates: int = 700) -> dict[str, Any]:
    metrics = pl.read_parquet(path).filter(
        (pl.col("split") == "development")
        & (pl.col("horizon") == 5)
        & pl.col("mean_ic").is_finite()
        & pl.col("mean_top_minus_bottom").is_finite()
        & (pl.col("dates") >= minimum_dates)
    )
    positive = metrics.filter(
        (pl.col("mean_ic") > 0) & (pl.col("mean_top_minus_bottom") > 0)
    )
    best = metrics.sort(["mean_ic", "formula_hash"], descending=[True, False]).head(1)
    if best.is_empty():
        raise ValueError(f"no eligible five-session metrics in {path}")
    row = best.row(0, named=True)
    return {
        "eligible_formulas": metrics.height,
        "positive_ic_and_spread": positive.height,
        "best_mean_ic": float(row["mean_ic"]),
        "best_formula_hash": row["formula_hash"],
        "minimum_dates": minimum_dates,
    }


def run(root: Path) -> dict[str, Any]:
    artifact_root = root / "artifacts"
    locations = {
        "real": artifact_root / "alphasearch01",
        "label_permutation": artifact_root / "alphasearch02" / "label_permutation",
        "feature_permutation": artifact_root / "alphasearch02" / "feature_permutation",
    }
    audits = {name: audit_ledger(path / "experiments.sqlite") for name, path in locations.items()}
    real_sequence = audits["real"]["registration_sequence"]
    sequence_checks = {}
    for name in ("label_permutation", "feature_permutation"):
        sequence = audits[name]["registration_sequence"]
        differences = sum(real_sequence.get(key) != formula_hash for key, formula_hash in sequence.items())
        differences += len(set(real_sequence) - set(sequence))
        sequence_checks[name] = {
            "matches_real_formula_sequence": differences == 0,
            "differences": differences,
        }
        if differences:
            raise ValueError(f"{name} does not replay the real formula sequence")
    yields = {name: tournament_yield(path / "trial_metrics.parquet") for name, path in locations.items()}
    real = yields["real"]
    null_gate = all(
        real["best_mean_ic"] > yields[name]["best_mean_ic"]
        and real["positive_ic_and_spread"] > yields[name]["positive_ic_and_spread"]
        for name in ("label_permutation", "feature_permutation")
    )
    defense = json.loads((artifact_root / "alphasearch02" / "statistical_defense.json").read_text())
    reps = defense["representatives"]
    dsr_gate = bool(reps) and all(
        math.isfinite(rep["dsr"]["dsr_probability"])
        and rep["dsr"]["dsr_probability"] >= 0.95
        for rep in reps
    )
    pbo_gate = (
        math.isfinite(defense["full_tournament_cscv"]["pbo"])
        and defense["full_tournament_cscv"]["pbo"] <= 0.20
    )
    result = {
        "ledger_audits": {
            name: {key: value for key, value in audit.items() if key != "registration_sequence"}
            for name, audit in audits.items()
        },
        "formula_sequence_checks": sequence_checks,
        "tournament_yields": yields,
        "development_gates": {
            "real_exceeds_both_negative_controls": null_gate,
            "all_representatives_dsr_at_least_0_95": dsr_gate,
            "full_tournament_pbo_at_most_0_20": pbo_gate,
        },
    }
    result["development_gates"]["passed"] = all(result["development_gates"].values())
    result["decision"] = "eligible_for_one_time_holdout" if result["development_gates"]["passed"] else "stop_holdout_sealed"
    target = artifact_root / "alphasearch02" / "proof_summary.json"
    target.write_text(json.dumps(result, indent=2, sort_keys=True))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    print(json.dumps(run(Path(args.root)), indent=2, sort_keys=True))
