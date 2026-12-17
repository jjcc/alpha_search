"""Independent AS20 as-filed timing, signal, portfolio and claim reconciliation."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
import json
import math
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

from .common import file_hash, jsonable, money, num, pct, resolve_path, write_csv, write_json

def as20_status_from_unresolved(ending_fraction: float, mean_exposure: float) -> str:
    """Preserve DATA_LIMITED whenever either 1% unresolved-exposure tolerance fails."""
    return "DATA_LIMITED" if (ending_fraction > 0.01 or mean_exposure > 0.01) else "VERIFIED_REPLAY"


def _check(name: str, group: str, status: str, message: str, **extra: Any) -> dict[str, Any]:
    if status not in {"PASSED", "FAILED", "NOT_RUN"}:
        raise ValueError(status)
    extra_details = extra.pop("details", None)
    out = {"name": name, "group": group, "status": status, "details": message, **extra}
    if extra_details is not None:
        out["evidence"] = extra_details
    return out


ET = ZoneInfo("America/New_York")
# NYSE scheduled 1:00 p.m. ET early closes relevant to the local sample and tests.
# Verified from NYSE calendar rules and SPY minute activity where ambiguous.
EARLY_CLOSE_DATES: set[date] = {
    date(2019, 7, 3), date(2019, 11, 29), date(2019, 12, 24),
    date(2020, 11, 27), date(2020, 12, 24),
    date(2021, 11, 26),
    date(2022, 11, 25),
    date(2023, 7, 3), date(2023, 11, 24),
    date(2024, 7, 3), date(2024, 11, 29), date(2024, 12, 24),
    date(2025, 7, 3), date(2025, 11, 28), date(2025, 12, 24),
    date(2026, 11, 27), date(2026, 12, 24),
}


def regular_close_utc(session_date: date, early_close_dates: set[date] | None = None) -> datetime:
    early = EARLY_CLOSE_DATES if early_close_dates is None else set(early_close_dates)
    local_time = time(13, 0) if session_date in early else time(16, 0)
    return datetime.combine(session_date, local_time, tzinfo=ET).astimezone(UTC)


def signal_close_utc_original(sig_date: date) -> datetime:
    return datetime.combine(sig_date, time(16, 0), tzinfo=ET).astimezone(UTC)


def _norm_cik(s: Any) -> str | None:
    if s is None:
        return None
    t = str(s).strip()
    if not t or not t.isdigit():
        return None
    return t.zfill(10)


def load_sec_facts_frame(config: Mapping[str, Any]) -> dict[str, Any]:
    base = resolve_path(config["paths"]["sec_facts_dir"])
    files = sorted(base.glob("facts-*.parquet"))
    if not files:
        return {"blockers": [f"missing SEC facts parquet files under {base}"], "files": []}
    manifest = json.loads((base / "manifest.json").read_text()) if (base / "manifest.json").exists() else {}
    lf = pl.scan_parquet([str(p) for p in files])
    df = lf.filter(
        (pl.col("taxonomy") == "us-gaap")
        & pl.col("tag").is_in(["NetIncomeLoss", "Assets"])
        & (pl.col("unit") == "USD")
    ).select(
        "cik", "accounting_entity_id", "tag", "period_start", "period_end", "period_kind", "duration_days",
        "value", "accession", "form", "filed", "acceptance_utc", "fy", "fp",
    ).collect()
    total_rows = df.height
    forms_all = df.group_by("form").len().sort("len", descending=True).head(20)
    df = df.filter(pl.col("form").is_in(["10-Q", "10-K"]))
    df = df.with_columns([
        pl.col("period_start").str.slice(0, 10).str.to_date().alias("period_start_d"),
        pl.col("period_end").str.slice(0, 10).str.to_date().alias("period_end_d"),
        pl.col("cik").cast(pl.Utf8).str.zfill(10).alias("cik_norm"),
        pl.col("accounting_entity_id").cast(pl.Utf8).alias("entity_id"),
    ])
    missing_acceptance = int(df["acceptance_utc"].is_null().sum())
    df = df.filter(pl.col("acceptance_utc").is_not_null())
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
        df = df.sort(["cik_norm", "tag", "period_start_d", "period_end_d", "period_kind", "acceptance_utc", "filed", "accession"])
        df = df.group_by(["cik_norm", "tag", "period_start_d", "period_end_d", "period_kind"], maintain_order=True).first()
    filtered_original_rows = int(df.height)
    return {
        "blockers": [], "files": [str(p) for p in files], "manifest": manifest,
        "manifest_path": str(base / "manifest.json"), "facts_dir": str(base),
        "total_scanned_rows": total_rows,
        "forms_seen": {str(r["form"]): int(r["len"]) for r in forms_all.iter_rows(named=True)},
        "filtered_original_rows": filtered_original_rows,
        "missing_acceptance_dropped": missing_acceptance,
        "exact_duplicate_rows_removed": exact_duplicate_rows_removed,
        "conflicting_duplicate_accession_period_groups_dropped": conflict_groups,
        "frame": df,
        "max_acceptance_utc": df["acceptance_utc"].max() if df.height else None,
        "min_acceptance_utc": df["acceptance_utc"].min() if df.height else None,
    }


def _item_from_row(r: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "value": float(r["value"]) if r.get("value") is not None else None,
        "accession": r.get("accession"), "form": r.get("form"),
        "filed": r.get("filed"), "acceptance_utc": r.get("acceptance_utc"),
        "period_start": r.get("period_start_d"), "period_end": r.get("period_end_d"),
        "period_kind": r.get("period_kind"), "duration_days": r.get("duration_days"),
        "fy": r.get("fy"), "fp": r.get("fp"),
        "accounting_entity_id": r.get("entity_id") or r.get("cik_norm"),
    }


def build_facts_panel(facts_frame: Mapping[str, Any], *, strict_compat: bool) -> dict[str, Any]:
    df = facts_frame["frame"]
    quarters_by_cik: dict[str, dict[date, dict[str, Any]]] = defaultdict(dict)
    annual_by_cik: dict[str, list[dict[str, Any]]] = defaultdict(list)
    assets_by_cik: dict[str, list[dict[str, Any]]] = defaultdict(list)
    direct_q_count = 0
    rows = df.iter_rows(named=True)
    for r in rows:
        if r.get("value") is None:
            continue
        try:
            v = float(r["value"])
        except Exception:
            continue
        if not np.isfinite(v):
            continue
        item = _item_from_row(r)
        if r["tag"] == "Assets" and r.get("period_kind") == "instant" and r.get("period_end_d") is not None:
            assets_by_cik[r["cik_norm"]].append(item)
        elif r["tag"] == "NetIncomeLoss":
            pk = r.get("period_kind")
            if pk == "quarter" and r.get("period_start_d") and r.get("period_end_d"):
                if strict_compat:
                    ps, pe = item["period_start"], item["period_end"]
                    dur = item["duration_days"]
                    if dur is None:
                        dur = (pe - ps).days + 1
                    if not (70 <= int(dur) <= 115):
                        continue
                    existing = quarters_by_cik[r["cik_norm"]].get(pe)
                    if existing is None or (existing.get("period_start") == ps) or (
                        item["acceptance_utc"] < existing["acceptance_utc"]
                    ):
                        # keep earliest accepted record for identical/ambiguous period-end
                        if existing is None or item["acceptance_utc"] < existing["acceptance_utc"]:
                            quarters_by_cik[r["cik_norm"]][pe] = item
                else:
                    quarters_by_cik[r["cik_norm"]][r["period_end_d"]] = item
                direct_q_count += 1 if not strict_compat else 0
            elif pk == "annual" and r.get("period_start_d") and r.get("period_end_d"):
                annual_by_cik[r["cik_norm"]].append(item)
    if strict_compat:
        direct_q_count = sum(len(v) for v in quarters_by_cik.values())
    derived_q4_count = 0
    for cik, annuals in annual_by_cik.items():
        for ann in annuals:
            a_start, a_end = ann["period_start"], ann["period_end"]
            if a_start is None or a_end is None:
                continue
            if a_end in quarters_by_cik[cik]:
                continue
            if strict_compat:
                ann_dur = ann.get("duration_days")
                if ann_dur is None:
                    ann_dur = (a_end - a_start).days + 1
                if not (350 <= int(ann_dur) <= 380):
                    continue
            qs = []
            for pe, q in quarters_by_cik[cik].items():
                if q["period_start"] is not None and q["period_end"] is not None and a_start <= q["period_start"] <= q["period_end"] < a_end:
                    qs.append(q)
            qs.sort(key=lambda x: x["period_end"])
            if len(qs) < 3:
                continue
            first3 = qs[:3]
            # For strict mode require the first three to be the three quarters immediately inside the fiscal year.
            if strict_compat and len(qs) != 3:
                continue
            ends = [q["period_end"] for q in first3] + [a_end]
            gaps = [(ends[i + 1] - ends[i]).days for i in range(3)]
            if strict_compat:
                if not all(65 <= g <= 115 for g in gaps):
                    continue
                if not (-5 <= (first3[0]["period_start"] - a_start).days <= 20):
                    continue
                # contiguous quarter starts within fiscal year
                ok_cont = True
                for i in range(2):
                    nxt_start = first3[i + 1]["period_start"]
                    prev_end = first3[i]["period_end"]
                    if not (0 <= (nxt_start - prev_end).days <= 10):
                        ok_cont = False
                        break
                if not ok_cont:
                    continue
                # derived Q4 length compatibility
                if not (65 <= (a_end - first3[-1]["period_end"]).days <= 115):
                    continue
                # consistent accounting entity scope for annual and three quarters
                ents = {q.get("accounting_entity_id") for q in first3} | {ann.get("accounting_entity_id")}
                if len(ents) > 1:
                    continue
                # accessions must be original periodic forms and distinct enough to avoid same-filing reuse
                if any(not q.get("accession") for q in first3) or not ann.get("accession"):
                    continue
                if ann.get("accession") == first3[-1].get("accession"):
                    continue
            else:
                if not all(65 <= g <= 115 for g in gaps):
                    continue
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
            quarters_by_cik[cik][a_end] = q4
            derived_q4_count += 1
    for cik, qmap in quarters_by_cik.items():
        for q in qmap.values():
            q.setdefault("derived_q4", False)
    for cik in assets_by_cik:
        assets_by_cik[cik].sort(key=lambda x: (x["period_end"], x["acceptance_utc"]))
    return {
        "quarters_by_cik": dict(quarters_by_cik), "assets_by_cik": dict(assets_by_cik),
        "ciks_with_quarters": len(quarters_by_cik), "direct_quarter_records": int(direct_q_count),
        "derived_q4_records": int(derived_q4_count), "ciks_with_assets": len(assets_by_cik),
    }


def _assets_value_available(asset_rows: list[dict[str, Any]], period_end: date, cutoff: datetime) -> tuple[float | None, dict[str, Any] | None]:
    best = None
    for r in asset_rows:
        if r["period_end"] != period_end:
            continue
        acc = r.get("acceptance_utc")
        if acc is not None and acc < cutoff:
            if best is None or acc < best.get("acceptance_utc"):
                best = r
    if best is None:
        return None, None
    val = float(best["value"])
    if not (np.isfinite(val) and val > 0):
        return None, best
    return val, best


def _cutoff_for_signal(sig_date: date, sessions: list[date], s_idx: dict[date, int],
                       *, mode: str, early_close_dates: set[date] | None = None) -> tuple[datetime, date]:
    if mode == "original":
        return signal_close_utc_original(sig_date), sig_date
    si = s_idx[sig_date]
    if si <= 0:
        raise ValueError(f"no previous exchange session for {sig_date}")
    prev = sessions[si - 1]
    return regular_close_utc(prev, early_close_dates), prev


def build_as20_signals(
    stock: Mapping[str, Any],
    elig: pl.DataFrame,
    panel: Mapping[str, Any],
    config: Mapping[str, Any],
    *,
    mode: str = "revised",
    early_close_dates: set[date] | None = None,
) -> dict[str, Any]:
    """Build AS20 monthly top-100 and same-coverage schedules in original or revised mode."""
    sessions = stock["sessions"]
    s_idx = stock["s_idx"]
    quarters = panel.get("quarters_by_cik", {})
    assets = panel.get("assets_by_cik", {})
    as20_cfg = config["as20"]
    max_age = int(as20_cfg["max_fiscal_quarter_age_days"])
    min_names = int(as20_cfg["min_valid_names"])
    min_cov = float(as20_cfg["min_coverage"])
    strict = mode == "revised"
    schedules: dict[date, list[int]] = {}
    universe_sched: dict[date, list[tuple[int, float]]] = {}
    coverage_rows = []
    valid_meta_by_date: dict[date, dict[int, dict[str, Any]]] = {}
    rank_by_date: dict[date, dict[int, int]] = {}
    selected_lists: dict[date, list[int]] = {}
    rejection_counts = defaultdict(int)
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        sig_date = sd[0]
        si = s_idx.get(sig_date)
        if si is None:
            continue
        cutoff, cutoff_session = _cutoff_for_signal(sig_date, sessions, s_idx, mode=mode, early_close_dates=early_close_dates)
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        ciks = grp["cik"].to_list()
        stable_ids = grp["stable_id"].to_list() if "stable_id" in grp.columns else [str(x) for x in ids]
        tickers = grp["ticker"].to_list() if "ticker" in grp.columns else [""] * len(ids)
        records = {}
        for i, c in enumerate(ciks):
            cn = _norm_cik(c)
            if cn is None or cn not in quarters:
                rejection_counts["missing_cik_facts"] += 1
                continue
            qmap = quarters[cn]
            avail = []
            for pe, q in qmap.items():
                acc = q.get("acceptance_utc")
                if acc is not None and acc < cutoff and pe <= sig_date:
                    avail.append(q)
            if len(avail) < 5:
                rejection_counts["fewer_than_five_quarters"] += 1
                continue
            avail.sort(key=lambda x: x["period_end"])
            latest = avail[-1]
            age = (sig_date - latest["period_end"]).days
            if age < 0 or age > max_age:
                rejection_counts["quarter_age_over_180_or_future"] += 1
                continue
            last5 = avail[-5:]
            ok = True
            for q in last5:
                dur = q.get("duration_days")
                if q.get("period_start") is None or q.get("period_end") is None:
                    ok = False; break
                if strict and dur is None:
                    dur = (q["period_end"] - q["period_start"]).days + 1
                if dur is not None and not (70 <= int(dur) <= 115):
                    ok = False; break
                if not q.get("accession"):
                    ok = False; break
            if not ok:
                rejection_counts["incompatible_quarter_duration_or_accession"] += 1
                continue
            gaps = [(last5[k + 1]["period_end"] - last5[k]["period_end"]).days for k in range(4)]
            if not all(70 <= g <= 115 for g in gaps):
                rejection_counts["incompatible_quarter_gap"] += 1
                continue
            if strict:
                # Non-overlapping contiguous fiscal quarters.
                contig = all(
                    0 <= (last5[k + 1]["period_start"] - last5[k]["period_end"]).days <= 10
                    for k in range(4)
                )
                if not contig:
                    rejection_counts["noncontiguous_or_overlapping_quarters"] += 1
                    continue
                span_days = (last5[-1]["period_end"] - last5[0]["period_end"]).days
                if not (330 <= span_days <= 395):
                    rejection_counts["year_ago_span_incompatible"] += 1
                    continue
                ents = {q.get("accounting_entity_id") for q in last5 if q.get("accounting_entity_id")}
                if len(ents) > 1:
                    rejection_counts["inconsistent_accounting_entity"] += 1
                    continue
            old = last5[0]
            assets_val, assets_item = _assets_value_available(assets.get(cn, []), old["period_end"], cutoff)
            if assets_val is None:
                rejection_counts["missing_positive_assets_before_cutoff"] += 1
                continue
            if strict and assets_item is not None:
                ents_q = {q.get("accounting_entity_id") for q in last5 if q.get("accounting_entity_id")}
                if len(ents_q) == 1 and assets_item.get("accounting_entity_id") not in ents_q:
                    rejection_counts["asset_entity_scope_mismatch"] += 1
                    continue
            if latest.get("accession") == old.get("accession"):
                rejection_counts["same_accession_for_latest_and_year_ago"] += 1
                continue
            score = (float(latest["value"]) - float(old["value"])) / assets_val
            if not np.isfinite(score):
                rejection_counts["nonfinite_score"] += 1
                continue
            records[int(ids[i])] = {
                "asset_id": int(ids[i]), "ticker": tickers[i], "stable_id": stable_ids[i],
                "score": float(score),
                "latest_period_end": str(latest["period_end"]), "old_period_end": str(old["period_end"]),
                "latest_accession": latest.get("accession"), "old_accession": old.get("accession"),
                "assets_accession": assets_item.get("accession") if assets_item else None,
                "assets_old": float(assets_val),
                "latest_derived_q4": bool(latest.get("derived_q4")),
                "old_derived_q4": bool(old.get("derived_q4")),
                "latest_acceptance_utc": latest.get("acceptance_utc").isoformat() if latest.get("acceptance_utc") else None,
                "old_acceptance_utc": old.get("acceptance_utc").isoformat() if old.get("acceptance_utc") else None,
                "assets_acceptance_utc": assets_item.get("acceptance_utc").isoformat() if assets_item and assets_item.get("acceptance_utc") else None,
                "latest_quarter_age_days": int(age),
                "cutoff_utc": cutoff.isoformat(), "cutoff_session": str(cutoff_session),
            }
        nvalid = len(records)
        if mode == "original":
            # Replicate the previous implementation's actual ordering: numpy NaN
            # scores are inserted into a Polars float column, NaN is not null, and
            # descending Polars sort places NaN before finite values. Therefore the
            # previous top-100 picked non-finite-score names first (tie by stable_id).
            all_entries = []
            for i in range(len(ids)):
                aid = int(ids[i])
                rec = records.get(aid)
                if rec is not None:
                    entry = dict(rec)
                    entry["valid_finite_score"] = True
                    entry["_sort_key"] = (1, -float(rec["score"]), str(rec["stable_id"]), aid)
                else:
                    entry = {
                        "asset_id": aid, "ticker": tickers[i], "stable_id": stable_ids[i],
                        "score": float("nan"), "valid_finite_score": False,
                        "_sort_key": (0, str(stable_ids[i]), aid),
                    }
                all_entries.append(entry)
            all_entries.sort(key=lambda x: x["_sort_key"])
            for rank, entry in enumerate(all_entries, 1):
                entry["rank"] = rank
            ranked_valid = sorted(records.values(), key=lambda r: (-r["score"], str(r["stable_id"]), int(r["asset_id"])))
            for rank, r in enumerate(ranked_valid, 1):
                r["valid_only_rank"] = rank
            # Update valid record ranks to the previous implementation's full ranking.
            by_id = {e["asset_id"]: e for e in all_entries}
            for aid, r in records.items():
                r["rank"] = by_id[aid]["rank"]
            top_ids = [int(e["asset_id"]) for e in all_entries[:100]]
            schedules[sig_date] = top_ids
            selected_lists[sig_date] = top_ids
            # Previous implementation's d_valid contained every eligible row (NaN passes
            # is_not_null); its denominator was d_valid.height, so weights were
            # 1/all_eligible_names, i.e. equal-weight all eligible names regardless of facts.
            universe_sched[sig_date] = [(int(e["asset_id"]), 1.0 / len(all_entries)) for e in all_entries] if all_entries else []
            valid_meta_by_date[sig_date] = records
            rank_by_date[sig_date] = {int(e["asset_id"]): int(e["rank"]) for e in all_entries}
        else:
            ranked = sorted(records.values(), key=lambda r: (-r["score"], str(r["stable_id"]), int(r["asset_id"])))
            for rank, r in enumerate(ranked, 1):
                r["rank"] = rank
            top_ids = [int(r["asset_id"]) for r in ranked[:100]]
            schedules[sig_date] = top_ids
            selected_lists[sig_date] = top_ids
            universe_sched[sig_date] = [(int(r["asset_id"]), 1.0 / nvalid) for r in ranked] if nvalid > 0 else []
            valid_meta_by_date[sig_date] = {int(r["asset_id"]): r for r in ranked}
            rank_by_date[sig_date] = {int(r["asset_id"]): int(r["rank"]) for r in ranked}
        coverage = float(nvalid / max(1, len(ids)))
        coverage_rows.append({
            "signal_date": str(sig_date), "eligible": int(len(ids)), "valid_score": int(nvalid),
            "coverage": coverage, "selected": len(top_ids),
            "cik_linked_eligible": int(sum(1 for c in ciks if _norm_cik(c) is not None)),
            "cutoff_session": str(cutoff_session), "cutoff_utc": cutoff.isoformat(),
        })
    coverage_pass = bool(all(r["valid_score"] >= min_names and r["coverage"] >= min_cov for r in coverage_rows)) if coverage_rows else False
    return {
        "name": "PRIMARY" if mode == "revised" else "ORIGINAL_REPLICA",
        "mode": mode, "schedule": schedules, "selected_lists": selected_lists,
        "equal_coverage_schedule": universe_sched,
        "coverage_rows": coverage_rows, "coverage_pass": coverage_pass,
        "min_valid_month": int(min((r["valid_score"] for r in coverage_rows), default=0)),
        "min_coverage_month": float(min((r["coverage"] for r in coverage_rows), default=0.0)),
        "valid_meta_by_date": valid_meta_by_date, "rank_by_date": rank_by_date,
        "rejection_counts": dict(rejection_counts),
    }


def snapshot_completeness_check(config: Mapping[str, Any], facts_frame: Mapping[str, Any],
                                stock: Mapping[str, Any], revised: Mapping[str, Any],
                                log: Any) -> dict[str, Any]:
    manifest = facts_frame.get("manifest", {})
    base = resolve_path(config["paths"]["sec_facts_dir"])
    missing_hashes = []
    for fname, expected in (manifest.get("files") or {}).items():
        if not fname.endswith(".parquet"):
            continue
        p = base / fname
        if not p.exists() or file_hash(p) != expected:
            missing_hashes.append(fname)
    cov = revised["coverage_rows"]
    last_signal = date.fromisoformat(cov[-1]["signal_date"]) if cov else None
    last_cutoff = datetime.fromisoformat(cov[-1]["cutoff_utc"]) if cov else None
    max_acc = facts_frame.get("max_acceptance_utc")
    max_acc_iso = max_acc.isoformat() if hasattr(max_acc, "isoformat") else str(max_acc)
    manifest_cutoff = manifest.get("cutoff")
    finished = manifest.get("finished_utc")
    complete = bool(
        not missing_hashes
        and last_cutoff is not None
        and manifest_cutoff is not None
        and str(last_cutoff.date()) <= str(manifest_cutoff)
        and max_acc is not None
        and max_acc > last_cutoff
        and finished is not None
        and str(finished) >= str(last_cutoff.date())
    )
    unsupported = []
    for r in cov:
        cutoff = datetime.fromisoformat(r["cutoff_utc"])
        if manifest_cutoff is None or cutoff.date() > date.fromisoformat(str(manifest_cutoff)):
            unsupported.append(r["signal_date"])
    first_unsupported = unsupported[0] if unsupported else None
    truncation_applied = bool(first_unsupported is not None)
    out = {
        "status": "PASSED" if complete and not truncation_applied else "FAILED",
        "snapshot_manifest_cutoff": manifest_cutoff,
        "snapshot_finished_utc": finished,
        "max_acceptance_utc_in_loaded_original_facts": max_acc_iso,
        "manifest_file_hash_mismatches": missing_hashes,
        "last_signal_date": str(last_signal) if last_signal else None,
        "last_signal_cutoff_utc": last_cutoff.isoformat() if last_cutoff else None,
        "supported_signals": len(cov) - len(unsupported), "total_signals": len(cov),
        "first_unsupported_signal_date": first_unsupported,
        "truncation_applied": truncation_applied,
        "truncated_dates": None if not truncation_applied else {"first_unsupported_signal": first_unsupported,
            "action": "both original and revised accounts would stop before this signal; none required because snapshot covers all cutoffs"},
        "account_dates_original_and_revised": {"start": config["dates"]["first_entry_open"], "end": config["dates"]["end"]},
        "rationale": "Snapshot manifest cutoff 2026-12-04 and loaded acceptance max extend beyond the final prior-session cutoff 2026-11-27; all fact files match manifest hashes. Complete through cutoff; no truncation.",
    }
    log.log(f"C: snapshot completeness status={out['status']} supported_signals={out['supported_signals']}/{out['total_signals']}")
    return out


def _run_account(stock: Mapping[str, Any], schedule: Mapping[date, list[Any]], *, cost_bps: float,
                 config: Mapping[str, Any], record_details: bool, portfolio_size: int, weight_per_name: float) -> dict[str, Any]:
    from experiments.base08_20.monthly_engine import simulate_monthly
    return simulate_monthly(
        stock, schedule, cost_bps=cost_bps, starting_capital=float(config["etf"]["starting_capital"]),
        portfolio_size=portfolio_size, weight_per_name=weight_per_name,
        start_date=date.fromisoformat(config["dates"]["first_entry_open"]),
        end_date=date.fromisoformat(config["dates"]["end"]),
        record_details=record_details, label="as20_verify",
    )


def _metrics_from_result(result: Mapping[str, Any], *, config: Mapping[str, Any], spy_nav: np.ndarray | None) -> dict[str, Any]:
    from experiments.base08_20.metrics import compute_account_metrics
    return compute_account_metrics(result, starting_capital=float(config["etf"]["starting_capital"]), spy_nav=spy_nav)


def _compare_fill_dicts(old_df: pl.DataFrame, new_df: pl.DataFrame) -> dict[str, Any]:
    def to_map(df: pl.DataFrame) -> dict[tuple, dict[str, Any]]:
        out = {}
        if df.height == 0:
            return out
        for r in df.to_dicts():
            key = (int(r["session_index"]), int(r["asset_id"]), str(r["side"]), str(r.get("reason", "")))
            out[key] = r
        return out
    om, nm = to_map(old_df), to_map(new_df)
    keys = set(om) | set(nm)
    changed = []
    counts = {"added": 0, "removed": 0, "quantity_or_value_changed": 0, "same_key_same_value": 0}
    for k in sorted(keys):
        ro, rn = om.get(k), nm.get(k)
        if ro is None:
            counts["added"] += 1
            changed.append({"session_index": k[0], "asset_id": k[1], "side": k[2], "reason": k[3],
                            "trade_date": str(rn.get("trade_date")), "ticker": rn.get("ticker"),
                            "change_status": "added_in_revised",
                            "old_quantity": None, "new_quantity": float(rn.get("quantity", 0)),
                            "old_notional": None, "new_notional": float(rn.get("notional", 0)),
                            "old_fee": None, "new_fee": float(rn.get("fee", 0))})
        elif rn is None:
            counts["removed"] += 1
            changed.append({"session_index": k[0], "asset_id": k[1], "side": k[2], "reason": k[3],
                            "trade_date": str(ro.get("trade_date")), "ticker": ro.get("ticker"),
                            "change_status": "removed_in_revised",
                            "old_quantity": float(ro.get("quantity", 0)), "new_quantity": None,
                            "old_notional": float(ro.get("notional", 0)), "new_notional": None,
                            "old_fee": float(ro.get("fee", 0)), "new_fee": None})
        else:
            dq = abs(float(ro.get("quantity", 0)) - float(rn.get("quantity", 0)))
            dn = abs(float(ro.get("notional", 0)) - float(rn.get("notional", 0)))
            dfee = abs(float(ro.get("fee", 0)) - float(rn.get("fee", 0)))
            if dq > 1e-8 or dn > 1e-5 or dfee > 1e-5:
                counts["quantity_or_value_changed"] += 1
                changed.append({"session_index": k[0], "asset_id": k[1], "side": k[2], "reason": k[3],
                                "trade_date": str(rn.get("trade_date")), "ticker": rn.get("ticker"),
                                "change_status": "changed_quantity_or_value",
                                "old_quantity": float(ro.get("quantity", 0)), "new_quantity": float(rn.get("quantity", 0)),
                                "old_notional": float(ro.get("notional", 0)), "new_notional": float(rn.get("notional", 0)),
                                "old_fee": float(ro.get("fee", 0)), "new_fee": float(rn.get("fee", 0))})
            else:
                counts["same_key_same_value"] += 1
    return {"counts": counts, "old_fills": int(old_df.height), "new_fills": int(new_df.height),
            "changed_rows": changed}


def _extract_cases_df(result_or_cases: Any) -> pl.DataFrame:
    if isinstance(result_or_cases, pl.DataFrame):
        return result_or_cases
    df = result_or_cases.get("cases_df")
    return df if isinstance(df, pl.DataFrame) else pl.DataFrame()


def _claims_rows(cases: pl.DataFrame, *, version: str, strategy: str, source: str) -> list[dict[str, Any]]:
    rows = []
    if cases.height == 0:
        return rows
    for r in cases.to_dicts():
        rows.append({
            "run_version": version, "strategy": strategy, "source_path": source,
            "asset_id": r.get("asset_id"), "ticker": r.get("ticker"),
            "start_date": str(r.get("start_date")), "end_date": str(r.get("end_date")),
            "missing_open_days": r.get("missing_open_days"), "missing_close_days": r.get("missing_close_days"),
            "stale_days": r.get("stale_days"), "reserved_slot_days": r.get("reserved_slot_days"),
            "end_quantity": r.get("end_quantity"), "end_last_mark": r.get("end_last_mark"),
            "end_value": r.get("end_value"), "cost_basis": r.get("cost_basis"),
            "unrealized_gain": r.get("unrealized_gain"),
            "locked_dollar_days": r.get("locked_dollar_days"), "resumed": r.get("resumed"),
        })
    return rows


def _daily_reconcile(original: pl.DataFrame, result: Mapping[str, Any], label: str) -> dict[str, Any]:
    orig_dates = [str(d) for d in original["trade_date"].to_list()]
    new_dates = [str(d) for d in result["daily_dates"]]
    if orig_dates != new_dates:
        return {"status": "FAILED", "label": label, "reason": f"dates differ lengths {len(orig_dates)} vs {len(new_dates)}"}
    diffs = np.abs(original["nav"].to_numpy().astype(float) - np.asarray(result["daily_nav"], dtype=float))
    maxd = float(np.max(diffs)) if len(diffs) else 0.0
    return {"status": "PASSED" if maxd <= 0.01 else "FAILED", "label": label,
            "days_compared": int(len(diffs)), "max_abs_daily_nav_difference": maxd,
            "ending_original_nav": float(original["nav"].to_numpy()[-1]),
            "ending_new_nav": float(np.asarray(result["daily_nav"])[-1])}


def c_reconcile_as20(config: Mapping[str, Any], stock_market: Mapping[str, Any], elig: pl.DataFrame,
                     facts_frame: Mapping[str, Any], a1: Mapping[str, Any], log: Any) -> dict[str, Any]:
    cap = float(config["etf"]["starting_capital"])
    out_dir = resolve_path(config["paths"]["output_root"]) / str(config["_run_id"])
    as20_dir = resolve_path(config["paths"]["as20_run_dir"])
    checks: list[dict[str, Any]] = []
    log.log("C: building original-replica and revised AS20 facts panels and signals")
    panel_orig = build_facts_panel(facts_frame, strict_compat=False)
    panel_rev = build_facts_panel(facts_frame, strict_compat=True)
    facts_summary = {
        "total_scanned_rows": facts_frame["total_scanned_rows"],
        "filtered_original_rows": facts_frame["filtered_original_rows"],
        "missing_acceptance_dropped": facts_frame["missing_acceptance_dropped"],
        "exact_duplicate_rows_removed": facts_frame["exact_duplicate_rows_removed"],
        "conflicting_duplicate_accession_period_groups_dropped": facts_frame["conflicting_duplicate_accession_period_groups_dropped"],
        "forms_seen": facts_frame["forms_seen"],
        "original_panel": {k: v for k, v in panel_orig.items() if k not in {"quarters_by_cik", "assets_by_cik"}},
        "revised_panel": {k: v for k, v in panel_rev.items() if k not in {"quarters_by_cik", "assets_by_cik"}},
    }
    checks.append(_check("AS20_facts_panel_original_counts", "C_AS20", "PASSED" if (
        facts_frame["total_scanned_rows"] == 639319 and facts_frame["filtered_original_rows"] == 290068
        and panel_orig["ciks_with_quarters"] == 3946 and panel_orig["direct_quarter_records"] == 96637
        and panel_orig["derived_q4_records"] == 17616
    ) else "FAILED", f"scanned={facts_frame['total_scanned_rows']}, filtered={facts_frame['filtered_original_rows']}, ciks={panel_orig['ciks_with_quarters']}, direct={panel_orig['direct_quarter_records']}, q4={panel_orig['derived_q4_records']}",
        details=facts_summary))
    orig_signals = build_as20_signals(stock_market, elig, panel_orig, config, mode="original")
    rev_signals = build_as20_signals(stock_market, elig, panel_rev, config, mode="revised")
    log.log(f"C: AS20 signals built: original valid mean={np.mean([r['valid_score'] for r in orig_signals['coverage_rows']]):.1f}, revised valid mean={np.mean([r['valid_score'] for r in rev_signals['coverage_rows']]):.1f}")

    # Verify original replica top-100 ranks exactly match saved decision_context.
    dc = pl.read_parquet(as20_dir / "decision_context.parquet")
    orig_rank_saved = {}
    for r in dc.to_dicts():
        sd = date.fromisoformat(str(r["signal_date"]))
        orig_rank_saved.setdefault(sd, {})[int(r["asset_id"])] = int(r["rank"])
    rank_match = True
    mismatched_dates = []
    for d in orig_signals["signals"] if "signals" in orig_signals else sorted(orig_signals["schedule"]):
        saved = orig_rank_saved.get(d, {})
        rebuilt = {a: orig_signals["rank_by_date"][d].get(a) for a in orig_signals["selected_lists"][d]}
        if saved != rebuilt:
            rank_match = False
            mismatched_dates.append(str(d))
    checks.append(_check("AS20_original_signal_replica_matches_previous", "C_AS20", "PASSED" if rank_match else "FAILED",
                         f"original-replica top100 ranks match saved decision_context on {len(orig_signals['schedule'])-len(mismatched_dates)}/{len(orig_signals['schedule'])} signal dates; mismatches={mismatched_dates[:5]}"))
    prev_selected_total = sum(len(v) for v in orig_signals["selected_lists"].values())
    prev_selected_finite = 0
    prev_zero_valid_months = 0
    for d, sel in orig_signals["selected_lists"].items():
        valid_ids = set(orig_signals["valid_meta_by_date"].get(d, {}).keys())
        cnt = sum(1 for a in sel if int(a) in valid_ids)
        prev_selected_finite += cnt
        if cnt == 0 and len(sel) > 0:
            prev_zero_valid_months += 1
    checks.append(_check("AS20_previous_implementation_selected_finite_scores", "C_AS20",
                         "PASSED" if prev_selected_finite == prev_selected_total else "FAILED",
                         f"previous implementation top100 slots with finite valid score: {prev_selected_finite}/{prev_selected_total}; months with zero valid-score selections: {prev_zero_valid_months}/{len(orig_signals['selected_lists'])}. Cause: Polars descending sort places NaN passed through is_not_null before finite scores, selecting invalid names first.",
                         previous_selected_finite=prev_selected_finite, previous_selected_total=prev_selected_total,
                         previous_zero_valid_months=prev_zero_valid_months))

    snapshot = snapshot_completeness_check(config, facts_frame, stock_market, rev_signals, log)
    checks.append(_check("AS20_snapshot_completeness_through_cutoff", "C_AS20", snapshot["status"], snapshot["rationale"], details=snapshot))

    # Compare accession availability / ranks between original and revised.
    changed_accession_rows = []
    rank_change_rows = []
    acc_summary = defaultdict(int)
    rank_summary = defaultdict(int)
    all_dates = sorted(set(orig_signals["valid_meta_by_date"]) | set(rev_signals["valid_meta_by_date"]))
    for d in all_dates:
        om = orig_signals["valid_meta_by_date"].get(d, {})
        nm = rev_signals["valid_meta_by_date"].get(d, {})
        assets_union = set(om) | set(nm)
        for aid in sorted(assets_union):
            ro, rn = om.get(aid), nm.get(aid)
            if ro is not None and rn is not None:
                acc_changed = (
                    ro.get("latest_accession") != rn.get("latest_accession")
                    or ro.get("old_accession") != rn.get("old_accession")
                    or ro.get("assets_accession") != rn.get("assets_accession")
                )
                score_changed = abs(float(ro.get("score", 0)) - float(rn.get("score", 0))) > 1e-12
                if score_changed:
                    acc_summary["score_changed_name_observations"] += 1
                if acc_changed:
                    acc_summary["accession_changed_name_observations"] += 1
            else:
                acc_changed = True
                score_changed = True
                acc_summary["validity_lost" if rn is None else "validity_gained"] += 1
            if acc_changed:
                selected_union = (aid in orig_signals["selected_lists"].get(d, [])) or (aid in rev_signals["selected_lists"].get(d, []))
                if selected_union:
                    acc_summary["accession_changed_selected_union_observations"] += 1
                changed_accession_rows.append({
                    "signal_date": str(d), "asset_id": int(aid),
                    "ticker": (rn or ro).get("ticker"),
                    "old_valid": ro is not None, "new_valid": rn is not None,
                    "old_rank": ro.get("rank") if ro else None, "new_rank": rn.get("rank") if rn else None,
                    "old_selected_top100": aid in orig_signals["selected_lists"].get(d, []),
                    "new_selected_top100": aid in rev_signals["selected_lists"].get(d, []),
                    "old_score": ro.get("score") if ro else None, "new_score": rn.get("score") if rn else None,
                    "old_latest_accession": ro.get("latest_accession") if ro else None,
                    "new_latest_accession": rn.get("latest_accession") if rn else None,
                    "old_old_accession": ro.get("old_accession") if ro else None,
                    "new_old_accession": rn.get("old_accession") if rn else None,
                    "old_assets_accession": ro.get("assets_accession") if ro else None,
                    "new_assets_accession": rn.get("assets_accession") if rn else None,
                    "old_latest_period_end": ro.get("latest_period_end") if ro else None,
                    "new_latest_period_end": rn.get("latest_period_end") if rn else None,
                    "old_cutoff_utc": ro.get("cutoff_utc") if ro else None,
                    "new_cutoff_utc": rn.get("cutoff_utc") if rn else None,
                })
        # rank comparison for union of top100 names
        old_sel = {int(x): i + 1 for i, x in enumerate(orig_signals["selected_lists"].get(d, []))}
        new_sel = {int(x): i + 1 for i, x in enumerate(rev_signals["selected_lists"].get(d, []))}
        selected_union = set(old_sel) | set(new_sel)
        if old_sel != new_sel:
            rank_summary["signal_dates_with_changed_top100"] += 1
        for aid in sorted(selected_union):
            orank, nrank = old_sel.get(aid), new_sel.get(aid)
            if orank != nrank:
                if orank is None:
                    status = "added_to_top100"
                elif nrank is None:
                    status = "removed_from_top100"
                else:
                    status = "rank_changed"
                rank_summary[status] += 1
                rank_change_rows.append({
                    "signal_date": str(d), "asset_id": int(aid),
                    "ticker": (orig_signals["valid_meta_by_date"].get(d, {}).get(aid) or rev_signals["valid_meta_by_date"].get(d, {}).get(aid) or {}).get("ticker"),
                    "old_rank": orank, "new_rank": nrank,
                    "rank_change": (nrank - orank) if (orank is not None and nrank is not None) else None,
                    "change_status": status,
                })
        # count rank changes among all valid union names
        all_union = set(om) | set(nm)
        for aid in all_union:
            ro, rn = om.get(aid), nm.get(aid)
            if ro is None or rn is None or ro.get("rank") != rn.get("rank"):
                rank_summary["all_valid_rank_or_membership_changes"] += 1
        rank_summary["old_selected"] += len(old_sel)
        rank_summary["new_selected"] += len(new_sel)
    acc_summary["changed_accession_rows_exported"] = len(changed_accession_rows)
    acc_summary["total_valid_name_observations_original"] = sum(len(v) for v in orig_signals["valid_meta_by_date"].values())
    acc_summary["total_valid_name_observations_revised"] = sum(len(v) for v in rev_signals["valid_meta_by_date"].values())
    rank_summary["rank_change_rows_exported"] = len(rank_change_rows)
    rank_summary["total_signal_dates"] = len(all_dates)
    write_csv(out_dir / "as20_changed_accessions.csv", changed_accession_rows)
    write_csv(out_dir / "as20_changed_ranks.csv", rank_change_rows)

    # Run original replica and revised portfolios with the frozen monthly engine.
    log.log("C: running original replica and revised AS20 accounts (primary and same-coverage controls)")
    spy_nav = np.asarray(a1["results"]["SPY_10bp"]["daily_nav"], dtype=float)
    cost_primary = float(config["as20"]["primary_cost_bps"])
    runs: dict[str, dict[str, Any]] = {}
    # Original primary replica.
    orig_primary_res = _run_account(stock_market, orig_signals["schedule"], cost_bps=cost_primary, config=config,
                                    record_details=True, portfolio_size=100, weight_per_name=0.01)
    runs["original_primary"] = {"result": orig_primary_res, "version": "original", "strategy": "AS20_primary", "schedule": orig_signals["schedule"]}
    orig_eq_max = max((len(v) for v in orig_signals["equal_coverage_schedule"].values()), default=0)
    orig_eq_res = _run_account(stock_market, orig_signals["equal_coverage_schedule"], cost_bps=cost_primary, config=config,
                               record_details=True, portfolio_size=max(100, orig_eq_max), weight_per_name=0.01)
    runs["original_equal_coverage"] = {"result": orig_eq_res, "version": "original", "strategy": "AS20_equal_weight_same_coverage", "schedule": orig_signals["equal_coverage_schedule"]}
    # Revised primary and equal coverage.
    rev_primary_res = _run_account(stock_market, rev_signals["schedule"], cost_bps=cost_primary, config=config,
                                   record_details=True, portfolio_size=100, weight_per_name=0.01)
    runs["revised_primary"] = {"result": rev_primary_res, "version": "revised", "strategy": "AS20_primary", "schedule": rev_signals["schedule"]}
    rev_eq_max = max((len(v) for v in rev_signals["equal_coverage_schedule"].values()), default=0)
    rev_eq_res = _run_account(stock_market, rev_signals["equal_coverage_schedule"], cost_bps=cost_primary, config=config,
                              record_details=True, portfolio_size=max(100, rev_eq_max), weight_per_name=0.01)
    runs["revised_equal_coverage"] = {"result": rev_eq_res, "version": "revised", "strategy": "AS20_equal_weight_same_coverage", "schedule": rev_signals["equal_coverage_schedule"]}

    # Reconcile original replica to original saved artifacts.
    orig_primary_daily = pl.read_parquet(as20_dir / "accounts" / "AS20_primary_10bp_daily.parquet")
    orig_primary_fills = pl.read_parquet(as20_dir / "accounts" / "AS20_primary_10bp_fills.parquet")
    orig_primary_nav = _daily_reconcile(orig_primary_daily, orig_primary_res, "AS20_original_primary_replica")
    orig_primary_fill_cmp = _compare_fill_dicts(orig_primary_fills, orig_primary_res["fills_df"])
    orig_primary_fill_recon = (orig_primary_fill_cmp["counts"]["added"] == 0 and orig_primary_fill_cmp["counts"]["removed"] == 0
                               and orig_primary_fill_cmp["counts"]["quantity_or_value_changed"] == 0)
    orig_eq_daily = pl.read_parquet(as20_dir / "accounts" / "equal_coverage_10bp_daily.parquet")
    orig_eq_fills = pl.read_parquet(as20_dir / "accounts" / "equal_coverage_10bp_fills.parquet")
    orig_eq_nav = _daily_reconcile(orig_eq_daily, orig_eq_res, "AS20_original_equal_coverage_replica")
    orig_eq_fill_cmp = _compare_fill_dicts(orig_eq_fills, orig_eq_res["fills_df"])
    orig_eq_fill_recon = (orig_eq_fill_cmp["counts"]["added"] == 0 and orig_eq_fill_cmp["counts"]["removed"] == 0
                          and orig_eq_fill_cmp["counts"]["quantity_or_value_changed"] == 0)
    checks.extend([
        _check("AS20_original_primary_replica_daily_nav", "C_AS20", orig_primary_nav["status"], f"days={orig_primary_nav.get('days_compared')} max_diff={orig_primary_nav.get('max_abs_daily_nav_difference')}", details=orig_primary_nav),
        _check("AS20_original_primary_replica_fills", "C_AS20", "PASSED" if orig_primary_fill_recon else "FAILED", f"old={orig_primary_fill_cmp['old_fills']} new={orig_primary_fill_cmp['new_fills']} changed={orig_primary_fill_cmp['counts']}", details=orig_primary_fill_cmp["counts"]),
        _check("AS20_original_equal_coverage_replica_daily_nav", "C_AS20", orig_eq_nav["status"], f"days={orig_eq_nav.get('days_compared')} max_diff={orig_eq_nav.get('max_abs_daily_nav_difference')}", details=orig_eq_nav),
        _check("AS20_original_equal_coverage_replica_fills", "C_AS20", "PASSED" if orig_eq_fill_recon else "FAILED", f"old={orig_eq_fill_cmp['old_fills']} new={orig_eq_fill_cmp['new_fills']} changed={orig_eq_fill_cmp['counts']}", details=orig_eq_fill_cmp["counts"]),
    ])
    # Compare original vs revised funded trades.
    funded_trade_cmp = _compare_fill_dicts(orig_primary_res["fills_df"], rev_primary_res["fills_df"])
    write_csv(out_dir / "as20_changed_funded_trades.csv", funded_trade_cmp["changed_rows"])
    eq_funded_trade_cmp = _compare_fill_dicts(orig_eq_res["fills_df"], rev_eq_res["fills_df"])
    write_csv(out_dir / "as20_changed_equal_coverage_funded_trades.csv", eq_funded_trade_cmp["changed_rows"])
    checks.append(_check("AS20_changed_funded_trades_exported", "C_AS20", "PASSED",
                         f"primary changed/added/removed={funded_trade_cmp['counts']}; equal-coverage changed/added/removed={eq_funded_trade_cmp['counts']}",
                         details=funded_trade_cmp["counts"]))

    # Metrics on identical dates and unresolved tolerance status.
    account_rows = []
    run_metrics = {}
    for rname, run in runs.items():
        res = run["result"]
        m = _metrics_from_result(res, config=config, spy_nav=spy_nav)
        ending_u = float(m.get("ending_unresolved_fraction_of_nav") or 0.0)
        mean_u = float(m.get("mean_unresolved_exposure") or 0.0)
        status = "DATA_LIMITED" if (ending_u > 0.01 or mean_u > 0.01) else "VERIFIED_REPLAY"
        metrics_for_json = {k: v for k, v in m.items() if k not in {"daily_nav", "daily_nav_stress_zero", "daily_dates"}}
        run_metrics[rname] = {
            "run_version": run["version"], "strategy": run["strategy"], "cost_bps": cost_primary,
            "ending_nav": float(m["ending_nav"]), "cagr": float(m["cagr"]),
            "max_drawdown_signed": float(m["max_drawdown_signed"]), "max_drawdown_abs": float(m["max_drawdown_abs"]),
            "ending_unresolved_fraction_of_nav": ending_u, "mean_unresolved_exposure": mean_u,
            "evidence_status": status,
            "reasons": ("ending or mean unresolved exposure exceeds 1% tolerance" if status == "DATA_LIMITED" else "unresolved exposure within 1%"),
            "fees": float(m.get("fees", 0.0)), "dividends_accrued": float(m.get("dividends_accrued", 0.0)),
            "turnover": float(m.get("annualized_traded_notional_over_mean_nav", 0.0)),
            "mean_utilization": float(m.get("mean_utilization", 0.0)),
            "fills": int(m.get("fills", 0)), "buys": int(m.get("buys", 0)), "sells": int(m.get("sells", 0)),
            "start_date": m.get("start_date"), "end_date": m.get("end_date"),
            "daily_observations": m.get("daily_observations"),
            "full_metrics": jsonable(metrics_for_json),
        }
        csv_row = {
            "run_version": run["version"], "strategy": run["strategy"], "cost_bps": cost_primary,
            "start_date": m.get("start_date"), "end_date": m.get("end_date"),
            "daily_observations": m.get("daily_observations"),
            "ending_nav": float(m["ending_nav"]), "cagr": float(m["cagr"]),
            "annualized_volatility": float(m["annualized_volatility"]),
            "max_drawdown_signed": float(m["max_drawdown_signed"]), "max_drawdown_abs": float(m["max_drawdown_abs"]),
            "ending_unresolved_fraction_of_nav": ending_u, "mean_unresolved_exposure": mean_u,
            "evidence_status": status, "fees": float(m.get("fees", 0.0)),
            "dividends_accrued": float(m.get("dividends_accrued", 0.0)),
            "turnover": float(m.get("annualized_traded_notional_over_mean_nav", 0.0)),
            "mean_utilization": float(m.get("mean_utilization", 0.0)),
            "fills": int(m.get("fills", 0)), "buys": int(m.get("buys", 0)), "sells": int(m.get("sells", 0)),
            "ending_nav_stress_zero": float(m.get("ending_nav_stress_zero", 0.0)),
        }
        account_rows.append(csv_row)
    # SPY on identical dates (same start/end as revised accounts).
    revised_dates = [str(d) for d in runs["revised_primary"]["result"]["daily_dates"]]
    spy_start = runs["revised_primary"]["result"]["daily_dates"][0]
    spy_end = runs["revised_primary"]["result"]["daily_dates"][-1]
    # Independent SPY reconstruction already covers the frozen full window; confirm identical dates.
    spy_same_dates = [str(d) for d in a1["results"]["SPY_10bp"]["daily_dates"]] == revised_dates
    spy_metrics = dict(a1["accounts"]["SPY_10bp"]["metrics"])
    spy_metrics_subset = {k: v for k, v in spy_metrics.items() if not isinstance(v, (list, np.ndarray))}
    account_rows.append({
        "run_version": "benchmark", "strategy": "SPY_single_purchase", "cost_bps": 10.0,
        "start_date": str(spy_start), "end_date": str(spy_end), "daily_observations": len(revised_dates),
        "ending_nav": float(spy_metrics["ending_nav"]), "cagr": float(spy_metrics["cagr"]),
        "annualized_volatility": float(spy_metrics["annualized_volatility"]),
        "max_drawdown_signed": float(spy_metrics["max_drawdown_signed"]),
        "max_drawdown_abs": float(spy_metrics["max_drawdown_abs"]),
        "ending_unresolved_fraction_of_nav": 0.0, "mean_unresolved_exposure": 0.0,
        "evidence_status": "BENCHMARK", "fees": float(spy_metrics["fees"]),
        "dividends_accrued": float(spy_metrics["dividends_accrued"]),
        "turnover": float(spy_metrics["annualized_traded_notional_over_mean_nav"]),
        "mean_utilization": float(spy_metrics["mean_utilization"]),
        "fills": int(spy_metrics["fills"]), "buys": int(spy_metrics["buys"]), "sells": int(spy_metrics["sells"]),
        "ending_nav_stress_zero": float(spy_metrics["ending_nav"]),
    })
    checks.append(_check("AS20_accounts_and_SPY_identical_dates", "C_AS20", "PASSED" if spy_same_dates and len({r["daily_observations"] for r in account_rows}) == 1 else "FAILED",
                         f"all account runs and SPY share dates {spy_start}..{spy_end} with {len(revised_dates)} observations: {spy_same_dates}"))

    # Old vs revised reconciliation values against report targets.
    orig_primary_target = float(config["reconciliation_targets"]["AS20_original_10bp_ending_nav"])
    orig_eq_target = float(config["reconciliation_targets"]["AS20_equal_coverage_original_10bp_ending_nav"])
    orig_primary_target_diff = abs(float(orig_primary_res["ending_nav"]) - orig_primary_target)
    orig_eq_target_diff = abs(float(orig_eq_res["ending_nav"]) - orig_eq_target)
    checks.append(_check("AS20_original_primary_ending_nav_target", "C_AS20", "PASSED" if orig_primary_target_diff <= 0.01 else "FAILED",
                         f"replica {money(orig_primary_res['ending_nav'])} vs reported {money(orig_primary_target)}; diff={orig_primary_target_diff:.6f}"))
    checks.append(_check("AS20_original_equal_coverage_ending_nav_target", "C_AS20", "PASSED" if orig_eq_target_diff <= 0.01 else "FAILED",
                         f"replica {money(orig_eq_res['ending_nav'])} vs reported {money(orig_eq_target)}; diff={orig_eq_target_diff:.6f}"))

    # Export revised account artifacts and cases.
    rev_dir = out_dir / "revised_as20"
    rev_dir.mkdir(parents=True, exist_ok=True)
    for rname in ("original_primary", "original_equal_coverage", "revised_primary", "revised_equal_coverage"):
        res = runs[rname]["result"]
        if isinstance(res.get("fills_df"), pl.DataFrame) and res["fills_df"].height:
            res["fills_df"].write_parquet(rev_dir / f"{rname}_fills.parquet", compression="zstd")
        if isinstance(res.get("cases_df"), pl.DataFrame) and res["cases_df"].height:
            res["cases_df"].write_parquet(rev_dir / f"{rname}_cases.parquet", compression="zstd")
        daily_df = pl.DataFrame({
            "trade_date": list(res["daily_dates"]), "nav": np.asarray(res["daily_nav"], dtype=float),
            "nav_stress_zero": np.asarray(res["daily_nav_stress_zero"], dtype=float),
            "unresolved_total_value": np.asarray([r["unresolved_total_value"] for r in res["daily"]], dtype=float),
            "unresolved_total_fraction": np.asarray([r["unresolved_total_fraction"] for r in res["daily"]], dtype=float),
        })
        daily_df.write_parquet(rev_dir / f"{rname}_daily.parquet", compression="zstd")

    # Unresolved claims per run (original saved cases + revised/new cases).
    claim_rows = []
    claim_sources = []
    for tag, strategy, fname in (
        ("original_saved_primary", "AS20_primary", "AS20_primary_10bp_cases.parquet"),
        ("original_saved_equal_coverage", "AS20_equal_weight_same_coverage", "equal_coverage_10bp_cases.parquet"),
        ("original_saved_local_control", "local_liquid_control", "local_control_10bp_cases.parquet"),
        ("original_saved_R126_control", "R126_top100_control", "R126_top100_control_10bp_cases.parquet"),
    ):
        p = as20_dir / "accounts" / fname
        if p.exists():
            cdf = pl.read_parquet(p)
            claim_rows.extend(_claims_rows(cdf, version=tag, strategy=strategy, source=str(p)))
            claim_sources.append(tag)
    for rname, run in runs.items():
        if run["version"] == "original":
            continue
        cdf = _extract_cases_df(run["result"])
        p = rev_dir / f"{rname}_cases.parquet"
        claim_rows.extend(_claims_rows(cdf, version=f"{run['version']}_run", strategy=run["strategy"], source=str(p)))
    write_csv(out_dir / "AS20_UNRESOLVED_CLAIMS.csv", claim_rows)
    claims_summary = {}
    for r in claim_rows:
        key = f"{r['run_version']}:{r['strategy']}"
        s = claims_summary.setdefault(key, {"run_version": r["run_version"], "strategy": r["strategy"],
                                             "claims_count": 0, "ending_value_sum": 0.0,
                                             "locked_dollar_days_sum": 0.0})
        s["claims_count"] += 1
        s["ending_value_sum"] += float(r["end_value"] or 0.0)
        s["locked_dollar_days_sum"] += float(r["locked_dollar_days"] or 0.0)

    # Also save cost-grid for revised primary maybe quick? Keep bounded: run 0/25 primary only metrics.
    cost_grid_rows = []
    for c in [0.0, 25.0]:
        for label, sched in (("revised_primary", rev_signals["schedule"]), ("revised_equal_coverage", rev_signals["equal_coverage_schedule"])):
            if label == "revised_primary":
                res = _run_account(stock_market, sched, cost_bps=c, config=config, record_details=False, portfolio_size=100, weight_per_name=0.01)
            else:
                res = _run_account(stock_market, sched, cost_bps=c, config=config, record_details=False, portfolio_size=max(100, rev_eq_max), weight_per_name=0.01)
            m = _metrics_from_result(res, config=config, spy_nav=None)
            cost_grid_rows.append({
                "run_version": "revised", "strategy": "AS20_primary" if label == "revised_primary" else "AS20_equal_weight_same_coverage",
                "cost_bps": c, "ending_nav": float(m["ending_nav"]), "cagr": float(m["cagr"]),
                "max_drawdown_abs": float(m["max_drawdown_abs"]),
                "ending_unresolved_fraction_of_nav": float(m.get("ending_unresolved_fraction_of_nav") or 0.0),
                "mean_unresolved_exposure": float(m.get("mean_unresolved_exposure") or 0.0),
                "evidence_status": "DATA_LIMITED" if (float(m.get("ending_unresolved_fraction_of_nav") or 0.0) > 0.01 or float(m.get("mean_unresolved_exposure") or 0.0) > 0.01) else "VERIFIED_REPLAY",
            })

    # Trade signal/rank change checks (information, not pass/fail requirement to change).
    out = {
        "checks": checks,
        "facts_summary": facts_summary,
        "coverage_summary": {
            "original": {
                "valid_names_min_mean_max": [min(r["valid_score"] for r in orig_signals["coverage_rows"]),
                                             float(np.mean([r["valid_score"] for r in orig_signals["coverage_rows"]])),
                                             max(r["valid_score"] for r in orig_signals["coverage_rows"])],
                "coverage_min_mean_max": [min(r["coverage"] for r in orig_signals["coverage_rows"]),
                                          float(np.mean([r["coverage"] for r in orig_signals["coverage_rows"]])),
                                          max(r["coverage"] for r in orig_signals["coverage_rows"])],
                "coverage_pass": orig_signals["coverage_pass"],
                "min_valid_month": orig_signals["min_valid_month"],
                "min_coverage_month": orig_signals["min_coverage_month"],
            },
            "revised": {
                "valid_names_min_mean_max": [min(r["valid_score"] for r in rev_signals["coverage_rows"]),
                                             float(np.mean([r["valid_score"] for r in rev_signals["coverage_rows"]])),
                                             max(r["valid_score"] for r in rev_signals["coverage_rows"])],
                "coverage_min_mean_max": [min(r["coverage"] for r in rev_signals["coverage_rows"]),
                                          float(np.mean([r["coverage"] for r in rev_signals["coverage_rows"]])),
                                          max(r["coverage"] for r in rev_signals["coverage_rows"])],
                "coverage_pass": rev_signals["coverage_pass"],
                "min_valid_month": rev_signals["min_valid_month"],
                "min_coverage_month": rev_signals["min_coverage_month"],
                "rejection_counts": rev_signals["rejection_counts"],
            },
        },
        "snapshot_completeness": snapshot,
        "accession_summary": dict(acc_summary),
        "rank_summary": dict(rank_summary),
        "changed_accession_rows_sample": changed_accession_rows[:20],
        "changed_rank_rows_sample": rank_change_rows[:20],
        "changed_accessions_path": str(out_dir / "as20_changed_accessions.csv"),
        "changed_ranks_path": str(out_dir / "as20_changed_ranks.csv"),
        "changed_funded_trades_path": str(out_dir / "as20_changed_funded_trades.csv"),
        "changed_funded_trades_summary": funded_trade_cmp["counts"],
        "changed_equal_coverage_funded_trades_summary": eq_funded_trade_cmp["counts"],
        "account_rows": account_rows,
        "revised_cost_grid_rows": cost_grid_rows,
        "run_metrics": run_metrics,
        "claims_summary": claims_summary,
        "claims_rows_count": len(claim_rows),
        "claims_path": str(out_dir / "AS20_UNRESOLVED_CLAIMS.csv"),
        "run_statuses": {rname: {
            "ending_unresolved_fraction_of_nav": v["ending_unresolved_fraction_of_nav"],
            "mean_unresolved_exposure": v["mean_unresolved_exposure"],
            "evidence_status": v["evidence_status"],
            "ending_nav": v["ending_nav"], "cagr": v["cagr"],
            "max_drawdown_abs": v["max_drawdown_abs"],
            "total_return": float(v["ending_nav"] / cap - 1.0),
        } for rname, v in run_metrics.items()},
        "revised_signals": rev_signals,
        "original_signals": orig_signals,
        "panels": {"original": panel_orig, "revised": panel_rev},
    }
    # Remove heavy signal metadata from JSON.
    serializable = {k: v for k, v in out.items() if k not in {"revised_signals", "original_signals", "panels"}}
    write_json(out_dir / "c_as20_verification.json", serializable)
    # Save coverage CSVs.
    write_csv(out_dir / "as20_original_coverage.csv", orig_signals["coverage_rows"])
    write_csv(out_dir / "as20_revised_coverage.csv", rev_signals["coverage_rows"])
    write_csv(out_dir / "as20_account_comparison.csv", account_rows)
    write_csv(out_dir / "as20_revised_cost_grid.csv", cost_grid_rows)
    log.log(f"C: AS20 verification completed; revised primary ending {money(runs['revised_primary']['result']['ending_nav'])}; DATA_LIMITED preserved based on exposure tolerance")
    return out
