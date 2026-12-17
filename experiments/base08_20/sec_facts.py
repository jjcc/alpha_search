"""AS20 original as-filed quarterly NetIncomeLoss / Assets panel builder."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

from .common import resolve_path


def _norm_cik(s: Any) -> str | None:
    if s is None:
        return None
    t = str(s).strip()
    if not t or not t.isdigit():
        return None
    return t.zfill(10)


def load_facts_records(config: Mapping[str, Any]) -> dict[str, Any]:
    base = resolve_path(config, "sec_facts_dir")
    files = sorted(base.glob("facts-*.parquet"))
    if not files:
        return {"blockers": [f"missing SEC facts parquet files under {base}"], "files": []}
    manifest = {}
    if (base / "manifest.json").exists():
        import json
        manifest = json.loads((base / "manifest.json").read_text())
    lf = pl.scan_parquet([str(p) for p in files])
    df = lf.filter(
        (pl.col("taxonomy") == "us-gaap")
        & pl.col("tag").is_in(["NetIncomeLoss", "Assets"])
        & (pl.col("unit") == "USD")
    ).select(
        "cik", "tag", "period_start", "period_end", "period_kind", "duration_days",
        "value", "accession", "form", "filed", "acceptance_utc", "fy", "fp",
    ).collect()
    total_rows = df.height
    # Keep only exact original periodic reports (exclude amendments /A and non-periodic forms).
    forms_all = df.group_by("form").len().sort("len", descending=True).head(20)
    df = df.filter(pl.col("form").is_in(["10-Q", "10-K"]))
    # Parse dates and normalize accepted flag; rows without accepted timestamp cannot be point-in-time.
    df = df.with_columns([
        pl.col("period_start").str.slice(0, 10).str.to_date().alias("period_start_d"),
        pl.col("period_end").str.slice(0, 10).str.to_date().alias("period_end_d"),
        pl.col("cik").cast(pl.Utf8).str.zfill(10).alias("cik_norm"),
    ])
    missing_acceptance = int(df["acceptance_utc"].is_null().sum())
    df = df.filter(pl.col("acceptance_utc").is_not_null())
    # Deduplicate exact duplicate rows and detect conflicting duplicate facts in same accession/period.
    before_dedupe = df.height
    df = df.unique()
    exact_duplicate_rows_removed = before_dedupe - df.height
    conflict_groups = 0
    if df.height:
        grp = df.group_by(["cik_norm", "tag", "period_start_d", "period_end_d", "period_kind", "accession"]).agg([
            pl.col("value").n_unique().alias("nvals"), pl.len().alias("nrows"),
        ])
        bad = grp.filter((pl.col("nvals") > 1) & (pl.col("nrows") > 1))
        conflict_groups = int(bad.height)
        if conflict_groups:
            bad_keys = bad.select(["cik_norm", "tag", "period_start_d", "period_end_d", "period_kind", "accession"])
            df = df.join(bad_keys, on=["cik_norm", "tag", "period_start_d", "period_end_d", "period_kind", "accession"], how="anti")
        # keep earliest accepted original filing per (cik, tag, period_start, period_end, period_kind)
        df = df.sort(["cik_norm", "tag", "period_start_d", "period_end_d", "period_kind", "acceptance_utc", "filed", "accession"])
        df = df.group_by(["cik_norm", "tag", "period_start_d", "period_end_d", "period_kind"], maintain_order=True).first()
    # Build per-CIK quarterly records and assets.
    quarters_by_cik: dict[str, dict[date, dict[str, Any]]] = defaultdict(dict)
    annual_by_cik: dict[str, list[dict[str, Any]]] = defaultdict(list)
    assets_by_cik: dict[str, list[dict[str, Any]]] = defaultdict(list)
    direct_q_count = 0
    if df.height:
        for r in df.iter_rows(named=True):
            cik = r["cik_norm"]
            v = r.get("value")
            if v is None or not np.isfinite(float(v)):
                continue
            val = float(v)
            item = {
                "value": val, "accession": r.get("accession"), "form": r.get("form"),
                "filed": r.get("filed"), "acceptance_utc": r.get("acceptance_utc"),
                "period_start": r.get("period_start_d"), "period_end": r.get("period_end_d"),
                "period_kind": r.get("period_kind"), "duration_days": r.get("duration_days"),
                "fy": r.get("fy"), "fp": r.get("fp"),
            }
            if r["tag"] == "Assets" and r.get("period_kind") == "instant" and r.get("period_end_d") is not None:
                assets_by_cik[cik].append(item)
            elif r["tag"] == "NetIncomeLoss":
                pk = r.get("period_kind")
                if pk == "quarter" and r.get("period_start_d") and r.get("period_end_d"):
                    quarters_by_cik[cik][r["period_end_d"]] = item
                    direct_q_count += 1
                elif pk == "annual" and r.get("period_start_d") and r.get("period_end_d"):
                    annual_by_cik[cik].append(item)
    # Derive Q4 from compatible annual minus first three originally reported quarters.
    derived_q4_count = 0
    for cik, annuals in annual_by_cik.items():
        for ann in annuals:
            a_start, a_end = ann["period_start"], ann["period_end"]
            if a_start is None or a_end is None:
                continue
            # existing quarter ending on annual end? use direct if present
            if a_end in quarters_by_cik[cik]:
                continue
            qs = []
            for pe, q in quarters_by_cik[cik].items():
                if q["period_start"] is not None and q["period_end"] is not None and a_start <= q["period_start"] <= q["period_end"] < a_end:
                    qs.append(q)
            qs.sort(key=lambda x: x["period_end"])
            # require first three distinct quarters aligning inside the fiscal year
            if len(qs) < 3:
                continue
            first3 = qs[:3]
            # contiguous gaps approximately quarterly (70-115 days) and annual end after third quarter
            ends = [q["period_end"] for q in first3] + [a_end]
            gaps = [(ends[i + 1] - ends[i]).days for i in range(3)]
            if not all(65 <= g <= 115 for g in gaps):
                continue
            # ensure first quarter starts near annual start
            if (first3[0]["period_start"] - a_start).days < -5 or (first3[0]["period_start"] - a_start).days > 20:
                continue
            q4_val = ann["value"] - sum(q["value"] for q in first3)
            q4 = dict(ann)
            q4["value"] = float(q4_val)
            q4["period_start"] = first3[-1]["period_end"]
            q4["period_end"] = a_end
            q4["period_kind"] = "quarter"
            q4["duration_days"] = (a_end - first3[-1]["period_end"]).days
            q4["derived_q4"] = True
            # Q4 becomes known only when annual filing accepted
            quarters_by_cik[cik][a_end] = q4
            derived_q4_count += 1
    for cik, qmap in quarters_by_cik.items():
        for q in qmap.values():
            q.setdefault("derived_q4", False)
    # Assets sorted by period_end.
    for cik in assets_by_cik:
        assets_by_cik[cik].sort(key=lambda x: x["period_end"])
    return {
        "blockers": [], "files": [str(p) for p in files], "manifest": manifest,
        "total_scanned_rows": total_rows, "forms_seen": {str(r["form"]): int(r["len"]) for r in forms_all.iter_rows(named=True)},
        "filtered_original_rows": int(df.height), "missing_acceptance_dropped": missing_acceptance,
        "exact_duplicate_rows_removed": exact_duplicate_rows_removed,
        "conflicting_duplicate_accession_period_groups_dropped": conflict_groups,
        "ciks_with_quarters": len(quarters_by_cik), "direct_quarter_records": direct_q_count,
        "derived_q4_records": derived_q4_count, "ciks_with_assets": len(assets_by_cik),
        "quarters_by_cik": dict(quarters_by_cik), "assets_by_cik": dict(assets_by_cik),
    }


def _close_utc(session_date: date) -> datetime:
    return datetime(session_date.year, session_date.month, session_date.day, 16, 0, 0, tzinfo=ZoneInfo("America/New_York")).astimezone(UTC)


def _assets_value_available(asset_rows: list[dict[str, Any]], period_end: date, cutoff: datetime) -> float | None:
    # earliest original instant fact for this period_end accepted before cutoff; rows sorted by period_end only, inspect matches
    best = None
    for r in asset_rows:
        if r["period_end"] != period_end:
            continue
        acc = r.get("acceptance_utc")
        if acc is not None and acc < cutoff:
            if best is None or acc < best.get("acceptance_utc"):
                best = r
    if best is None:
        return None
    val = float(best["value"])
    return val if np.isfinite(val) and val > 0 else None


def build_as20_signals(
    stock: Mapping[str, Any],
    elig: pl.DataFrame,
    facts: Mapping[str, Any],
    *,
    max_age_days: int = 180,
    min_valid_names: int = 500,
    min_coverage: float = 0.50,
) -> dict[str, Any]:
    sessions = stock["sessions"]; s_idx = stock["s_idx"]
    quarters = facts.get("quarters_by_cik", {})
    assets = facts.get("assets_by_cik", {})
    sched = {}
    universe_sched = {}
    coverage_rows = []
    selected_meta = []
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        sig_date = sd[0]
        si = s_idx.get(sig_date)
        if si is None:
            continue
        cutoff = _close_utc(sig_date)  # filing must be accepted before signal-day regular close
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        ciks = grp["cik"].to_list()
        scores = np.full(len(ids), np.nan, dtype=np.float64)
        age_days_arr = np.full(len(ids), np.nan)
        cik_valid = 0
        used_accessions = {}
        for i, c in enumerate(ciks):
            cn = _norm_cik(c)
            if cn is None or cn not in quarters:
                continue
            qmap = quarters[cn]
            # quarters available before cutoff and ended on/before signal date
            avail = []
            for pe, q in qmap.items():
                acc = q.get("acceptance_utc")
                if acc is not None and acc < cutoff and pe <= sig_date:
                    avail.append(q)
            if len(avail) < 5:
                continue
            avail.sort(key=lambda x: x["period_end"])
            latest = avail[-1]
            age = (sig_date - latest["period_end"]).days
            age_days_arr[i] = age
            if age < 0 or age > max_age_days:
                continue
            # require the five latest records to be consecutive quarters with matching durations/gaps
            last5 = avail[-5:]
            ok = True
            for q in last5:
                dur = q.get("duration_days")
                if q.get("period_start") is None or q.get("period_end") is None:
                    ok = False; break
                if dur is not None and not (70 <= int(dur) <= 115):
                    ok = False; break
                if not q.get("accession"):
                    ok = False; break
            if not ok:
                continue
            gaps = [(last5[k + 1]["period_end"] - last5[k]["period_end"]).days for k in range(4)]
            if not all(70 <= g <= 115 for g in gaps):
                continue
            old = last5[0]
            assets_val = _assets_value_available(assets.get(cn, []), old["period_end"], cutoff)
            if assets_val is None:
                continue
            # Require original distinct accessions for latest and year-ago quarter (cannot be same filing).
            if latest.get("accession") == old.get("accession"):
                continue
            score = (float(latest["value"]) - float(old["value"])) / assets_val
            if not np.isfinite(score):
                continue
            scores[i] = score
            used_accessions[int(ids[i])] = {
                "latest_period_end": str(latest["period_end"]), "old_period_end": str(old["period_end"]),
                "latest_accession": latest.get("accession"), "old_accession": old.get("accession"),
                "latest_derived_q4": bool(latest.get("derived_q4")), "old_derived_q4": bool(old.get("derived_q4")),
                "assets_old": assets_val,
            }
            cik_valid += 1
        d = grp.with_columns([pl.Series("score", scores), pl.Series("latest_quarter_age_days", age_days_arr)])
        valid_mask = np.isfinite(scores)
        valid_ids = ids[valid_mask]
        d_valid = d.filter(pl.col("score").is_not_null()).sort(["score", "stable_id", "asset_id"], descending=[True, False, False])
        top_ids = [int(x) for x in d_valid.head(100)["asset_id"].to_list()]
        sched[sig_date] = top_ids
        nvalid = int(d_valid.height)
        universe_sched[sig_date] = [(int(a), 1.0 / nvalid) for a in d_valid["asset_id"].to_list()] if nvalid > 0 else []
        coverage = float(valid_mask.sum() / max(1, len(ids)))
        coverage_rows.append({
            "signal_date": str(sig_date), "eligible": int(len(ids)), "valid_score": int(valid_mask.sum()),
            "coverage": coverage, "selected": len(top_ids),
            "cik_linked_eligible": int(sum(1 for c in ciks if _norm_cik(c) is not None)),
        })
        selected_meta.append({"signal_date": str(sig_date), "selected_metadata": {str(i): used_accessions.get(int(i)) for i in top_ids[:10]}})
    # Equal-weight same-coverage universe schedule (all valid names per month); returned as lists for custom weight run.
    coverage_pass = bool(all(r["valid_score"] >= min_valid_names and r["coverage"] >= min_coverage for r in coverage_rows)) if coverage_rows else False
    return {
        "name": "PRIMARY", "schedule": sched, "equal_coverage_schedule": universe_sched,
        "coverage_rows": coverage_rows,
        "coverage_pass": coverage_pass, "min_valid_month": int(min((r["valid_score"] for r in coverage_rows), default=0)),
        "min_coverage_month": float(min((r["coverage"] for r in coverage_rows), default=0.0)),
        "selected_metadata_sample": selected_meta[:3],
    }
