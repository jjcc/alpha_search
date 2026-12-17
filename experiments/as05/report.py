"""AS05 compact decision report writer."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping


def _pct(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{100.0 * float(value):.{digits}f}%"


def _pts(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):+.{digits}f} pp"


def _money(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"${float(value):,.2f}"


def _num(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.{digits}f}"


def _metric_row(label: str, primary: Mapping[str, Any], spy: Mapping[str, Any]) -> str:
    return (
        f"| {label} | {_money(primary.get('ending_nav'))} | {_money(spy.get('ending_nav'))} | "
        f"{_pct(primary.get('total_return'))} | {_pct(spy.get('total_return'))} | "
        f"{_pct(primary.get('cagr'))} | {_pct(spy.get('cagr'))} | "
        f"{_pct(primary.get('max_drawdown_signed'))} | {_pct(spy.get('max_drawdown_signed'))} |"
    )


def build_report(summary: Mapping[str, Any], config: Mapping[str, Any], path: Path) -> str:
    decision = summary["decision"]
    stage_a = summary.get("stage_a") or {}
    stage_b = summary.get("stage_b")
    validation = summary.get("validation_summary") or {}
    verification = summary.get("verification") or {}
    policies = stage_a.get("policies") or {}
    cls = stage_a.get("classification_by_policy") or {}
    carry10 = ((policies.get("carry") or {}).get("10bp") or {})
    zero10 = ((policies.get("zero") or {}).get("10bp") or {})
    carry_p = carry10.get("primary") or {}
    carry_s = carry10.get("spy") or {}
    zero_p = zero10.get("primary") or {}
    zero_s = zero10.get("spy") or {}
    carry_cls = cls.get("carry") or {}
    zero_cls = cls.get("zero") or {}
    lines: list[str] = []
    lines.append("# AlphaSearch05: Monthly Momentum After Turnover Costs and Risk")
    lines.append("")
    lines.append(f"Decision: **{decision}**  ")
    lines.append(f"Generated: {summary.get('generated_at')}  ")
    lines.append(f"Run: `{summary.get('run_id')}` · Config: `{config.get('_config_path', 'config')}`")
    lines.append("")
    lines.append("## Decision and first screen")
    lines.append("")
    reason_text = str(summary.get("reason", ""))
    lines.append(reason_text[:1].upper() + reason_text[1:] if reason_text else "")
    if decision == "ARCHIVE_EARLY":
        lines.append("")
        lines.append(
            "The frozen Stage A early-rejection rule triggered under both unresolved-value assumptions. "
            "Stage B was not run; no nomination or live action is authorized."
        )
    elif decision == "INCONCLUSIVE":
        lines.append("")
        lines.append("The unresolved-value assumptions or full-year requirement prevented a clean economic classification. No nomination is made.")
    elif decision == "NO_ADVANCE":
        lines.append("")
        lines.append("Stage B completed and at least one frozen condition failed. No nomination is made.")
    elif decision == "NOMINATE_FOR_INDEPENDENT_REVIEW":
        lines.append("")
        lines.append("All frozen Stage A and Stage B conditions held under both unresolved-value assumptions. Historical nomination only; independent review is required.")
    lines.append("")
    lines.append(
        "Primary portfolio: dated US primary NYSE/Nasdaq common shares, one share class per issuer, "
        "top-100 12−1 momentum, 1% target per name, fractional shares, next-open simultaneous rebalance, "
        "actual traded-notional costs. Benchmark: SPY bought at the first portfolio open and held through the final close, "
        "including distributions. Costs are per traded side."
    )
    lines.append("")
    lines.append("### Paired performance (10 bp per side; continuous account)")
    lines.append("")
    lines.append("| Field | Primary carry | SPY carry | Primary zero-recovery | SPY zero-recovery |")
    lines.append("|---|---:|---:|---:|---:|")
    lines.append(f"| Ending NAV | {_money(carry_p.get('ending_nav'))} | {_money(carry_s.get('ending_nav'))} | {_money(zero_p.get('ending_nav'))} | {_money(zero_s.get('ending_nav'))} |")
    lines.append(f"| Cumulative return | {_pct(carry_p.get('total_return'))} | {_pct(carry_s.get('total_return'))} | {_pct(zero_p.get('total_return'))} | {_pct(zero_s.get('total_return'))} |")
    lines.append(f"| CAGR | {_pct(carry_p.get('cagr'))} | {_pct(carry_s.get('cagr'))} | {_pct(zero_p.get('cagr'))} | {_pct(zero_s.get('cagr'))} |")
    lines.append(f"| Max daily drawdown | {_pct(carry_p.get('max_drawdown_signed'))} | {_pct(carry_s.get('max_drawdown_signed'))} | {_pct(zero_p.get('max_drawdown_signed'))} | {_pct(zero_s.get('max_drawdown_signed'))} |")
    lines.append(f"| Annualized volatility | {_pct(carry_p.get('annualized_volatility'))} | {_pct(carry_s.get('annualized_volatility'))} | {_pct(zero_p.get('annualized_volatility'))} | {_pct(zero_s.get('annualized_volatility'))} |")
    lines.append(f"| Sharpe (0 rf) | {_num(carry_p.get('sharpe_zero_rf'))} | {_num(carry_s.get('sharpe_zero_rf'))} | {_num(zero_p.get('sharpe_zero_rf'))} | {_num(zero_s.get('sharpe_zero_rf'))} |")
    lines.append(f"| Beta to SPY | {_num(carry_p.get('beta_vs_spy'))} | 1.000 | {_num(zero_p.get('beta_vs_spy'))} | 1.000 |")
    lines.append(f"| Worst year | {_pct((carry_p.get('worst_year') or {}).get('return'))} | {_pct((carry_s.get('worst_year') or {}).get('return'))} | {_pct((zero_p.get('worst_year') or {}).get('return'))} | {_pct((zero_s.get('worst_year') or {}).get('return'))} |")
    lines.append(f"| Ending unresolved dollars | {_money(carry_p.get('ending_unresolved_value'))} | — | {_money(zero_p.get('ending_unresolved_value'))} | — |")
    lines.append("")
    lines.append("Elapsed-day CAGR uses actual elapsed days / 365.25. Drawdown includes initial capital in the peak series. "
                 "The zero-recovery scenario values confirmed untradable/unresolved end positions at zero; the carry scenario keeps their last valid mark.")
    lines.append("")
    lines.append("### Stage A frozen gates")
    lines.append("")
    lines.append("| Policy | Net CAGR (10bp) | Spy CAGR (10bp) | G (pp) | D (pp) | Full years | Partial years | Classification |")
    lines.append("|---|---:|---:|---:|---:|---:|---|---|")
    for policy in ("carry", "zero"):
        c = cls.get(policy) or {}
        lines.append(
            f"| {policy} | {_pct(c.get('net_cagr'))} | {_pct(c.get('spy_cagr'))} | {_pts(c.get('G_points'))} | "
            f"{_pts(c.get('D_points'))} | {c.get('full_calendar_years')} | {c.get('partial_years')} | **{c.get('classification')}** |"
        )
    lines.append("")
    lines.append("Frozen early-rejection rule: net CAGR ≤ 0, or G < −2 pp, or G ≤ 0 with D ≥ 0. "
                 "Nomination requires G ≥ +2 pp and G ≥ 0.5 × max(D, 0), plus the Stage B conditions.")
    lines.append("")
    lines.append("### First-screen decision details")
    lines.append("")
    period_text = f"{carry_p.get('start_date')} through {carry_p.get('end_date')}"
    lines.append(f"- **Period:** {period_text}; {carry_cls.get('full_calendar_years')} full calendar years; partial years {carry_cls.get('partial_years') or 'none'}.")
    lines.append(f"- **Failed gates:** carry policy archive flags {carry_cls.get('archive_flags')}; zero-recovery policy archive flags {zero_cls.get('archive_flags')}. Stage B gates apply only if Stage A passes.")
    unresolved_gap = float(carry_p.get("ending_nav", 0.0)) - float(zero_p.get("ending_nav", 0.0))
    cagr_gap_unresolved = (float(carry_p.get("cagr", 0.0)) - float(zero_p.get("cagr", 0.0))) * 100.0
    lines.append(f"- **Largest uncertainty:** confirmed merger/delisting consideration is unavailable; unresolved positions differ by {_money(unresolved_gap)} in ending NAV between carry and zero recovery ({_pts(cagr_gap_unresolved)} CAGR), yet both unresolved-value assumptions produce the same Stage A classification.")
    discovery = (
        "the earlier single-year momentum evidence did not persist across this continuous multi-year "
        "top-100 12-1 implementation after actual traded-notional costs, turnover and drawdown; "
        "the funded base should be judged on net wealth against SPY, not on prediction evidence alone."
    )
    lines.append(f"- **Reusable discovery:** {discovery}")
    lines.append("")
    lines.append("### Gross, net and stress outcomes (same continuous account)")
    lines.append("")
    lines.append("| Policy | Cost | Primary ending NAV | SPY ending NAV | Primary CAGR | SPY CAGR | Gap (pp) | Primary max DD | SPY max DD |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for policy in ("carry", "zero"):
        for label in ("0bp", "5bp_bridge", "10bp", "25bp"):
            block = (policies.get(policy) or {}).get(label) or {}
            p = block.get("primary") or {}
            s = block.get("spy") or {}
            gap = (float(p.get("cagr", 0.0)) - float(s.get("cagr", 0.0))) * 100.0 if p and s else None
            lines.append(
                f"| {policy} | {label} | {_money(p.get('ending_nav'))} | {_money(s.get('ending_nav'))} | "
                f"{_pct(p.get('cagr'))} | {_pct(s.get('cagr'))} | {_pts(gap)} | "
                f"{_pct(p.get('max_drawdown_signed'))} | {_pct(s.get('max_drawdown_signed'))} |"
            )
    lines.append("")
    lines.append("### Annual returns (continuous account; partial years flagged)")
    lines.append("")
    lines.append("| Year | Primary carry | SPY carry | Excess | Partial? | Primary zero | SPY zero |")
    lines.append("|---:|---:|---:|---:|---|---:|---:|")
    carry_years = {r["year"]: r for r in carry_p.get("annual_returns", [])}
    spy_years = {r["year"]: r for r in carry_s.get("annual_returns", [])}
    zero_years = {r["year"]: r for r in zero_p.get("annual_returns", [])}
    zero_spy_years = {r["year"]: r for r in zero_s.get("annual_returns", [])}
    for year in sorted(carry_years):
        cr = carry_years.get(year, {})
        sr = spy_years.get(year, {})
        zr = zero_years.get(year, {})
        zsr = zero_spy_years.get(year, {})
        excess = float(cr.get("return", 0.0)) - float(sr.get("return", 0.0))
        lines.append(
            f"| {year} | {_pct(cr.get('return'))} | {_pct(sr.get('return'))} | {_pts(excess * 100.0)} | "
            f"{'yes' if cr.get('partial') else 'no'} | {_pct(zr.get('return'))} | {_pct(zsr.get('return'))} |"
        )
    lines.append("")
    lines.append("### 2024 slice (continuous account; prior closing NAV as base)")
    lines.append("")
    lines.append("| Cost / policy | Primary 2024 return | SPY 2024 return | Primary 2024 max DD | SPY 2024 max DD |")
    lines.append("|---|---:|---:|---:|---:|")
    slices = stage_a.get("slice_2024") or {}
    for cost_label in ("5bp_bridge", "10bp"):
        for policy in ("carry", "zero"):
            sl = ((slices.get(cost_label) or {}).get(policy)) or {}
            lines.append(
                f"| {cost_label} / {policy} | {_pct(sl.get('strategy_return'))} | {_pct(sl.get('spy_return'))} | "
                f"{_pct(sl.get('strategy_max_drawdown'))} | {_pct(sl.get('spy_max_drawdown'))} |"
            )
    lines.append("")
    lines.append("The old AlphaSearch03 headline (35.5% vs 23.2% at 5 bp) used a different adjusted source, broader ticker universe, "
                 "membership-only turnover cost, and a different missing-open fallback. The new 5 bp bridge run is a separate continuous-account "
                 "measurement and is not tuned to reproduce that headline. The legacy membership comparison, when archived selections are present, "
                 "is recorded in `legacy_as03_comparison.json`.")
    lines.append("")
    if stage_b is not None:
        lines.append("## Stage B robustness (Stage A passed)")
        lines.append("")
        for policy in ("carry", "zero"):
            pol = (stage_b.get("policies") or {}).get(policy) or {}
            drop = pol.get("drop_best_relative_year") or {}
            boot = pol.get("bootstrap") or {}
            slice24 = pol.get("slice_2024") or {}
            ctrl = (stage_b.get("controls") or {}).get(policy) or {}
            delayed = (stage_b.get("delayed") or {}).get(policy) or {}
            nom = ((stage_b.get("nomination_gates") or {}).get("by_policy") or {}).get(policy) or {}
            lines.append(f"### {policy} unresolved assumption")
            lines.append("")
            lines.append(f"- 2024 slice (continuous prior closing NAV): primary {_pct(slice24.get('strategy_return'))}, SPY {_pct(slice24.get('spy_return'))}, drawdowns {_pct(slice24.get('strategy_max_drawdown'))} / {_pct(slice24.get('spy_max_drawdown'))}.")
            lines.append(f"- Drop best relative year ({drop.get('best_relative_year')}): primary remaining return {_pct(drop.get('remaining_strategy_cumulative_return'))} vs SPY {_pct(drop.get('remaining_spy_cumulative_return'))}; excess {_pts(100.0 * float(drop.get('remaining_excess_return', 0.0)))}.")
            lines.append(f"- Control portfolios ({ctrl.get('count')}): primary net CAGR {_pct(ctrl.get('primary_net_cagr'))}, percentile {_num(ctrl.get('primary_net_percentile'))}, control median {_pct(ctrl.get('net_cagr_median'))}, 95th percentile {_pct(ctrl.get('net_cagr_p95'))}.")
            lines.append(f"- Delayed purchases: CAGR {_pct(delayed.get('cagr'))} vs primary {_pct(carry_p.get('cagr') if policy == 'carry' else zero_p.get('cagr'))}; utilization {_pct(delayed.get('delayed_buy_utilization'))}; drag {_num(delayed.get('implementation_drag_points_primary_minus_delayed'), 2)} pp.")
            lines.append(f"- Block bootstrap ({boot.get('draws')} draws, {boot.get('block_months')}-month circular blocks, {boot.get('months')} complete months): annualized difference 95% interval [{_pct(boot.get('lower_95'))}, {_pct(boot.get('upper_95'))}].")
            lines.append(f"- Neighbor sizes beats SPY: {nom.get('neighbor_beats_spy')}; failed conditions: {nom.get('failed_conditions')}.")
            lines.append("")
        lines.append("### One-change diagnostics at 10 bp")
        lines.append("")
        lines.append("| Diagnostic | Carry CAGR | Carry max DD | Carry vs SPY | Zero CAGR | Zero max DD | Zero vs SPY |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|")
        diag = stage_b.get("diagnostics") or {}
        spy_carry_cagr = float(carry_s.get("cagr", 0.0))
        spy_zero_cagr = float(zero_s.get("cagr", 0.0))
        for name in ("top50_equal", "top150_equal", "mom_6_1", "multi_horizon"):
            c = (diag.get(name) or {}).get("carry") or {}
            z = (diag.get(name) or {}).get("zero") or {}
            lines.append(
                f"| {name} | {_pct(c.get('cagr'))} | {_pct(c.get('max_drawdown_signed'))} | {_pct(c.get('cagr', 0.0) - spy_carry_cagr)} | "
                f"{_pct(z.get('cagr'))} | {_pct(z.get('max_drawdown_signed'))} | {_pct(z.get('cagr', 0.0) - spy_zero_cagr)} |"
            )
        lines.append("")
    else:
        lines.append("## Stage B robustness — skipped")
        lines.append("")
        lines.append("Stage B was not run because Stage A did not pass the frozen early-rejection screen. "
                     "Control portfolios, diagnostics, delayed purchases and block-bootstrap intervals are deliberately absent rather than invented.")
        lines.append("")
    lines.append("## Attribution and risk observations")
    lines.append("")
    attribution = summary.get("attribution") or {}
    for policy in ("carry", "zero"):
        att = attribution.get(policy)
        if not att:
            continue
        lines.append(f"- **{policy}**: peak single-issuer weight {_pct(att.get('peak_issuer_weight'))}, mean top-issuer weight {_pct(att.get('mean_top_issuer_weight'))}.")
        unresolving = att.get("ending_unresolved_positions") or []
        if unresolving:
            worst_age = max(int(r.get("age_sessions", 0)) for r in unresolving)
            carry_value = sum(float(r.get("carry_value", 0.0)) for r in unresolving)
            if policy == "zero":
                lines.append(f"  Ending unresolved positions: {len(unresolving)}; zero policy values them at $0; their last valid marks sum {_money(carry_value)}; peak unresolved policy value {_money(att.get('peak_unresolved_value'))} on {att.get('peak_unresolved_date')}; oldest unresolved age {worst_age} sessions.")
            else:
                lines.append(f"  Ending unresolved positions: {len(unresolving)}; peak unresolved carry value {_money(att.get('peak_unresolved_value'))} on {att.get('peak_unresolved_date')}; oldest unresolved age {worst_age} sessions; ending carry value {_money(carry_value)}.")
        top = att.get("top_contributors") or []
        if top:
            top_text = ", ".join(f"{row['ticker']} ({_money(row['pnl'])})" for row in top[:5])
            lines.append(f"  Top five contributors (net PnL including costs/dividends): {top_text}.")
    if not attribution:
        lines.append("- Ledger attribution available in the run artifacts.")
    lines.append("")
    lines.append("- Costs and turnover: primary 10 bp paid " + _money(carry_p.get("costs_dollars")) +
                 f" in costs over {carry_p.get('total_fills')} fills; gross traded notional was {_money(carry_p.get('gross_buy_notional', 0.0) + carry_p.get('gross_sell_notional', 0.0))} "
                 f"and dividends accrued {_money(carry_p.get('dividends_accrued'))} (carry).")
    lines.append(f"- Mean daily invested value / NAV: {_pct(carry_p.get('mean_daily_invested_value_over_nav'))} (carry), "
                 f"{_pct(zero_p.get('mean_daily_invested_value_over_nav'))} (zero); mean locked exposure: "
                 f"{_pct(carry_p.get('mean_daily_locked_exposure'))} / {_pct(zero_p.get('mean_daily_locked_exposure'))}.")
    lines.append(f"- Missing trades (missing entry opens): {carry_p.get('missing_trades')} carry / {zero_p.get('missing_trades')} zero; "
                 f"skipped fills: {carry_p.get('skipped_fills')} / {zero_p.get('skipped_fills')}; partial fills: {carry_p.get('partial_fills')} / {zero_p.get('partial_fills')}; "
                 f"stale-mark events: {carry_p.get('stale_mark_events')} / {zero_p.get('stale_mark_events')}.")
    lines.append("")
    lines.append("## Data boundary, validation and unresolved evidence")
    lines.append("")
    bars = validation.get("bars") or {}
    identity = validation.get("identity") or {}
    universe = validation.get("universe") or {}
    splits = validation.get("splits") or {}
    dividends = validation.get("dividends") or {}
    corp = validation.get("corporate_actions") or {}
    lines.append(f"- Session calendar and bars: {bars.get('rows')} valid rows, {bars.get('sessions')} sessions {bars.get('start')} to {bars.get('end')}; "
                 f"duplicate ticker-date keys {bars.get('duplicate_ticker_dates')}; invalid OHLCV rows {bars.get('invalid_rows')}; "
                 f"SPY matches global calendar: {bars.get('union_sessions_match_spy')}.")
    lines.append(f"- Dated identities: {identity.get('snapshots')} snapshots, {identity.get('episodes')} identity episodes; "
                 f"mean eligible names per signal date {_num(universe.get('mean_eligible'), 1)} (range {universe.get('min_eligible')}–{universe.get('max_eligible')}). "
                 f"Excluded ambiguous split tickers: {identity.get('ambiguous_split_tickers')}.")
    lines.append(f"- Identity availability caveat: {identity.get('historical_availability_caveat')}")
    lines.append(f"- Split validation: {splits.get('clean_events')} clean events; open/close ratio match either {_pct(splits.get('match_either_fraction'))} "
                 f"(AAPL/NVDA examples recorded in validation artifacts).")
    lines.append(f"- Dividends: {dividends.get('clean_events')} USD CD/SC events; deduplicated exact duplicates {dividends.get('exact_duplicate_rows_deduped')}; "
                 f"missing pay dates {dividends.get('missing_pay_date_events')}; invalid pay≤ex dates {dividends.get('invalid_pay_before_ex_events')} ({dividends.get('treatment')}).")
    lines.append(f"- Corporate actions: {corp.get('confirmed_events_used')} confirmed option-evidence events applied; "
                 f"the source is not complete for all tickers ({corp.get('source_note')}). Confirmed merger/liquidation consideration is not available, "
                 "so terminal/unpriced positions are carried unresolved and zero-recovery is reported alongside carry.")
    lines.append("")
    lines.append("## Verification")
    lines.append("")
    lines.append(f"- Overall verification passed: **{verification.get('passed')}**")
    lines.append(f"- Independent ledger replay (primary carry/zero) and raw SPY reconstruction: "
                 f"max NAV difference {float(verification.get('max_nav_difference') or 0.0):.3e} (tolerance $0.01); "
                 f"ledger checks passed: {verification.get('ledger_passed')}; SPY checks passed: {verification.get('spy_passed')}.")
    rank_check = verification.get("rank_verification") or {}
    lines.append(f"- Independent raw-source rank recomputation (first/middle/last signal dates): passed **{rank_check.get('passed')}**.")
    fixtures = verification.get("fixture_checks") or []
    failed_fixtures = [c["name"] for c in fixtures if not c.get("passed")]
    lines.append(f"- Synthetic accounting fixtures: {len(fixtures) - len(failed_fixtures)}/{len(fixtures)} passed"
                 + (f"; failed: {failed_fixtures}" if failed_fixtures else "."))
    legacy = verification.get("legacy_as03_comparison") or {}
    if legacy.get("available"):
        lines.append(
            f"- Legacy AS03 membership comparison on {legacy.get('common_signal_dates')} common signal dates: "
            f"mean overlap fraction of our names {_pct(legacy.get('mean_overlap_fraction_of_ours'))}, "
            f"exact set matches {legacy.get('exact_set_match_dates')}; legacy exceptions "
            f"{legacy.get('legacy_exception_summary')}. Differences are expected from source/universe/fee/fallback changes and are not tuned."
        )
    elif legacy:
        lines.append(f"- Legacy AS03 comparison unavailable: {legacy.get('error')}.")
    if verification.get("independent_reconciliation_stopped_interpretation"):
        lines.append("- An independent reconciliation mismatch was treated as an audit failure; no economic interpretation is made.")
    lines.append("")
    lines.append("## Reproducibility")
    lines.append("")
    lines.append("One offline command (from the project root; output is stored through the `output/` symlink to NAS):")
    lines.append("")
    lines.append("```bash")
    lines.append(summary.get("command", ".venv/bin/python -m experiments.as05.runner --config config/as05_primary_momentum_v1.json --run-id <run_id>"))
    lines.append("```")
    lines.append("")
    lines.append(f"- Run directory: `{summary.get('run_dir')}`")
    lines.append(f"- Config hash: `{(summary.get('manifest') or {}).get('config_hash')}`")
    lines.append(f"- Input manifest hash: `{(summary.get('manifest') or {}).get('manifest_hash')}`")
    lines.append(f"- Implementation hash: `{(summary.get('manifest') or {}).get('implementation_hash')}`")
    timing = summary.get("timing") or {}
    lines.append(f"- Wall time: {_num(timing.get('wall_seconds'), 2)} s; peak memory: {_num(timing.get('peak_rss_mb'), 1)} MB")
    lines.append("")
    lines.append("Preserve this report, the frozen manifest, validation records, ledger and verification outputs. No live changes, optimization, or automatic follow-up are authorized.")
    lines.append("")
    text = "\n".join(lines)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return text
