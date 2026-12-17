"""AS05R compact decision report writer."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping


def _pct(v: float | None, digits: int = 2) -> str:
    if v is None:
        return "n/a"
    return f"{100.0 * float(v):.{digits}f}%"


def _pp(v: float | None, digits: int = 2) -> str:
    if v is None:
        return "n/a"
    return f"{float(v):+.{digits}f} pp"


def _money(v: float | None) -> str:
    if v is None:
        return "n/a"
    return f"${float(v):,.2f}"


def _num(v: float | None, digits: int = 2) -> str:
    if v is None:
        return "n/a"
    return f"{float(v):.{digits}f}"


def _row_metrics(row: Mapping[str, Any]) -> dict[str, Any]:
    return row.get("metrics_at_10bp") if "metrics_at_10bp" in row else row.get("metrics", row)


def build_report(summary: Mapping[str, Any], config: Mapping[str, Any], path: Path) -> str:
    decision = summary["decision"]
    attribution = summary.get("attribution") or {}
    inventory = summary.get("inventory") or {}
    decisions = summary.get("decisions") or {}
    validation = summary.get("validation") or {}
    lines: list[str] = []
    lines.append("# AlphaSearch05R: Settlement and Identity Reconciliation")
    lines.append("")
    lines.append(f"Verdict: **{decision}**  ")
    lines.append(f"Generated: {summary.get('generated_at')} · Run `{summary.get('run_id')}` · Period 2021-01-04 to 2026-12-14")
    lines.append("")
    lines.append("## Verdict first")
    lines.append("")
    reason = str(summary.get("reason", ""))
    lines.append(reason[:1].upper() + reason[1:] if reason else "")
    lines.append("")
    if decision == "DATA_LIMITED":
        lines.append("The corrected engine, causal tests and independent reconciliation passed, but unverified terminal claims remain outside the 1% audit tolerances. No live use or nomination is authorized.")
    elif decision == "AUDIT_FAILED":
        lines.append("A reconciliation or audit check failed; economic interpretation was stopped as required by the plan.")
    elif decision == "ARCHIVE_CONFIRMED":
        lines.append("Residual uncertainty is within the frozen audit tolerances and the Stage A decisions agree; the AS05 archive result is confirmed for the corrected implementation. No live use is authorized.")
    elif decision == "READY_FOR_STAGE_B":
        lines.append("Residual uncertainty is within the frozen audit tolerances and Stage A passes under the corrected implementation; the next decision would be the original Stage B, not live use.")
    else:
        lines.append("The corrected implementation did not produce a clean Stage A classification; no live use is authorized.")
    lines.append("")
    lines.append("## Before/after economics at 10 bp (continuous account)")
    lines.append("")
    lines.append("| Row | Selection / valuation | Ending NAV | CAGR | Max DD | Tradable exposure | Idle cash | Locked exposure | Avg positions | Mean annual turnover | Costs | Missing entries | Skipped fills | Unresolved ending | Unresolved claims | Unresolved % NAV |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    row_defs = [
        ("1", "Frozen AS05 carry", attribution.get("row1_frozen")),
        ("2", "Corrected valuation/bookkeeping, original selections", attribution.get("row2_corrected_bookkeeping")),
        ("3", "Verified continuity/settlement, original selections mapped", attribution.get("row3_continuity_settlement")),
        ("4", "Corrected primary (rebuilt eligibility/ranks)", attribution.get("row4_corrected_primary")),
    ]
    row_metrics_list = []
    for rid, label, row in row_defs:
        m = _row_metrics(row or {})
        row_metrics_list.append((rid, label, m))
        unres_pct = m.get("unresolved_ending_fraction_of_nav")
        if unres_pct is None and m.get("ending_unresolved_value") and m.get("ending_nav"):
            unres_pct = float(m["ending_unresolved_value"]) / float(m["ending_nav"])
        lines.append(
            f"| {rid} | {label} | {_money(m.get('ending_nav'))} | {_pct(m.get('cagr'))} | {_pct(m.get('max_drawdown_signed'))} | "
            f"{_pct(m.get('mean_tradable_exposure'))} | {_pct(m.get('mean_idle_cash_fraction'))} | {_pct(m.get('mean_locked_exposure'))} | "
            f"{_num(m.get('mean_positions'), 1)} | {_num(m.get('mean_annual_turnover'), 3)} | {_money(m.get('costs_dollars'))} | "
            f"{int(m.get('missing_trades', 0))} | {int(m.get('skipped_fills', 0))} | {_money(m.get('ending_unresolved_value'))} | "
            f"{_money(m.get('ending_unresolved_claims'))} | {_pct(unres_pct)} |"
        )
    lines.append("")
    lines.append("Unresolved ending is suspended equities plus unresolved terminal claims; unresolved claims excludes still-suspended temporary gaps. Row 1 uses the frozen AS05 unresolved claim series. Missing entries and skipped fills both count unfilled target allocations because of missing opens or insufficient cash.")
    lines.append("### Stepwise changes")
    lines.append("")
    lines.append("| Step | Δ NAV | Δ CAGR | Δ Max DD | Δ Tradable exp. | Δ Idle cash | Δ Locked exp. | Δ Avg positions | Δ Turnover | Δ Costs | Δ Missing + skipped |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for (prev_id, _, prev), (cur_id, _, cur) in zip(row_metrics_list, row_metrics_list[1:]):
        def delta(key: str, scale: float = 1.0):
            if prev.get(key) is None or cur.get(key) is None:
                return "n/a"
            return (float(cur[key]) - float(prev[key])) * float(scale)
        lines.append(
            f"| {prev_id} → {cur_id} | {_money(delta('ending_nav'))} | {_pp(delta('cagr', 100))} | {_pp(delta('max_drawdown_signed', 100))} | "
            f"{_pp(delta('mean_tradable_exposure', 100))} | {_pp(delta('mean_idle_cash_fraction', 100))} | {_pp(delta('mean_locked_exposure', 100))} | "
            f"{_num(delta('mean_positions'), 1)} | {_num(delta('mean_annual_turnover'), 3)} | {_money(delta('costs_dollars'))} | "
            f"{int((cur.get('missing_trades', 0) + cur.get('skipped_fills', 0)) - (prev.get('missing_trades', 0) + prev.get('skipped_fills', 0)))} |"
        )
    lines.append("")
    r4 = attribution.get("row4_corrected_primary") or {}
    lines.append("### Corrected primary costs and fixed-order zero-value sensitivity")
    lines.append("")
    lines.append("| Cost | Carry ending NAV | Carry CAGR | Carry max DD | Fixed-order stress ending NAV | Stress CAGR | Stress max DD | Carry class | Stress class |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|---|")
    for label, display in (("0bp", "0 bp"), ("5bp_bridge", "5 bp"), ("10bp", "10 bp"), ("25bp", "25 bp")):
        m = (r4.get("metrics_by_cost") or {}).get(label) or {}
        s = (r4.get("stress_metrics_by_cost") or {}).get(label) or {}
        c_cls = r4.get("classification", {}).get("classification") if label == "10bp" else ""
        s_cls = r4.get("stress_classification", {}).get("classification") if label == "10bp" else ""
        lines.append(
            f"| {display} | {_money(m.get('ending_nav'))} | {_pct(m.get('cagr'))} | {_pct(m.get('max_drawdown_signed'))} | "
            f"{_money(s.get('ending_nav'))} | {_pct(s.get('cagr'))} | {_pct(s.get('max_drawdown_signed'))} | {c_cls or '—'} | {s_cls or '—'} |"
        )
    lines.append("")
    lines.append("The fixed-order zero-value sensitivity applies a haircut to the same recorded holdings at each missing close, restores observed value on resumption, and never transfers the haircut to cash, receivables or order sizing. It replaces the old dynamic zero run, which is reported only as a frozen comparison.")
    lines.append("")
    lines.append("### 2024 slice at 5 bp and January 2024 fresh start")
    lines.append("")
    slices = attribution.get("slices_2024") or {}
    fresh = attribution.get("fresh_start_2024") or {}
    lines.append("| Account | 2024 return | SPY 2024 return | 2024 max DD (strategy / SPY) |")
    lines.append("|---|---:|---:|---|")
    s5 = slices.get("5bp_bridge") or {}
    for key, label in (("row1_frozen", "Frozen AS05 continuous"), ("row4_corrected_primary", "Corrected primary continuous")):
        sl = s5.get(key) or {}
        lines.append(f"| {label} | {_pct(sl.get('strategy_return'))} | {_pct(sl.get('spy_return'))} | {_pct(sl.get('strategy_max_drawdown'))} / {_pct(sl.get('spy_max_drawdown'))} |")
    fp = fresh.get("corrected_primary_5bp") or {}
    fs = fresh.get("spy_5bp") or {}
    lines.append(f"| Corrected primary fresh start Jan 2024 (Dec 2023 signal) | {_pct(fp.get('total_return'))} | {_pct(fs.get('total_return'))} | {_pct(fp.get('max_drawdown_signed'))} / {_pct(fs.get('max_drawdown_signed'))} |")
    for key, label in (("row2_corrected_bookkeeping_5bp", "Row 2 fresh start Jan 2024"), ("row3_continuity_settlement_5bp", "Row 3 fresh start Jan 2024")):
        fr = fresh.get(key) or {}
        lines.append(f"| {label} | {_pct(fr.get('total_return'))} | {_pct(fs.get('total_return'))} | {_pct(fr.get('max_drawdown_signed'))} / {_pct(fs.get('max_drawdown_signed'))} |")
    if fp and s5.get("row4_corrected_primary"):
        cont = s5["row4_corrected_primary"].get("strategy_return")
        inherited = (float(cont) - float(fp.get("total_return", 0.0))) if cont is not None else None
        lines.append("")
        lines.append(f"Inherited-portfolio effect on the 2024 comparison: continuous corrected primary {_pct(cont)} vs fresh start {_pct(fp.get('total_return'))}; difference {_pp(None if inherited is None else inherited * 100.0)}.")
    lines.append("")
    diag = attribution.get("diagnostics") or {}
    lines.append("### Diagnostics only (never executable or bounds)")
    lines.append("")
    lines.append("| Diagnostic | Ending NAV | CAGR | Max DD | Unresolved ending | Synthetic cash | Classification |")
    lines.append("|---|---:|---:|---:|---:|---:|---|")
    carry_m = _row_metrics(r4)
    lines.append(f"| Corrected primary carry | {_money(carry_m.get('ending_nav'))} | {_pct(carry_m.get('cagr'))} | {_pct(carry_m.get('max_drawdown_signed'))} | {_money(carry_m.get('ending_unresolved_value'))} | $0.00 | {r4.get('classification', {}).get('classification')} |")
    for mode, label in (("isolate_after_20", "After 20 missing closes: isolate claim outside slot count, cash unavailable"), ("hypothetical_settlement_after_20", "After 20 missing closes: hypothetical 100% settlement at split-adjusted last mark")):
        d = (diag.get(mode) or {}).get("metrics") or {}
        lines.append(f"| {label} | {_money(d.get('ending_nav'))} | {_pct(d.get('cagr'))} | {_pct(d.get('max_drawdown_signed'))} | {_money(d.get('ending_unresolved_value'))} | {_money(d.get('synthetic_cash_credited'))} | {(diag.get(mode) or {}).get('classification', {}).get('classification')} |")
    lines.append("")
    lines.append("## Cause table and residual uncertainty")
    lines.append("")
    causes = inventory.get("causes") or []
    lines.append("| Cause | Cases | Ending cases | Frozen ending claims | Unresolved frozen ending | Ending economic value | Locked dollar-days | Stale days | Reserved slot-days |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for c in causes:
        lines.append(
            f"| {c.get('event_class')} | {c.get('cases')} | {c.get('ending_cases')} | {c.get('ending_claim_frozen_cases')} | "
            f"{c.get('unresolved_ending_claim_frozen_cases', 0)} ({_money(c.get('unresolved_ending_claim_frozen_economic_value'))}) | "
            f"{_money(c.get('ending_economic_value'))} | {_money(c.get('locked_dollar_days'))} | {c.get('stale_days')} | {c.get('reserved_slot_days')} |"
        )
    lines.append("")
    lines.append(
        f"- Frozen AS05 interruptions: {inventory.get('frozen_case_count')} unique cases across {inventory.get('frozen_unique_assets')} assets "
        f"({inventory.get('frozen_ending_count')} ending claims on {inventory.get('frozen_ending_unique_assets')} assets; "
        f"{inventory.get('frozen_resumed_case_count')} resumed cases). Stale-mark log observations reconciled: {inventory.get('frozen_stale_log_rows')} "
        f"(unique asset-sessions {inventory.get('frozen_stale_unique')}); daily missing-close held days {inventory.get('frozen_missing_close_days')}; "
        f"missing-open held days {inventory.get('frozen_missing_open_days')}; reserved slot-days {inventory.get('frozen_total_reserved_slot_days')}; "
        f"locked dollar-days/value-days {_money(inventory.get('frozen_total_locked_dollar_days'))}; longest age {inventory.get('frozen_longest_age_sessions')} sessions; "
        f"cases with a first missed exit {inventory.get('frozen_cases_with_first_missed_exit')}; excluded replacement target occurrences "
        f"{inventory.get('frozen_excluded_replacement_targets')}."
    )
    lines.append(
        f"- Combined unique cases across frozen and corrected paths: {inventory.get('combined_case_count')} across {inventory.get('unique_assets')} assets; "
        f"additional corrected-path cases: {inventory.get('additional_corrected_case_count')}; combined stale days {inventory.get('total_stale_days')}; "
        f"reserved slot-days {inventory.get('total_reserved_slot_days')}; locked dollar-days/value-days {_money(inventory.get('total_locked_dollar_days'))}; "
        f"longest age {inventory.get('longest_age_sessions')} sessions; cases with first missed exit {inventory.get('cases_with_first_missed_exit')}; "
        f"cases with excluded replacement targets {inventory.get('cases_with_excluded_replacements')}; cases with raw bars present on missing dates "
        f"{inventory.get('cases_with_raw_bars_on_missing_dates')}; cases with raw rows after end {inventory.get('cases_with_raw_rows_after_end')}."
    )
    lines.append(f"- Unresolved ending mark: {_money(decisions.get('ending_unresolved_value'))} / NAV {_pct(decisions.get('ending_unresolved_fraction_of_nav'))} (claims-only fraction {_pct(decisions.get('ending_unresolved_claims_fraction_of_nav'))}); mean unresolved exposure {_pct(decisions.get('mean_unresolved_exposure'))}. Frozen audit tolerances: 1% ending and 1% mean unresolved exposure.")
    lines.append(f"- Stage A classifications: corrected carry **{decisions.get('carry_classification')}**, fixed-order stress **{decisions.get('stress_classification')}**, isolate diagnostic **{decisions.get('diagnostic_isolate_classification')}**, settlement diagnostic **{decisions.get('diagnostic_settlement_classification')}**.")
    lines.append(f"- Reconciliation passed: {'yes' if decisions.get('reconciliation_passed') else 'NO'}; unverified terminal claims remain: {decisions.get('unverified_terminal_claims_remain')}.")
    lines.append(f"- Ending classification of corrected primary: cash {_money(carry_m.get('ending_cash'))}; receivables {_money(carry_m.get('ending_receivables'))}; tradable equities {_money(carry_m.get('ending_tradable_equities'))}; suspended equities {_money(carry_m.get('ending_suspended_equities'))}; unresolved claims {_money(carry_m.get('ending_unresolved_claims'))}; sum equals ending NAV {_money(carry_m.get('ending_nav'))}.")
    lines.append(f"- Split stale-mark reciprocal adjustments in corrected primary: {int(carry_m.get('split_stale_mark_adjustments', 0))} held-position events coincided with missing closes (the fixture separately verifies reciprocal share/mark adjustment); daily tradability is classified separately from reserved slots (mean reserved slots {_num(carry_m.get('mean_reserved_slots'), 2)}). Verified settlement events applied in corrected primary: {int(carry_m.get('settlement_events_applied', 0))} (stock conversions {int(carry_m.get('stock_conversions', 0))}; documented extinguishments {int(carry_m.get('extinguishments', 0))}). Local reference/action tables contain no documented merger/delisting consideration terms, so unresolved terminal claims remain at the split-adjusted last valid mark and never infer consideration from the last quote.")
    miss = decisions.get("smallest_missing_evidence") or {}
    if miss:
        lines.append(f"- Smallest missing source/event set by affected dollar-days: {miss.get('description')}. Top corrected-primary unresolved ending cases: {miss.get('top_cases')}.")
    if decisions.get("why_limited"):
        lines.append(f"- Why limited: {'; '.join(decisions.get('why_limited'))}.")
    lines.append("")
    lines.append("## Validation and audit")
    lines.append("")
    af = summary.get("audit_fixtures") or {}
    lines.append(f"- Supplied `audit_fixtures`: original signature {af.get('original_signature')}; corrected signature {af.get('corrected_signature')}; passed: {af.get('passed')}.")
    rec = summary.get("reconciliation") or {}
    lines.append(f"- Frozen AS05 reconciliation to report within ${rec.get('tolerance_usd')}: passed **{rec.get('passed')}**; carry/spy/zero/zero-spy ending NAVs {_money(rec.get('carry_primary_10bp'))} / {_money(rec.get('carry_spy_10bp'))} / {_money(rec.get('zero_primary_10bp'))} / {_money(rec.get('zero_spy_10bp'))}; ending claims {rec.get('ending_claim_count')} summing {_money(rec.get('ending_claim_carry_value'))}; stale-mark log rows {rec.get('stale_mark_log_rows')} (unique {rec.get('stale_mark_unique_asset_sessions')}).")
    ident = summary.get("corrected_identity") or {}
    lines.append(f"- Corrected identity build: {ident.get('segments')} dated segments → {ident.get('econ_assets')} economic assets; verified continuity links {ident.get('continuity_links')}; rejected links {ident.get('rejected_links_total')} by reason {ident.get('rejected_link_reasons')}; ambiguous split tickers {ident.get('split_ambiguous_tickers')}; original-asset mapping duplicates {ident.get('mapping_duplicates')} / unmapped orders {ident.get('mapping_unmapped')}; date-aware identity mappings {ident.get('mapping_date_aware_remaps', 0)} (same-ticker reuse or identity splits mapped by signal date; any remaining skipped row-3 entries are original selections whose old identity had ended before entry or frozen missing-open names).")
    elig = ident.get("eligibility_253_session_correction") or {}
    if elig and "error" not in elig:
        lines.append(f"- 253-session eligibility comparison on {elig.get('signal_dates_compared')} signal dates: frozen mean {_num(elig.get('frozen_mean_eligible'), 1)} vs corrected {_num(elig.get('corrected_mean_eligible'), 1)}; common name-dates {elig.get('common_name_dates')}, added {elig.get('added_name_dates')}, removed {elig.get('removed_name_dates')} (unique economic assets added {elig.get('added_unique_economic_assets')}, removed {elig.get('removed_unique_economic_assets')}).")
    spyrec = attribution.get("spy_reconciliation") or {}
    lines.append(f"- SPY unchanged reconciliation (max abs daily NAV difference by cost): { {k: round(float(v.get('max_abs_difference') or 0.0), 8) for k, v in spyrec.items()} }; all within $0.01: {all(bool(v.get('passed')) for v in spyrec.values())}.")
    ledger = validation.get("corrected_ledger_replay") or {}
    lines.append(f"- Independent corrected ledger replay to $0.01: {ledger}.")
    tests = validation.get("pytest_fixtures") or {}
    lines.append(f"- AS05R fixture tests: return code {tests.get('returncode')}; summary {tests.get('summary')}.")
    lines.append(f"- Daily five-way reconciliation (cash + receivables + tradable equities + suspended equities + unresolved claims = NAV): failed {decisions.get('failed_reconciliations')} of {decisions.get('daily_reconciliations')} days in corrected primary.")
    lines.append("")
    lines.append("## Reproducibility")
    lines.append("")
    lines.append("One resumable offline command from the project root (all large outputs through the `output/` symlink to NAS):")
    lines.append("")
    lines.append("```bash")
    lines.append(summary.get("command", ".venv/bin/python -m experiments.as05r.runner --config config/as05r_settlement_v1.json --run-id <run_id>"))
    lines.append("```")
    lines.append("")
    lines.append(f"- Run directory: `{summary.get('run_dir')}`")
    lines.append(f"- Compact case CSV: `{summary.get('cases_csv_path')}`")
    if summary.get("decisions_json_path"):
        lines.append(f"- Machine-readable decisions: `{summary.get('decisions_json_path')}`")
    if summary.get("checksums_json_path"):
        lines.append(f"- Machine-readable checksums: `{summary.get('checksums_json_path')}`; full artifact manifest: `{Path(str(summary.get('run_dir'))) / 'artifacts_manifest.json'}`")
    lines.append(f"- Config hash: `{(summary.get('manifest') or {}).get('config_hash')}`")
    lines.append(f"- Input manifest hash: `{(summary.get('manifest') or {}).get('manifest_hash')}`")
    lines.append(f"- Implementation hash: `{(summary.get('manifest') or {}).get('implementation_hash')}`")
    timing = summary.get("timing") or {}
    lines.append(f"- Observed wall time: {_num(timing.get('wall_seconds'), 2)} s; peak memory: {_num(timing.get('peak_rss_mb'), 1)} MB")
    lines.append("")
    lines.append("Preserve the frozen manifest, full ledgers, validation records and case CSV. No live changes, optimization, or external service calls are authorized.")
    lines.append("")
    text = "\n".join(lines)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return text
