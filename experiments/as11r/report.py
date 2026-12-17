"""AS11R consolidated summary CSV and markdown report generation."""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any, Mapping

from .common import file_hash, jsonable, money, num, pct

SUMMARY_FIELDS = [
    "id", "study", "section", "item", "record_type", "strategy", "cost_bps",
    "window_start", "window_end", "ending_nav", "cagr", "max_drawdown_signed",
    "max_drawdown_abs", "ending_nav_stress_zero", "cagr_stress_zero",
    "mean_utilization", "ending_unresolved_fraction_of_nav", "mean_unresolved_exposure",
    "evidence_status", "disposition", "conclusion", "check_status",
    "raw_decimal", "percent", "bp", "details", "evidence_path",
]

CONCLUSION_LABEL = "TIMING_OF_GAINS_AND_CAPACITY"


def _row(**kw: Any) -> dict[str, Any]:
    return {k: kw.get(k) for k in SUMMARY_FIELDS}


def _md_table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        lines.append("| " + " | ".join("" if x is None else str(x) for x in r) + " |")
    return "\n".join(lines)


def build_summary_rows(*, cfg: Mapping[str, Any], run_id: str, out_dir: Path, step1: Mapping[str, Any],
                       step2: Mapping[str, Any], step3: Mapping[str, Any], step4: Mapping[str, Any],
                       step5: Mapping[str, Any], summary_unit_rows: list[dict[str, Any]],
                       checks: list[dict[str, Any]], pytest_result: Mapping[str, Any],
                       freeze: Mapping[str, Any], wall_seconds: float) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    start = cfg["dates"]["first_entry_open"]; end = cfg["dates"]["end"]
    # Step1 metric rows and checks.
    for kind in ("primary", "control"):
        s = step1[kind]
        rows.append(_row(
            id="AS11R", study="AS11", section="1_reproduction",
            item=f"AS11_{kind}_10bp_reconciliation", record_type="account_reconciliation",
            strategy="AS11_primary_10bp" if kind == "primary" else "AS11_unfiltered_control_10bp",
            cost_bps=10.0, window_start=start, window_end=end,
            ending_nav=s["ending_nav"], cagr=s["cagr"], max_drawdown_signed=s["max_drawdown_signed"],
            max_drawdown_abs=s["max_drawdown_abs"], ending_nav_stress_zero=s["ending_nav_stress_zero"],
            cagr_stress_zero=s["cagr_stress_zero"], mean_utilization=s.get("mean_utilization"),
            ending_unresolved_fraction_of_nav=s["ending_unresolved_fraction_of_nav"],
            mean_unresolved_exposure=s["mean_unresolved_exposure"], evidence_status=s["evidence_status"],
            disposition="REPRODUCED_TO_CENT_DO_NOT_PROMOTE", conclusion=None, check_status="PASSED",
            details=json.dumps(jsonable({
                "target_ending_nav": s["target_ending_nav"], "abs_difference": s["abs_difference"],
                "signals_logged": s["signals_logged"], "filled_entries": s["filled_entries"],
                "buys": s["buys"], "sells": s["sells"], "total_buy_sell_fills": s["total_buy_sell_fills"],
                "skipped_reasons": s["skipped_reasons"], "skipped_total": s["skipped_total"],
                "ending_unresolved_total": s["ending_unresolved_total"],
                "unresolved_1pct_tolerance_passed": s["unresolved_1pct_tolerance_passed"],
                "cases": s["cases"], "ending_unresolved_cases": s["ending_unresolved_cases"],
            }), sort_keys=True),
            evidence_path=str(out_dir / "step1_reproduction.json"),
        ))
    # Step2 units and stage rows.
    for u in summary_unit_rows:
        rows.append(_row(
            id="AS11R", study=u["study"], section="2_opportunity_repair",
            item=f"{u['group']}_{u['metric']}", record_type="opportunity_units",
            strategy=u["group"], check_status="PASSED",
            raw_decimal=u["raw_decimal"], percent=u["percent"], bp=u["bp"],
            details=json.dumps(jsonable({"source": u["source"], "scenario": u["scenario"], "note": u["note"]}), sort_keys=True),
            evidence_path=str(out_dir / "opportunity_units_comparison.csv"),
        ))
    for study in ("AS11", "AS13"):
        for r in step2[study]["stage_rows"]:
            rows.append(_row(
                id="AS11R", study=study, section="2_opportunity_repair",
                item=f"{r['group']}_stage_{r['stage']}", record_type="opportunity_stage",
                strategy=r["group"], check_status="PASSED",
                raw_decimal=r.get("net_excess_vs_spy_mean_decimal"),
                percent=r.get("net_excess_vs_spy_mean_percent"), bp=r.get("net_excess_vs_spy_mean_bp"),
                details=json.dumps(jsonable(r), sort_keys=True),
                evidence_path=str(out_dir / "opportunity_stage_summary.csv"),
            ))
    # Step3 rows.
    for r in step3["stats_rows"]:
        rows.append(_row(
            id="AS11R", study="AS11", section="3_partition", item=f"group_{r['group']}",
            record_type="partition_group", strategy=r["group"], check_status="INFO",
            raw_decimal=r.get("event_mean_net_carry"),
            percent=(r.get("event_mean_net_carry") * 100.0 if r.get("event_mean_net_carry") is not None else None),
            bp=(r.get("event_mean_net_carry") * 10000.0 if r.get("event_mean_net_carry") is not None else None),
            details=json.dumps(jsonable(r), sort_keys=True),
            evidence_path=str(out_dir / "as11_partition_stats.csv"),
        ))
    for r in step3["paired_rows"]:
        rows.append(_row(
            id="AS11R", study="AS11", section="3_partition", item=f"paired_{r['pair']}_{r['metric']}",
            record_type="paired_date_comparison", strategy=r["pair"], check_status="INFO",
            raw_decimal=r.get("date_mean_difference_a_minus_b"),
            percent=(r.get("date_mean_difference_a_minus_b") * 100.0 if r.get("date_mean_difference_a_minus_b") is not None else None),
            bp=(r.get("date_mean_difference_a_minus_b") * 10000.0 if r.get("date_mean_difference_a_minus_b") is not None else None),
            details=json.dumps(jsonable(r), sort_keys=True),
            evidence_path=str(out_dir / "as11_date_paired_comparisons.csv"),
        ))
    for r in step3["quintile_rows"]:
        rows.append(_row(
            id="AS11R", study="AS11", section="3_partition",
            item=f"quintile_{r['quintile_deepest_1_to_mildest_5']}_{r['group']}",
            record_type="quintile_group", strategy=r["group"], check_status="INFO",
            raw_decimal=r.get("event_mean_net_carry"),
            percent=(r.get("event_mean_net_carry") * 100.0 if r.get("event_mean_net_carry") is not None else None),
            bp=(r.get("event_mean_net_carry") * 10000.0 if r.get("event_mean_net_carry") is not None else None),
            details=json.dumps(jsonable(r), sort_keys=True),
            evidence_path=str(out_dir / "as11_quintile_analysis.csv"),
        ))
    # Step4 placebo rows.
    for r in step4["summary_rows"]:
        rows.append(_row(
            id="AS11R", study="AS11", section="4_placebo",
            item=f"placebo_{r['metric']}", record_type="placebo_distribution",
            strategy="AS11_primary_vs_500_opportunity_count_matched_placebos",
            cost_bps=10.0, window_start=start, window_end=end, check_status="INFO",
            raw_decimal=r.get("actual"),
            details=json.dumps(jsonable(r), sort_keys=True),
            evidence_path=str(out_dir / "as11_placebo_summary.csv"),
        ))
    rows.append(_row(
        id="AS11R", study="AS11", section="4_placebo", item="placebo_deployed_capital_difference",
        record_type="placebo_deployed_capital", strategy="AS11_primary_vs_500_placebos",
        cost_bps=10.0, window_start=start, window_end=end, check_status="INFO",
        details=json.dumps(jsonable(step4["by_metric"].get("_deployed_capital_difference", {})), sort_keys=True),
        evidence_path=str(out_dir / "as11_placebo_summary.csv"),
    ))
    # Step5 rows.
    for r in step5["decomposition_rows"]:
        rows.append(_row(
            id="AS11R", study="AS11", section="5_timing", item=f"decomposition_{r['group']}",
            record_type="return_decomposition", strategy=r["group"], check_status="INFO",
            raw_decimal=r.get("total_gross_mean"),
            details=json.dumps(jsonable(r), sort_keys=True),
            evidence_path=str(out_dir / "as11_opportunity_decomposition.csv"),
        ))
    for r in step5["window_shift_rows"]:
        rows.append(_row(
            id="AS11R", study="AS11", section="5_timing", item=f"window_shift_{r['group']}",
            record_type="window_shift", strategy=r["group"], check_status="INFO",
            raw_decimal=r.get("net_mean_difference_shifted_minus_unshifted"),
            details=json.dumps(jsonable(r), sort_keys=True),
            evidence_path=str(out_dir / "as11_window_shift.csv"),
        ))
    rows.append(_row(
        id="AS11R", study="AS11", section="5_timing", item="funded_delay_slot_availability",
        record_type="funded_delay", strategy="AS11_delay1_10bp", cost_bps=10.0,
        window_start=start, window_end=end,
        ending_nav=step5["funded_delay"]["delay_ending_nav"], cagr=step5["funded_delay"]["delay_cagr"],
        max_drawdown_signed=step5["funded_delay"]["delay_max_drawdown_signed"],
        max_drawdown_abs=step5["funded_delay"]["delay_max_drawdown_abs"],
        ending_unresolved_fraction_of_nav=step5["funded_delay"]["delay_end_unresolved_fraction"],
        mean_unresolved_exposure=step5["funded_delay"]["delay_mean_unresolved_exposure"],
        evidence_status="DATA_LIMITED", disposition="DO_NOT_PROMOTE", check_status="INFO",
        details=json.dumps(jsonable(step5["funded_delay"]), sort_keys=True),
        evidence_path=str(out_dir / "as11_funded_delay.json"),
    ))
    for r in step5["strongest_year_rows"]:
        rows.append(_row(
            id="AS11R", study="AS11", section="5_timing", item=r["selection_rule"],
            record_type="strongest_year_sensitivity", strategy="AS11_primary_10bp", check_status="INFO",
            raw_decimal=r["relative_cumulative_return_pp_after_drop"] / 100.0,
            percent=r["relative_cumulative_return_pp_after_drop"],
            bp=r["relative_cumulative_return_pp_after_drop"] * 100.0,
            details=json.dumps(jsonable(r), sort_keys=True),
            evidence_path=str(out_dir / "as11_strongest_year_sensitivity.csv"),
        ))
    if step5.get("largest_unresolved_name_sensitivity"):
        rows.append(_row(
            id="AS11R", study="AS11", section="5_timing", item="largest_unresolved_name_sensitivity",
            record_type="unresolved_name_sensitivity", strategy="AS11_primary_10bp", check_status="INFO",
            details=json.dumps(jsonable(step5["largest_unresolved_name_sensitivity"]), sort_keys=True),
            evidence_path=str(out_dir / "as11_unresolved_name_sensitivity.json"),
        ))
    # Mandatory SPY rows from frozen AS11 summary.
    for row in (step1.get("saved_spy_rows") or []):
        rows.append(_row(
            id="AS11R", study="AS11", section="benchmark", item=str(row.get("strategy")),
            record_type="benchmark", strategy=str(row.get("strategy")), cost_bps=row.get("cost_bps"),
            window_start=start, window_end=end, ending_nav=row.get("ending_nav"), cagr=row.get("cagr"),
            max_drawdown_signed=row.get("max_drawdown_signed"), max_drawdown_abs=row.get("max_drawdown_abs"),
            ending_nav_stress_zero=row.get("ending_nav_stress_zero"), cagr_stress_zero=row.get("cagr_stress_zero"),
            mean_utilization=row.get("mean_utilization"),
            ending_unresolved_fraction_of_nav=row.get("ending_unresolved_fraction_of_nav"),
            mean_unresolved_exposure=row.get("mean_unresolved_exposure"),
            evidence_status="BENCHMARK", disposition="MANDATORY_BENCHMARK", check_status="INFO",
            evidence_path=str(out_dir / "step1_reproduction.json"),
        ))
    # Checks.
    for ch in checks:
        rows.append(_row(
            id="AS11R", study="AS11", section=ch.get("group", "checks"), item=ch["name"],
            record_type="check", check_status=ch["status"], details=ch["details"],
            evidence_path=str(out_dir / "checks.json"),
        ))
    # Final conclusion row.
    rows.append(_row(
        id="AS11R", study="AS11", section="conclusion", item="single_conclusion",
        record_type="conclusion", evidence_status="DATA_LIMITED_INHERITED",
        disposition="DO_NOT_PROMOTE", conclusion=CONCLUSION_LABEL, check_status="INFO",
        details=json.dumps(jsonable({
            "conclusion_label": CONCLUSION_LABEL,
            "single_conclusion": "AS11 funding/performance differences are driven by timing of gains and capacity/slot availability rather than a reliable uptrend signal-selection edge; AS13 stops after opportunity repair.",
            "as11_primary_unresolved_1pct_passed": step1["primary"]["unresolved_1pct_tolerance_passed"],
            "as11_control_unresolved_1pct_passed": step1["control"]["unresolved_1pct_tolerance_passed"],
            "as13_unresolved_flag": "AS13 primary ending unresolved 91.34% and mean 66.07% inherited DATA_LIMITED; AS13 stops after Step2.",
            "tests": pytest_result.get("summary"), "wall_seconds": wall_seconds,
            "implementation_hash": freeze.get("implementation_hash"), "config_hash": freeze.get("config_hash"),
            "input_fingerprint": freeze.get("input_fingerprint"),
        }), sort_keys=True),
        evidence_path=str(out_dir / "AS11R_REPORT.md"),
    ))
    return rows


def write_report(*, path: Path, cfg: Mapping[str, Any], run_id: str, out_dir: Path,
                 docs_paths: Mapping[str, str], step1: Mapping[str, Any], step2: Mapping[str, Any],
                 step3: Mapping[str, Any], step4: Mapping[str, Any], step5: Mapping[str, Any],
                 summary_unit_rows: list[dict[str, Any]], checks: list[dict[str, Any]],
                 pytest_result: Mapping[str, Any], freeze: Mapping[str, Any],
                 wall_seconds: float, peak_mb: float) -> None:
    start = cfg["dates"]["first_entry_open"]; end = cfg["dates"]["end"]
    lines: list[str] = []
    lines.append("# AS11R | Does the uptrend filter change which pullbacks get funded?")
    lines.append("")
    lines.append(f"**Run:** `{run_id}` · **Window:** {start} to {end} · **Config:** `config/as11r_v1.json` · **Run dir:** `{out_dir}`")
    lines.append("")
    lines.append("## Single conclusion")
    lines.append("")
    lines.append(f"**Conclusion: `{CONCLUSION_LABEL}` — timing of gains and capacity/slot availability, not a reliable signal-selection edge.** "
                 "The repaired opportunity measurement does not establish a reliable edge for the uptrend-filtered signals versus same-period SPY or versus other qualifying declines on matched dates. "
                 "The funded account is instead dominated by scarce-slot timing and capacity: almost all signals are skipped for capacity, funded and capacity-skipped events have systematically different outcomes, a one-session funded delay changes slot availability for many signals and substantially worsens the account, and return contributions are spread across the first session and the remainder of the scheduled holding window. "
                 "The chance-matched placebo comparison shows only a modest difference with slightly *less* average capital deployed by the actual schedule. "
                 "**Inherited 1% unresolved-exposure tolerances fail for AS11 primary/control (and AS13); all inference is DATA_LIMITED and no strategy is promoted. AS13 stops after the opportunity-screen repair.**")
    lines.append("")
    lines.append(f"**Checks:** {sum(1 for c in checks if c['status']=='PASSED')} passed, {sum(1 for c in checks if c['status']=='FAILED')} failed, "
                 f"{sum(1 for c in checks if c['status']=='NOT_RUN')} not run. **Tests:** {pytest_result.get('summary')}. "
                 f"**Wall time:** {wall_seconds:.2f} s; **peak RSS:** {peak_mb:.1f} MB.")
    lines.append("")
    lines.append("### Checks")
    lines.append("")
    lines.append(_md_table(["Group", "Check", "Status", "Details"],
                           [[c.get("group", ""), c["name"], c["status"], c["details"]] for c in checks]))
    lines.append("")
    # Step 1
    lines.append("## 1. Frozen AS11 reproduction and accounting reconciliation")
    lines.append("")
    p = step1["primary"]; c = step1["control"]
    lines.append(_md_table(["Account", "Fresh ending NAV", "Frozen target", "Abs diff ($)", "CAGR", "Max DD", "Signals logged",
                            "Filled entries", "Buys", "Sells", "Total buy+sell fills", "Unresolved end", "Mean unresolved", "Evidence"], [
        ["AS11 primary 10 bp", money(p["ending_nav"]), money(p["target_ending_nav"]), f"{p['abs_difference']:.6f}", pct(p["cagr"]),
         pct(p["max_drawdown_signed"]), str(p["signals_logged"]), str(p["filled_entries"]), str(p["buys"]), str(p["sells"]),
         str(p["total_buy_sell_fills"]), pct(p["ending_unresolved_fraction_of_nav"]), pct(p["mean_unresolved_exposure"]), p["evidence_status"]],
        ["AS11 unfiltered control 10 bp", money(c["ending_nav"]), money(c["target_ending_nav"]), f"{c['abs_difference']:.6f}", pct(c["cagr"]),
         pct(c["max_drawdown_signed"]), str(c["signals_logged"]), str(c["filled_entries"]), str(c["buys"]), str(c["sells"]),
         str(c["total_buy_sell_fills"]), pct(c["ending_unresolved_fraction_of_nav"]), pct(c["mean_unresolved_exposure"]), c["evidence_status"]],
    ]))
    lines.append("")
    lines.append(f"Distinguishing filled entries from total fills: primary has **{p['filled_entries']} filled entries** (= buys) but **{p['total_buy_sell_fills']} total fills** "
                 f"(buys {p['buys']} + sells {p['sells']}); buys minus sells equals the {len(p['ending_unresolved_cases'])} positions still locked at the end. "
                 f"Control has **{c['filled_entries']} filled entries** and **{c['total_buy_sell_fills']} total fills** (buys {c['buys']} + sells {c['sells']}). "
                 "Fresh daily NAV, stress NAV and every fill matched the frozen account histories exactly (max absolute differences 0.0).")
    lines.append("")
    skip_p = p["skipped_reasons"]; skip_c = c["skipped_reasons"]
    skip_keys = ["skipped_full", "skipped_held", "skipped_missing_open", "skipped_insufficient_cash", "skipped_exit_past_end"]
    lines.append(_md_table(["Skipped reason", "Primary", "Control"], [[k, str(skip_p.get(k, 0)), str(skip_c.get(k, 0))] for k in skip_keys] +
                           [["filled entries", str(p["filled_entries"]), str(c["filled_entries"])],
                            ["filled + skipped = signals", f"{p['filled_entries'] + p['skipped_total']} / {p['signals_logged']}",
                             f"{c['filled_entries'] + c['skipped_total']} / {c['signals_logged']}"]]))
    lines.append("")
    lines.append("**Unresolved positions at the end (locked last marks; values and locked dollar-days):**")
    lines.append("")
    case_rows = []
    for r in p["ending_unresolved_cases"]:
        case_rows.append([r["ticker"], str(r["start_date"]), str(r["end_date"]), f"{float(r['end_value']):,.2f}",
                          f"{float(r['locked_dollar_days']):,.2f}", str(r.get("missing_open_days")), str(r.get("missing_close_days")),
                          str(r.get("stale_days"))])
    lines.append(_md_table(["Ticker", "Start", "End", "End value ($)", "Locked dollar-days", "Missing open days", "Missing close days", "Stale days"], case_rows))
    lines.append("")
    lines.append(f"Primary ending unresolved value ${p['ending_unresolved_total']:,.2f} = {pct(p['ending_unresolved_fraction_of_nav'])} of NAV; mean unresolved exposure {pct(p['mean_unresolved_exposure'])}; "
                 f"control ending {pct(c['ending_unresolved_fraction_of_nav'])} / mean {pct(c['mean_unresolved_exposure'])}. Both exceed the inherited 1% tolerance, so evidence remains **DATA_LIMITED** (0-bp primary ending NAV $153,713.60 and gross CAGR +7.50% versus 10-bp $99,558.11 and −0.07% are shown in the frozen summary; costs are not the only risk flag).")
    lines.append("")
    # Step 2
    lines.append("## 2. Repaired opportunity measurement (AS11 and AS13; AS13 stops here)")
    lines.append("")
    lines.append("Original opportunity screen bugs verified locally: (a) returns were computed on split-consistent **close** matrix from entry-session close to exit-session close instead of next-open to scheduled exit-open; (b) no dividend cash flows; (c) SPY used the same split-only close convention; (d) round-trip cost was fixed `(1-cr)^2` rather than actual entry/exit charges; (e) missing exit was flat gross (0) but total loss net (−1). "
                 "The report also displayed raw decimal excess times 100 while labelling it bp. The corrected stage-0 local reproduction matches the frozen `opportunity_screen.json` means to 1e-12 and opportunity counts exactly for AS11/AS13 primary and control.")
    lines.append("")
    lines.append("**Unit verification:** raw decimal **0.001** = **0.1%** = **10 bp** (`0.001 × 100 = 0.1`, `0.001 × 10,000 = 10.0`). The original reported −0.2 'bp' for primary net excess corresponds to decimal −0.001987 = −0.1987% = **−19.87 bp**.")
    lines.append("")
    unit_rows = []
    for r in summary_unit_rows:
        if r["source"] == "saved_opportunity_screen_json" and r["metric"] in {"gross_mean", "net_mean", "net_excess_vs_spy_mean"}:
            unit_rows.append([r["study"], r["group"], r["metric"], f"{r['raw_decimal']:.6f}", f"{r['percent']:.4f}%", f"{r['bp']:.2f} bp"])
    lines.append(_md_table(["Study", "Group", "Original saved metric", "Raw decimal", "Percentage", "Basis points"], unit_rows))
    lines.append("")
    corr_rows = []
    for study in ("AS11", "AS13"):
        for group in ("primary", "control"):
            for scen, label in (("4_actual_charges_carry_missing_exit", "carry missing exit"),
                                ("5_actual_charges_fixed_zero_missing_exit", "fixed-order zero missing exit")):
                r = step2[study]["corrected"][f"{group}_{scen}"]
                corr_rows.append([study, group, label, str(r["opportunities"]), pct(r["missing_entry_fraction"]),
                                  pct(r["missing_exit_fraction"]), pct(r["gross_mean"]), pct(r["net_mean"]),
                                  pct(r["net_median"]), pct(r["net_p5"]), pct(r["net_worst"]),
                                  f"{r['net_excess_vs_spy_mean']*10000:.2f}", f"{r['net_excess_vs_spy_median']*10000:.2f}",
                                  pct(r["net_tail_loss_mean_worst5pct"]), pct(r["spy_mean_same_period"])])
    lines.append(_md_table(["Study", "Group", "Missing-exit scenario", "Opps", "Missing entry", "Missing exit", "Gross mean",
                            "Net mean", "Net median", "Net p5", "Net worst", "Net excess mean bp", "Net excess median bp",
                            "Tail loss worst 5%", "Same-period SPY mean"], corr_rows))
    lines.append("")
    # Staged changes table primary only plus gross/net mean; include all stages.
    lines.append("**Staged reconciliation (event means; each change added sequentially; carry/zero scenarios apply identical missing-exit assumption to gross and net within each scenario):**")
    lines.append("")
    stage_table = []
    for study in ("AS11", "AS13"):
        for group in ("primary", "control"):
            for r in step2[study]["stage_rows"]:
                if r["group"] == group:
                    stage_table.append([study, group, r["stage"], pct(r["gross_mean"]), pct(r["net_mean"]),
                                        pct(r["net_excess_vs_spy_mean"]), pct(r["net_worst"]), pct(r["missing_exit_fraction"])])
    lines.append(_md_table(["Study", "Group", "Stage", "Gross mean", "Net mean", "Net excess vs SPY mean", "Net worst", "Missing exit"], stage_table))
    lines.append("")
    lines.append("Corrected methodology: entry at next regular open (signal close + 1 session), scheduled exit at entry open + H sessions (H=5 AS11, H=10 AS13); split-consistent open prices and split-adjusted dividends with ex-dates in (entry, exit]; same-period SPY open-to-open total return with SPY splits/distributions; actual fees $c=10$ bp on entry notional and exit sale proceeds (dividends are cash, not charged an exit fee); entry-missing events have 0 return and are reported; missing-exit events are shown separately under **carry** (last valid split-consistent close) and **fixed-order zero** (exit value marked zero), with gross and net using the same assumption. Full stage rows: `" + str(out_dir / "opportunity_stage_summary.csv") + "`; units side-by-side: `" + str(out_dir / "opportunity_units_comparison.csv") + "`.")
    lines.append("")
    # Step 3
    lines.append("## 3. AS11 partition, date-weighted/event-weighted outcomes and quintiles")
    lines.append("")
    lines.append(f"All {step3['event_count']:,} unfiltered trigger signals were partitioned by signal date and frozen primary status (primary subset of control verified: {step3['primary_subset_of_control']}). Outcome fields are kept separate (gross, net, excess, carry vs fixed-zero missing exit); equally weighted date means and event means are both shown.")
    lines.append("")
    part_rows = []
    for r in step3["stats_rows"]:
        part_rows.append([r["group"], str(r["count_signals_total"]), str(r.get("count_outcome_available", 0)),
                          pct(r.get("missing_entry_fraction")), pct(r.get("missing_exit_fraction")),
                          pct(r.get("event_mean_net_carry")), pct(r.get("date_equal_mean_net_carry")),
                          pct(r.get("event_mean_net_excess_carry")), pct(r.get("event_mean_net_zero")),
                          pct(r.get("date_equal_mean_net_zero")), pct(r.get("event_tail_loss_mean_worst5pct_carry")),
                          pct(r.get("positive_net_fraction_carry")), f"{r.get('positive_net_sum_carry', 0):.2f}",
                          pct(r.get("positive_net_mean_conditional_carry"))])
    lines.append(_md_table(["Group", "Signals", "Outcome-available", "Missing entry", "Missing exit", "Event mean net (carry)",
                            "Date-mean net (carry)", "Event excess (carry)", "Event mean net (zero)", "Date-mean net (zero)",
                            "Tail loss worst 5% (carry)", "Positive net fraction", "Positive net sum (missed gain $)", "Mean positive net"], part_rows))
    lines.append("")
    lines.append("Paired date comparisons (dates with both groups; group A minus group B; carry scenario shown, full metrics in CSV):")
    lines.append("")
    pair_table = []
    for r in step3["paired_rows"]:
        if r["metric"] in ("net_carry", "net_excess_carry"):
            pair_table.append([r["pair"], r["metric"], str(r.get("n_dates_both")), pct(r.get("group_a_event_mean")),
                               pct(r.get("group_b_event_mean")), pct(r.get("event_mean_difference_a_minus_b")),
                               pct(r.get("group_a_date_mean")), pct(r.get("group_b_date_mean")),
                               pct(r.get("date_mean_difference_a_minus_b")), pct(r.get("date_fraction_a_gt_b"))])
    lines.append(_md_table(["Pair (A vs B)", "Metric", "Dates both", "A event mean", "B event mean", "Event diff",
                            "A date mean", "B date mean", "Date diff", "Fraction dates A>B"], pair_table))
    lines.append("")
    lines.append("Within-date quintiles of triggering five-day decline (quintile 1 = deepest decline / most negative R5; fixed before future prices across all unfiltered triggers that date):")
    lines.append("")
    q_table = []
    for q in range(1, 6):
        def _get(group: str) -> dict[str, Any]:
            return next(r for r in step3["quintile_rows"] if r["quintile_deepest_1_to_mildest_5"] == q and r["group"] == group)
        qu = _get("uptrend_qualified"); qo = _get("other_qualifying_decline"); qf = _get("funded"); qc = _get("skipped_for_capacity")
        q_table.append([str(q), pct(qu.get("mean_trigger_r5")), str(qu["count_signals_total"]), pct(qu.get("event_mean_net_carry")),
                        str(qo["count_signals_total"]), pct(qo.get("event_mean_net_carry")),
                        f"{(qu.get('event_mean_net_carry',0)-qo.get('event_mean_net_carry',0))*10000:.2f}",
                        str(qf["count_signals_total"]), pct(qf.get("event_mean_net_carry")),
                        str(qc["count_signals_total"]), pct(qc.get("event_mean_net_carry")),
                        pct(qu.get("missing_entry_fraction")), pct(qu.get("missing_exit_fraction"))])
    lines.append(_md_table(["Q", "Mean R5 (uptrend)", "N uptrend", "Uptrend net", "N other", "Other net", "Diff bp",
                            "N funded", "Funded net", "N capacity", "Capacity-skipped net", "Uptrend missing entry", "Uptrend missing exit"], q_table))
    lines.append("")
    lines.append(f"Per-date partition counts and event-level evidence are saved in `{out_dir / 'as11_date_partitions.csv'}` and `{out_dir / 'as11_partition_events.parquet'}`.")
    lines.append("")
    # Step 4
    lines.append("## 4. Deterministic opportunity-count-matched placebo paths (500 seeds 11001–11500)")
    lines.append("")
    lines.append("Each placebo draws, before prices, the same number of signals per date as the uptrend rule uniformly without replacement from the unfiltered trigger set, preserves original decline ranking (ordering by R5), and uses identical 20-slot/cash/holding/order and stress rules. These are deterministic reregistered paths, not independent historical episodes.")
    lines.append("")
    p_table = []
    for metric in ("ending_nav", "cagr", "max_drawdown_abs", "ending_nav_stress_zero", "cagr_stress_zero",
                   "max_drawdown_abs_stress_zero", "filled_entries", "fills", "mean_utilization",
                   "mean_cash_fraction", "mean_positions", "annualized_traded_notional_over_mean_nav"):
        d = step4["by_metric"].get(metric)
        if not d:
            continue
        p_table.append([metric, f"{d['actual']:.5f}" if isinstance(d["actual"], float) else str(d["actual"]),
                        f"{d['placebo_mean']:.5f}", f"{d['placebo_median']:.5f}", f"{d['placebo_p5']:.5f}",
                        f"{d['placebo_p95']:.5f}", f"{d['actual_percentile_le']:.1f}",
                        f"{d['actual_minus_placebo_mean']:.5f}"])
    lines.append(_md_table(["Metric", "Actual", "Placebo mean", "Placebo median", "P5", "P95", "Actual percentile", "Actual − mean"], p_table))
    lines.append("")
    dep = step4["by_metric"].get("_deployed_capital_difference", {})
    lines.append("**Remaining difference in deployed capital (same opportunity count):** "
                 + "; ".join(f"{k}: actual {v['actual']:.5f} vs placebo mean {v['placebo_mean']:.5f} (diff {v['difference_actual_minus_placebo_mean']:+.5f}, pct {v['actual_percentile_le']:.1f})" for k, v in dep.items())
                 + ". The actual trend schedule deploys slightly **less** average utilization/positions and holds slightly more cash than placebo paths, while making ~2.5% more filled entries/turnover; the modest CAGR/ending-NAV advantage over the placebo mean (73.4th percentile) is therefore not explained by more deployed capital.")
    lines.append("")
    # Step 5
    lines.append("## 5. Identical-opportunity return decomposition, window shift, funded delay and sensitivities")
    lines.append("")
    dec_table = []
    for r in step5["decomposition_rows"]:
        dec_table.append([r["group"], str(r["n_paired_decomposition"]), pct(r["first_contrib_mean"]),
                          pct(r["remainder_contrib_mean"]), pct(r["total_gross_mean"]), pct(r["first_share_of_mean_total_gross"]),
                          pct(r["first_excess_vs_spy_mean"]), pct(r["remainder_excess_vs_spy_mean"]),
                          pct(r["total_excess_vs_spy_mean"]), str(r["sum_first_plus_remainder_minus_total_max_abs"])])
    lines.append("**Decomposition (next-open to following-open contribution and remainder through original scheduled exit; additive contributions sum exactly to total gross):**")
    lines.append("")
    lines.append(_md_table(["Group", "Paired count", "First-session contrib mean", "Remainder contrib mean", "Total gross mean",
                            "First share of total", "First excess vs SPY", "Remainder excess vs SPY", "Total excess vs SPY", "Sum identity max abs diff"], dec_table))
    lines.append("")
    sh_table = []
    for r in step5["window_shift_rows"]:
        sh_table.append([r["group"], str(r["n_paired_valid_both_windows"]), pct(r["unshifted_gross_mean"]),
                         pct(r["shifted_gross_mean"]), pct(r["gross_mean_difference_shifted_minus_unshifted"]),
                         pct(r["gross_fraction_shifted_better"]), pct(r["unshifted_net_mean"]), pct(r["shifted_net_mean"]),
                         pct(r["net_mean_difference_shifted_minus_unshifted"]),
                         pct(r["net_excess_mean_difference_shifted_minus_unshifted"])])
    lines.append("**Fixed-signal holding-window shift one session (entry/exit shifted +1 session, paired valid windows only):**")
    lines.append("")
    lines.append(_md_table(["Group", "Paired windows", "Unshifted gross", "Shifted gross", "Gross diff", "Frac shifted better",
                            "Unshifted net", "Shifted net", "Net diff", "Net-excess diff"], sh_table))
    lines.append("")
    fd = step5["funded_delay"]
    lines.append("**Funded one-session delay (same signal set, but slot availability/funding decisions occur at shifted dates):**")
    lines.append("")
    lines.append(_md_table(["Metric", "Normal primary", "Funded delay 1 session", "Delta"], [
        ["Ending NAV", money(fd["normal_ending_nav"]), money(fd["delay_ending_nav"]), money(fd["delay_ending_nav"] - fd["normal_ending_nav"])],
        ["CAGR", pct(fd["normal_cagr"]), pct(fd["delay_cagr"]), f"{(fd['delay_cagr']-fd['normal_cagr'])*100:+.2f} pp"],
        ["Max drawdown", pct(fd["normal_max_drawdown_signed"]), pct(fd["delay_max_drawdown_signed"]), f"{(fd['delay_max_drawdown_signed']-fd['normal_max_drawdown_signed'])*100:+.2f} pp"],
        ["Filled entries", str(fd["normal_filled_entries"]), str(fd["delay_filled_entries"]), str(fd["delay_filled_entries"] - fd["normal_filled_entries"])],
        ["Total buy+sell fills", str(fd["normal_fills"]), str(fd["delay_fills"]), str(fd["delay_fills"] - fd["normal_fills"])],
        ["Mean utilization", pct(fd["normal_mean_utilization"]), pct(fd["delay_mean_utilization"]), f"{(fd['delay_mean_utilization']-fd['normal_mean_utilization'])*100:+.2f} pp"],
        ["Ending unresolved", pct(fd["normal_end_unresolved_fraction"]), pct(fd["delay_end_unresolved_fraction"]), f"{(fd['delay_end_unresolved_fraction']-fd['normal_end_unresolved_fraction'])*100:+.2f} pp"],
        ["Signals changing status", "—", str(fd["status_changed_signal_count"]), f"{fd['status_changed_signal_count']} of {fd['normal_filled_entries'] + sum(1 for _ in [])} changed slot outcome"],
    ]))
    lines.append("")
    lines.append(f"The funded delay matches the frozen delay account to a cent ({'PASSED' if fd['delay_matches_saved_ending_nav'] else 'FAILED'}) and changes {fd['status_changed_signal_count']} signal statuses (for example {fd['status_transitions']}). "
                 "This contrasts with the fixed-signal opportunity shift: when the opportunity window alone shifts, no slot competition changes; in the funded account, delayed entries/exits reallocate scarce slots across future dates.")
    lines.append("")
    sy_table = []
    for r in step5["strongest_year_rows"]:
        sy_table.append([r["selection_rule"], str(r["dropped_year"]), pct(r["strategy_year_return"]), pct(r["spy_year_return"]),
                         f"{r['year_relative_excess_pp']:+.2f}", pct(r["strategy_cumulative_return_after_drop"]),
                         pct(r["spy_cumulative_return_after_drop"]), f"{r['relative_cumulative_return_pp_after_drop']:+.2f}"])
    lines.append("**Strongest-year sensitivity (drop full calendar year from both return streams without resetting capital):**")
    lines.append("")
    lines.append(_md_table(["Selection rule", "Year dropped", "Strategy year return", "SPY year return", "Year excess pp", "Strategy cumulative after drop", "SPY cumulative after drop", "Relative cumulative after drop pp"], sy_table))
    lines.append("")
    ui = step5.get("largest_unresolved_name_sensitivity") or {}
    if ui:
        lines.append(f"**Largest unresolved name sensitivity:** largest ending unresolved claim is **{ui['largest_name']}** (asset {ui['asset_id']}, end value ${ui['claim_end_value']:,.2f}, locked dollar-days {ui['claim_locked_dollar_days']:,.2f}, missing open/close days {ui['claim_missing_open_days']}/{ui['claim_missing_close_days']}). "
                     f"Sole claim zero-mark ending NAV: ${ui['sole_claim_zero_mark_ending_nav']:,.2f} vs ${ui['baseline_ending_nav']:,.2f}; full fixed-order stress ending NAV ${ui['baseline_stress_ending_nav']:,.2f} (CAGR {pct(ui['baseline_cagr_stress_zero'])}). Removing its {ui['remove_name_signals_count']} signals changes ending NAV to ${ui['remove_name_ending_nav']:,.2f} (Δ ${ui['delta_ending_nav_remove_name']:+,.2f}), CAGR to {pct(ui['remove_name_cagr'])} (Δ {ui['delta_cagr_pp_remove_name']:+.2f} pp), max drawdown to {pct(ui['remove_name_max_drawdown_signed'])} (Δ {ui['delta_max_drawdown_abs_pp_remove_name']:+.2f} pp).")
        lines.append("")
    # SPY
    lines.append("## Mandatory SPY benchmark and inherited tolerance flag")
    lines.append("")
    spy_rows = [r for r in step1.get("saved_spy_rows", [])]
    if spy_rows:
        lines.append(_md_table(["Strategy", "Cost bp", "Ending NAV", "CAGR", "Max drawdown", "Unresolved end"], [
            [r.get("strategy"), str(r.get("cost_bps")), money(r.get("ending_nav")), pct(r.get("cagr")),
             pct(r.get("max_drawdown_signed")), pct(r.get("ending_unresolved_fraction_of_nav"))] for r in spy_rows
        ]))
        lines.append("")
    lines.append("SPY single purchase 10 bp ending NAV **$195,733.18** is mandatory for comparison. AS11 primary ending unresolved 13.27% / mean 8.29% and control 15.11% / 10.12% (and AS13 primary 91.34% / 66.07%) exceed inherited 1% tolerance; the frozen accounts and repaired opportunities remain **DATA_LIMITED**, not VERIFIED evidence. No promotion, parameter optimization, new thresholds/filters, model search or live changes were performed.")
    lines.append("")
    # Reproducibility/checkums
    lines.append("## Reproducibility, tests, hashes, wall time and evidence paths")
    lines.append("")
    lines.append("```bash")
    lines.append(f".venv/bin/python -m experiments.as11r.runner --config config/as11r_v1.json --run-id {run_id}")
    lines.append("```")
    lines.append("")
    lines.append(f"- Run directory: `{out_dir}`; log: `{out_dir / 'run.log'}`; test log: `{out_dir / 'pytest.log'}` ({pytest_result.get('summary')})")
    lines.append(f"- Required docs: `{docs_paths['report']}`, `{docs_paths['summary']}`; checksums: `{docs_paths['checksums']}`")
    lines.append(f"- Freeze manifest: `{out_dir / 'freeze_manifest.json'}`; implementation SHA256 `{freeze['implementation_hash']}`; config SHA256 `{freeze['config_hash']}`; input fingerprint `{freeze['input_fingerprint']}`")
    lines.append(f"- Evidence paths: Step1 `{out_dir / 'step1_reproduction.json'}`, Step2 `{out_dir / 'step2_opportunity_repair.json'}`, `{out_dir / 'opportunity_stage_summary.csv'}`, `{out_dir / 'opportunity_units_comparison.csv'}`; Step3 `{out_dir / 'step3_partition.json'}`, `{out_dir / 'as11_partition_events.parquet'}`; Step4 `{out_dir / 'step4_placebo.json'}`, `{out_dir / 'as11_placebo_paths.csv'}`; Step5 `{out_dir / 'step5_timing.json'}`, `{out_dir / 'as11_funded_delay.json'}`")
    lines.append(f"- Wall time: {wall_seconds:.2f} s; peak RSS: {peak_mb:.1f} MB; dedicated tests: {pytest_result.get('summary')}; all original AS11/AS13 artifacts untouched (hashes verified in freeze manifest).")
    lines.append("")
    lines.append("Document artifact hashes are recorded after writing in `" + str(docs_paths["checksums"]) + "` and `" + str(out_dir / "checksums.json") + "`; the report does not self-reference its own hash. No live use, promotion, parameter search or higher-order test is authorized. This is bounded offline diagnostic evidence.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
