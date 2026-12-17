"""Independent synthetic tests for base verification 01 (AS17/AS19/AS20)."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
import pytest

from experiments.base_verify_01.as20_verify import (
    EARLY_CLOSE_DATES, _assets_value_available, _cutoff_for_signal, _norm_cik,
    as20_status_from_unresolved, build_as20_signals, build_facts_panel,
    load_sec_facts_frame, regular_close_utc, signal_close_utc_original,
)
from experiments.base_verify_01.etf_analysis import remove_spell_targets
from experiments.base_verify_01.etf_verify import (
    account_metrics, build_as17_signals, compute_as19_close_state, month_end_sessions,
    schedule_from_monthly_state, schedule_from_opening_targets, series_metrics,
    simulate_etf_schedule, simulate_spy_reinvested, simulate_spy_single,
)

ET = ZoneInfo("America/New_York")


def _mini_raw():
    # Six sessions; ticker 0=A, ticker 1=SPY.
    sessions = [date(2021, 1, 4) + timedelta(days=i) for i in range(6)]
    # Use open=close chosen to make arithmetic obvious; day 0 signal, day 1 start.
    opens = np.array([[100.0, 100.0, 100.0, 100.0, 100.0, 100.0],
                      [400.0, 400.0, 400.0, 400.0, 400.0, 400.0]])
    closes = np.array([[100.0, 100.0, 100.0, 100.0, 100.0, 100.0],
                       [400.0, 400.0, 400.0, 400.0, 400.0, 400.0]])
    return {
        "sessions": sessions, "s_idx": {d: i for i, d in enumerate(sessions)},
        "tickers": ["A", "SPY"], "benchmark": "SPY", "A": 2, "T": 6,
        "opens": opens, "closes": closes,
        "splits_by_session": {}, "dividends_by_session": {},
        "tr_index": np.full((2, 6), 100.0),
    }


def test_initial_signal_sizes_from_prior_close_and_charges_fees():
    raw = _mini_raw()
    raw["closes"][0, 0] = 200.0  # signal close 200 -> target 500 shares
    raw["opens"][0, 1] = 100.0   # execution open 100
    sched = {raw["sessions"][0]: [(0, 1.0)]}
    res = simulate_etf_schedule(raw, sched, cost_bps=10.0, starting_capital=100000.0,
                                 start_date=raw["sessions"][1], end_date=raw["sessions"][4],
                                 record_details=True)
    buys = res["fills_df"].filter(pl.Series("side", ["buy"]) == "buy")
    assert res["fills_df"].filter(pl.col("side") == "buy")["quantity"][0] == pytest.approx(500.0)
    # 500 shares * $100 = $50,000 notional, $50 fee, $49,950 cash remains until final close.
    assert res["fills_df"].filter(pl.col("side") == "buy")["fee"][0] == pytest.approx(50.0)
    assert res["daily_cash"][0] == pytest.approx(49950.0)
    # Final liquidation at final close $100 with fee and cash -> 100000 - 100 = 99900.
    assert res["ending_nav"] == pytest.approx(99900.0)


def test_dividend_entitlement_split_and_zero_cash_interest():
    raw = _mini_raw()
    raw["dividends_by_session"] = {2: [{"asset_idx": 0, "cash_amount": 1.0, "pay_session": 3}]}
    raw["splits_by_session"] = {3: [(0, 2.0)]}
    raw["closes"][0, 3] = 50.0
    raw["opens"][0, 3] = 50.0
    raw["closes"][0, 4] = 50.0
    raw["opens"][0, 4] = 50.0
    sched = {raw["sessions"][0]: [(0, 1.0)]}
    res = simulate_etf_schedule(raw, sched, cost_bps=10.0, starting_capital=100000.0,
                                 start_date=raw["sessions"][1], end_date=raw["sessions"][4],
                                 record_details=True)
    # Target qty at $100 = 1000; buy scaled by 100000/(100100) => 999.000999 shares.
    qty0 = 100000.0 / (100.0 * 1.001)
    assert res["fills_df"].filter(pl.col("side") == "buy")["quantity"][0] == pytest.approx(qty0)
    # Dividend on ex-date 2 accrued on pre-open qty, paid day 3, split doubles shares day 3.
    assert res["dividends_accrued"] == pytest.approx(qty0 * 1.0)
    assert res["dividends_paid"] == pytest.approx(qty0 * 1.0)
    assert res["splits_applied"] == 1
    # All-cash account earns zero cash interest.
    cash_res = simulate_etf_schedule(raw, {}, cost_bps=10.0, starting_capital=100000.0,
                                     start_date=raw["sessions"][1], end_date=raw["sessions"][4])
    assert np.allclose(cash_res["daily_nav"], 100000.0)


def test_final_liquidation_and_opening_target_schedule():
    raw = _mini_raw()
    start, end = raw["sessions"][1], raw["sessions"][4]
    seq = np.array([1, 1, 0, 1])
    sched = schedule_from_opening_targets(raw["sessions"], 1, 4, seq, 0)
    assert raw["sessions"][0] in sched and raw["sessions"][2] in sched and raw["sessions"][3] in sched
    res = simulate_etf_schedule(raw, sched, cost_bps=0.0, starting_capital=100000.0,
                                 start_date=start, end_date=end, record_details=True)
    fills = res["fills_df"]
    assert fills.filter(pl.col("side") == "sell")["reason"].to_list()[0] == "rebalance"
    assert fills.filter(pl.col("side") == "sell")["reason"].to_list()[-1] == "final_liquidation"
    with pytest.raises(ValueError):
        schedule_from_opening_targets(raw["sessions"], 1, 4, np.array([1, 1, 1]), 0)


def test_channel_state_boundaries_and_exclusion_of_current_bar():
    closes = np.full(130, 100.0)
    state = compute_as19_close_state(closes, 126, 63)
    assert state.sum() == 0
    # Equality with the 126-session high is not an entry.
    closes[126] = 100.0
    state = compute_as19_close_state(closes, 126, 63)
    assert state[126] == 0
    # Strictly above prior 126-session high enters.
    closes[126] = 101.0
    state = compute_as19_close_state(closes, 126, 63)
    assert state[126] == 1 and state[127] == 1
    # Equality with prior 63-session low does not exit; strict lower does.
    closes[128] = 100.0
    state = compute_as19_close_state(closes, 126, 63)
    assert state[128] == 1
    closes[128] = 99.0
    state = compute_as19_close_state(closes, 126, 63)
    assert state[128] == 0
    # Today's close changes only today's decision, not yesterday's action.
    closes2 = closes.copy(); closes2[127] = 1000.0
    assert compute_as19_close_state(closes2, 126, 63)[126] == 1


def test_remove_spell_targets_and_monthly_state_change_only():
    seq = np.array([1, 1, 0, 0, 0, 1, 1])
    assert remove_spell_targets(seq, 2, 5).tolist() == [1, 1, 1, 1, 1, 1, 1]
    assert remove_spell_targets(seq, 2, None).tolist() == [1, 1, 1, 1, 1, 1, 1]
    signals = [date(2020, 12, 31), date(2021, 1, 29), date(2021, 2, 26)]
    sched = schedule_from_monthly_state(signals, [1, 1, 0], 0)
    assert signals[0] in sched and signals[1] not in sched and signals[2] in sched
    assert sched[signals[0]] == [(0, 1.0)] and sched[signals[2]] == []


def test_spy_single_and_dividend_reinvested_accounting():
    raw = _mini_raw()
    raw["dividends_by_session"] = {2: [{"asset_idx": 1, "cash_amount": 1.0, "pay_session": 3}]}
    start, end = raw["sessions"][1], raw["sessions"][4]
    single = simulate_spy_single(raw, cost_bps=0.0, starting_capital=100000.0, start_date=start, end_date=end)
    # 250 shares at $400, $250 dividends accrued and paid, final sale $1000x? cash+div.
    assert single["dividends_accrued"] == pytest.approx(250.0)
    assert single["ending_nav"] == pytest.approx(100250.0)
    reinv = simulate_spy_reinvested(raw, cost_bps=0.0, starting_capital=100000.0, start_date=start, end_date=end)
    # Dividend paid on day 3 is reinvested at day 3 open ($400) -> 0.625 extra shares; final nav includes 250 + 0.625*400.
    assert reinv["ending_nav"] == pytest.approx(100250.0)


def test_series_metrics_drawdown_and_cagr():
    dates = [date(2021, 1, 4) + timedelta(days=i) for i in range(10)]
    nav = np.array([100000, 102000, 110000, 105000, 99000, 108000, 109000, 111000, 112000, 115000], dtype=float)
    m = series_metrics(nav, dates, 100000.0)
    assert m["ending_nav"] == 115000.0
    assert m["max_drawdown_signed"] == pytest.approx(99000.0 / 110000.0 - 1.0)
    assert m["cagr"] > 0


# ------------------------------------------------------------------ AS20 synthetic tests
def _fact_row(cik="0000000001", tag="NetIncomeLoss", ps="2020-01-01", pe="2020-03-31",
              kind="quarter", dur=91, value=100.0, accession="A1", form="10-Q",
              acceptance=datetime(2020, 5, 1, 20, 0, tzinfo=UTC), entity=None):
    return {
        "cik": cik, "accounting_entity_id": entity or cik, "taxonomy": "us-gaap", "tag": tag,
        "unit": "USD", "period_start": ps, "period_end": pe, "period_kind": kind,
        "duration_days": dur, "value": float(value), "accession": accession, "form": form,
        "filed": acceptance.date(), "acceptance_utc": acceptance, "fy": 2020, "fp": "Q1",
    }


def _five_quarter_rows(cik="0000000001", latest_value=150.0, base=100.0, acc_times=None):
    ends = [date(2019, 12, 31), date(2020, 3, 31), date(2020, 6, 30), date(2020, 9, 30), date(2020, 12, 31)]
    starts = [date(2019, 10, 1), date(2020, 1, 1), date(2020, 4, 1), date(2020, 7, 1), date(2020, 10, 1)]
    vals = [base, base, base, base, latest_value]
    if acc_times is None:
        acc_times = [datetime(2020, 2, 15, 21, 0, tzinfo=UTC), datetime(2020, 5, 1, 20, 0, tzinfo=UTC),
                     datetime(2020, 8, 1, 20, 0, tzinfo=UTC), datetime(2020, 11, 1, 20, 0, tzinfo=UTC),
                     datetime(2021, 2, 15, 21, 0, tzinfo=UTC)]
    rows = []
    for i, (ps, pe, val, acc) in enumerate(zip(starts, ends, vals, acc_times)):
        rows.append(_fact_row(cik=cik, ps=str(ps), pe=str(pe), kind="quarter",
                              dur=(pe - ps).days + 1, value=val,
                              accession=f"{cik}-Q{i}", acceptance=acc))
    # Assets at old quarter end (2019-12-31), accepted before cutoff.
    rows.append(_fact_row(cik=cik, tag="Assets", ps="2019-12-31", pe="2019-12-31", kind="instant",
                          dur=0, value=1_000_000.0, accession=f"{cik}-ASSET",
                          acceptance=datetime(2020, 2, 15, 20, 0, tzinfo=UTC)))
    return rows


def _stock_for_sessions(sessions):
    return {"sessions": sessions, "s_idx": {d: i for i, d in enumerate(sessions)}}


def _elig_one(signal_date, cik="0000999999", stable="S1", asset=1, ticker="TEST"):
    return pl.DataFrame([{"signal_date": signal_date, "asset_id": asset, "ticker": ticker,
                          "cik": cik, "stable_id": stable}], schema_overrides={
        "signal_date": pl.Date, "asset_id": pl.Int64, "ticker": pl.Utf8,
        "cik": pl.Utf8, "stable_id": pl.Utf8,
    })


def _panel_from_rows(rows, tmp_path, *, strict=True):
    # Write a temporary parquet facts directory and use the production loader path.
    d = Path(tmp_path) / f"facts_{strict}_{np.random.default_rng(1).integers(1e9)}"
    d.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows).write_parquet(d / "facts-000.parquet")
    (d / "manifest.json").write_text(json.dumps({"cutoff": "2026-12-04", "files": {}}))
    cfg = {"paths": {"sec_facts_dir": str(d)}, "as20": {
        "max_fiscal_quarter_age_days": 180, "min_valid_names": 500, "min_coverage": 0.50}}
    frame = load_sec_facts_frame(cfg)
    assert not frame["blockers"]
    return build_facts_panel(frame, strict_compat=strict)


def test_as20_half_day_and_timezone_close_conversion():
    # 2023-07-03 early close 13:00 EDT -> 17:00 UTC.
    assert regular_close_utc(date(2023, 7, 3)) == datetime(2023, 7, 3, 17, 0, tzinfo=UTC)
    # 2023-11-24 early close 13:00 EST -> 18:00 UTC.
    assert regular_close_utc(date(2023, 11, 24)) == datetime(2023, 11, 24, 18, 0, tzinfo=UTC)
    # Normal winter close 16:00 EST -> 21:00 UTC; summer 16:00 EDT -> 20:00 UTC.
    assert regular_close_utc(date(2021, 11, 24)) == datetime(2021, 11, 24, 21, 0, tzinfo=UTC)
    assert regular_close_utc(date(2023, 7, 5)) == datetime(2023, 7, 5, 20, 0, tzinfo=UTC)
    # Revised cutoff uses previous session's actual close; original uses signal-date 16:00.
    sessions = [date(2023, 11, 24), date(2023, 11, 27)]
    s_idx = {d: i for i, d in enumerate(sessions)}
    cut_rev, prev = _cutoff_for_signal(sessions[1], sessions, s_idx, mode="revised")
    assert prev == sessions[0]
    assert cut_rev == datetime(2023, 11, 24, 18, 0, tzinfo=UTC)
    cut_orig, _ = _cutoff_for_signal(sessions[1], sessions, s_idx, mode="original")
    assert cut_orig == datetime(2023, 11, 27, 21, 0, tzinfo=UTC)


def test_as20_strict_before_previous_close_and_half_day_availability(tmp_path):
    sessions = [date(2023, 11, 24), date(2023, 11, 27)]  # prev is 2023-11-24 early close 13:00 EST
    stock = _stock_for_sessions(sessions)
    signal_date = sessions[1]
    cfg = {"paths": {"sec_facts_dir": str(tmp_path)}, "as20": {
        "max_fiscal_quarter_age_days": 180, "min_valid_names": 500, "min_coverage": 0.50}}
    elig = _elig_one(signal_date)
    # Latest quarter accepted 12:30 ET on early-close day -> before 13:00 close, available.
    acc_ok = datetime(2023, 11, 24, 17, 30, tzinfo=UTC)
    acc_late = datetime(2023, 11, 24, 18, 30, tzinfo=UTC)
    # Shift the five quarterly period ends near the 2023 signal.
    rows_ok = _five_quarter_rows(cik="0000999999", latest_value=150.0, acc_times=[
        datetime(2023, 2, 15, 21, 0, tzinfo=UTC), datetime(2023, 5, 1, 20, 0, tzinfo=UTC),
        datetime(2023, 8, 1, 20, 0, tzinfo=UTC), datetime(2023, 11, 1, 20, 0, tzinfo=UTC), acc_ok])
    # Move periods to 2023 so 180-day age check passes; easiest regenerate dates directly.
    def rows_2023(latest_acc):
        ends = [date(2022, 12, 31), date(2023, 3, 31), date(2023, 6, 30), date(2023, 9, 30), date(2023, 12, 31)]
        starts = [date(2022, 10, 1), date(2023, 1, 1), date(2023, 4, 1), date(2023, 7, 1), date(2023, 10, 1)]
        # Latest period end must be <= signal date (2023-11-27); use Q3 2023 as latest and Q3 2022 as old.
        ends = [date(2022, 9, 30), date(2022, 12, 31), date(2023, 3, 31), date(2023, 6, 30), date(2023, 9, 30)]
        starts = [date(2022, 7, 1), date(2022, 10, 1), date(2023, 1, 1), date(2023, 4, 1), date(2023, 7, 1)]
        accs = [datetime(2022, 11, 1, 20, 0, tzinfo=UTC), datetime(2023, 2, 1, 21, 0, tzinfo=UTC),
                datetime(2023, 5, 1, 20, 0, tzinfo=UTC), datetime(2023, 8, 1, 20, 0, tzinfo=UTC), latest_acc]
        rows = []
        for i, (ps, pe, acc) in enumerate(zip(starts, ends, accs)):
            rows.append(_fact_row(cik="0000999999", ps=str(ps), pe=str(pe), kind="quarter",
                                  dur=(pe - ps).days + 1, value=150.0 if i == 4 else 100.0,
                                  accession=f"Q{i}", acceptance=acc))
        rows.append(_fact_row(cik="0000999999", tag="Assets", ps="2022-09-30", pe="2022-09-30",
                              kind="instant", dur=0, value=1_000_000.0, accession="ASSET",
                              acceptance=datetime(2022, 11, 1, 20, 0, tzinfo=UTC)))
        return rows
    # Both accepted before cutoff and after; only the strict pre-cutoff one is visible.
    panel_ok = _panel_from_rows(rows_2023(acc_ok), tmp_path, strict=True)
    panel_late = _panel_from_rows(rows_2023(acc_late), tmp_path, strict=True)
    out_ok = build_as20_signals(stock, elig, panel_ok, cfg, mode="revised")
    out_late = build_as20_signals(stock, elig, panel_late, cfg, mode="revised")
    assert out_ok["schedule"][signal_date] == [1]
    assert out_late["schedule"][signal_date] == []
    # Exact equality with cutoff is excluded (strictly before).
    panel_eq = _panel_from_rows(rows_2023(datetime(2023, 11, 24, 18, 0, tzinfo=UTC)), tmp_path, strict=True)
    out_eq = build_as20_signals(stock, elig, panel_eq, cfg, mode="revised")
    assert out_eq["schedule"][signal_date] == []


def test_as20_amendments_duplicates_and_missing_acceptance_filtered(tmp_path):
    d = Path(tmp_path) / "facts_dir"
    d.mkdir()
    base = _five_quarter_rows()
    # Add an amendment with a huge value (must be excluded) and a duplicate with missing acceptance.
    amend = _fact_row(ps="2020-10-01", pe="2020-12-31", kind="quarter", value=9_999_999.0,
                      accession="AMD", form="10-Q/A", acceptance=datetime(2021, 2, 15, 21, 0, tzinfo=UTC))
    dup = dict(base[0]); dup["acceptance_utc"] = None; dup["value"] = 123.0
    rows = base + [amend, dup]
    pl.DataFrame(rows).write_parquet(d / "facts-000.parquet")
    (d / "manifest.json").write_text(json.dumps({"cutoff": "2026-12-04", "files": {}}))
    cfg = {"paths": {"sec_facts_dir": str(d)}, "as20": {
        "max_fiscal_quarter_age_days": 180, "min_valid_names": 500, "min_coverage": 0.50}}
    frame = load_sec_facts_frame(cfg)
    assert frame["missing_acceptance_dropped"] == 1
    assert frame["forms_seen"]["10-Q/A"] == 1
    assert frame["filtered_original_rows"] == 6  # 5 quarters + 1 asset
    panel = build_facts_panel(frame, strict_compat=True)
    # Amended huge value never entered the panel.
    q = panel["quarters_by_cik"]["0000000001"][date(2020, 12, 31)]
    assert q["value"] == 150.0 and q["accession"] != "AMD"


def test_as20_fiscal_quarter_compatibility_q4_derivation_and_age(tmp_path):
    # Compatible annual minus three original quarters derives Q4; incompatible annual is not derived.
    rows = []
    # 2019 quarters (Q1-Q4 direct) so year-ago old exists for 2020 Q4 later.
    for i, (ps, pe) in enumerate([("2019-01-01", "2019-03-31"), ("2019-04-01", "2019-06-30"),
                                   ("2019-07-01", "2019-09-30"), ("2019-10-01", "2019-12-31")]):
        rows.append(_fact_row(ps=ps, pe=pe, kind="quarter", dur=(date.fromisoformat(pe) - date.fromisoformat(ps)).days + 1,
                              value=50.0, accession=f"19Q{i+1}", acceptance=datetime(2020, 2, 1, 20, 0, tzinfo=UTC)))
    # 2020 Q1-Q3 direct; Q4 derived from annual (annual 2020 = 400, Q1-Q3 = 100 each -> Q4 = 100).
    for i, (ps, pe) in enumerate([("2020-01-01", "2020-03-31"), ("2020-04-01", "2020-06-30"),
                                   ("2020-07-01", "2020-09-30")]):
        rows.append(_fact_row(ps=ps, pe=pe, kind="quarter", dur=(date.fromisoformat(pe) - date.fromisoformat(ps)).days + 1,
                              value=100.0, accession=f"20Q{i+1}", acceptance=datetime(2020, 11, 1, 20, 0, tzinfo=UTC)))
    rows.append(_fact_row(ps="2020-01-01", pe="2020-12-31", kind="annual", dur=366, value=400.0,
                          accession="20ANN", form="10-K", acceptance=datetime(2021, 2, 15, 21, 0, tzinfo=UTC)))
    # Incompatible annual with only a 2-quarter span should not derive.
    rows.append(_fact_row(cik="0000000002", ps="2020-10-01", pe="2020-12-31", kind="annual", dur=92, value=999.0,
                          accession="BADANN", form="10-K", acceptance=datetime(2021, 2, 15, 21, 0, tzinfo=UTC)))
    rows.append(_fact_row(cik="0000000002", ps="2020-07-01", pe="2020-09-30", kind="quarter", dur=92, value=10.0,
                          accession="BADQ", acceptance=datetime(2020, 11, 1, 20, 0, tzinfo=UTC)))
    # Asset at old quarter end 2019-12-31.
    rows.append(_fact_row(tag="Assets", ps="2019-12-31", pe="2019-12-31", kind="instant", dur=0, value=1_000_000.0,
                          accession="ASSET", acceptance=datetime(2020, 2, 15, 20, 0, tzinfo=UTC)))
    # Incompatible direct quarter (duration 200 days) must be dropped in strict panel.
    rows.append(_fact_row(cik="0000000003", ps="2020-01-01", pe="2020-07-19", kind="quarter", dur=200, value=1.0,
                          accession="LONGQ", acceptance=datetime(2020, 8, 1, 20, 0, tzinfo=UTC)))
    panel = _panel_from_rows(rows, tmp_path, strict=True)
    q4 = panel["quarters_by_cik"]["0000000001"][date(2020, 12, 31)]
    assert q4["derived_q4"] is True and q4["value"] == pytest.approx(100.0)
    assert date(2020, 12, 31) not in panel["quarters_by_cik"].get("0000000002", {})
    assert date(2020, 7, 19) not in panel["quarters_by_cik"].get("0000000003", {})
    # 180-day max age check: latest 2020-12-31 accepted 2021-02-15.
    sessions = [date(2021, 6, 29), date(2021, 6, 30), date(2021, 7, 1), date(2021, 7, 2)]
    # Use signal dates just inside/outside 180 days from 2020-12-31 (age 180 on 2021-06-29).
    stock = _stock_for_sessions([date(2021, 6, 28), date(2021, 6, 29), date(2021, 7, 1), date(2021, 7, 2)])
    cfg = {"paths": {"sec_facts_dir": str(tmp_path)}, "as20": {
        "max_fiscal_quarter_age_days": 180, "min_valid_names": 500, "min_coverage": 0.50}}
    elig_in = _elig_one(date(2021, 6, 29), cik="0000000001")
    elig_out = _elig_one(date(2021, 7, 1), cik="0000000001")
    out_in = build_as20_signals(stock, elig_in, panel, cfg, mode="revised")
    out_out = build_as20_signals(stock, elig_out, panel, cfg, mode="revised")
    assert out_in["schedule"][date(2021, 6, 29)] == [1]  # age 180 allowed
    assert out_out["schedule"][date(2021, 7, 1)] == []     # age 182 rejected


def test_as20_future_mutation_does_not_change_ranks_and_original_nan_bug(tmp_path):
    # Panel A: valid CIK + missing-facts CIK. Valid score (150-100)/1e6 = 0.00005.
    rows = _five_quarter_rows(cik="0000000001", latest_value=150.0, base=100.0)
    panel = _panel_from_rows(rows, tmp_path / "base", strict=True)
    sessions = [date(2021, 2, 25), date(2021, 2, 26)]
    stock = _stock_for_sessions(sessions)
    elig = pl.DataFrame([
        {"signal_date": sessions[1], "asset_id": 1, "ticker": "VALID", "cik": "0000000001", "stable_id": "A"},
        {"signal_date": sessions[1], "asset_id": 2, "ticker": "MISSING", "cik": "0000000002", "stable_id": "B"},
    ], schema_overrides={"signal_date": pl.Date, "asset_id": pl.Int64, "ticker": pl.Utf8, "cik": pl.Utf8, "stable_id": pl.Utf8})
    cfg = {"paths": {"sec_facts_dir": str(tmp_path)}, "as20": {
        "max_fiscal_quarter_age_days": 180, "min_valid_names": 500, "min_coverage": 50.0}}
    cfg["as20"]["min_coverage"] = 0.50
    revised = build_as20_signals(stock, elig, panel, cfg, mode="revised")
    assert revised["schedule"][sessions[1]] == [1]
    # Original implementation's NaN descending sort places the invalid name first.
    original = build_as20_signals(stock, elig, panel, cfg, mode="original")
    assert original["schedule"][sessions[1]][0] == 2
    assert original["valid_meta_by_date"][sessions[1]].keys() == {1}
    # Future mutation: add a later-accepted original 10-Q restatement of the same period with a huge value.
    d = Path(tmp_path) / "future"
    d.mkdir(parents=True, exist_ok=True)
    future_row = _fact_row(cik="0000000001", ps="2020-10-01", pe="2020-12-31", kind="quarter", dur=92,
                           value=9999999.0, accession="FUTURE", form="10-Q",
                           acceptance=datetime(2021, 5, 1, 20, 0, tzinfo=UTC))
    all_rows = rows + [future_row]
    pl.DataFrame(all_rows).write_parquet(d / "facts-000.parquet")
    (d / "manifest.json").write_text(json.dumps({"cutoff": "2026-12-04", "files": {}}))
    frame2 = load_sec_facts_frame({"paths": {"sec_facts_dir": str(d)}})
    panel2 = build_facts_panel(frame2, strict_compat=True)
    revised2 = build_as20_signals(stock, elig, panel2, cfg, mode="revised")
    assert revised2["schedule"][sessions[1]] == revised["schedule"][sessions[1]]
    q = panel2["quarters_by_cik"]["0000000001"][date(2020, 12, 31)]
    assert q["value"] == 150.0  # earlier as-filed original preserved, later mutation ignored


def test_as20_status_preserves_data_limited_if_either_tolerance_fails():
    assert as20_status_from_unresolved(0.02, 0.001) == "DATA_LIMITED"
    assert as20_status_from_unresolved(0.001, 0.02) == "DATA_LIMITED"
    assert as20_status_from_unresolved(0.001, 0.001) == "VERIFIED_REPLAY"
    assert _norm_cik("123") == "0000000123"
    assert _norm_cik("abc") is None
