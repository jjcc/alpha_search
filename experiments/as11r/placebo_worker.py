"""Fork-worker globals and deterministic placebo path runner."""
from __future__ import annotations

from datetime import date
from typing import Any, Mapping

import numpy as np

_G: dict[str, Any] = {}


def init_worker_globals(*, stock: Mapping[str, Any], control_map: Mapping[int, list[int]],
                        primary_map: Mapping[int, list[int]], start_date: str, end_date: str,
                        holding_sessions: int, cost_bps: float, starting_capital: float,
                        max_slots: int, slot_weight: float) -> None:
    _G.clear()
    _G.update({
        "stock": stock, "control_map": control_map, "primary_map": primary_map,
        "start_date": date.fromisoformat(start_date), "end_date": date.fromisoformat(end_date),
        "holding_sessions": int(holding_sessions), "cost_bps": float(cost_bps),
        "starting_capital": float(starting_capital), "max_slots": int(max_slots),
        "slot_weight": float(slot_weight),
        "primary_dates": sorted(int(t) for t, lst in primary_map.items() if len(lst) > 0),
    })


def draw_placebo_schedule(seed: int, primary_map: Mapping[int, list[int]],
                          control_map: Mapping[int, list[int]]) -> dict[int, list[int]]:
    """Draw same signal count per date uniformly without replacement from unfiltered set."""
    rng = np.random.default_rng(int(seed))
    schedule: dict[int, list[int]] = {}
    for t in sorted(int(t) for t, lst in primary_map.items() if len(lst) > 0):
        n = len(primary_map[t])
        ctrl = control_map.get(t, [])
        if n > len(ctrl):
            raise RuntimeError(f"seed {seed} date {t}: primary count {n} > unfiltered count {len(ctrl)}")
        chosen = rng.choice(len(ctrl), size=n, replace=False)
        selected = [int(ctrl[int(i)]) for i in sorted(chosen.tolist())]  # preserve original decline ranking
        if selected:
            schedule[t] = selected
    return schedule


def run_one_seed(seed: int) -> dict[str, Any]:
    from experiments.base08_20.event_engine import simulate_daily_events
    from experiments.base08_20.metrics import compute_account_metrics
    stock = _G["stock"]; control_map = _G["control_map"]; primary_map = _G["primary_map"]
    schedule = draw_placebo_schedule(seed, primary_map, control_map)
    res = simulate_daily_events(
        stock, schedule, holding_sessions=_G["holding_sessions"], cost_bps=_G["cost_bps"],
        starting_capital=_G["starting_capital"], max_slots=_G["max_slots"],
        slot_weight=_G["slot_weight"], start_date=_G["start_date"], end_date=_G["end_date"],
        record_details=False, label=f"AS11_placebo_{seed}",
    )
    m = compute_account_metrics(res, starting_capital=_G["starting_capital"])
    return {
        "seed": int(seed),
        "ending_nav": float(m["ending_nav"]), "cagr": float(m["cagr"]),
        "max_drawdown_signed": float(m["max_drawdown_signed"]),
        "max_drawdown_abs": float(m["max_drawdown_abs"]),
        "ending_nav_stress_zero": float(m["ending_nav_stress_zero"]),
        "cagr_stress_zero": float(m["cagr_stress_zero"]),
        "max_drawdown_abs_stress_zero": float(m["max_drawdown_abs_stress_zero"]),
        "fills": int(res["fills"]), "buys": int(res["buys"]), "sells": int(res["sells"]),
        "filled_entries": int(res["filled"]), "signals": int(res["signals"]),
        "skipped_full": int(res["skipped_full"]), "skipped_held": int(res["skipped_held"]),
        "skipped_missing_open": int(res["skipped_missing_open"]),
        "skipped_insufficient_cash": int(res["skipped_insufficient_cash"]),
        "skipped_exit_past_end": int(res["skipped_exit_past_end"]),
        "mean_utilization": float(m["mean_utilization"]),
        "mean_utilization_excluding_locked": float(m.get("mean_utilization_excluding_locked", 0.0)),
        "mean_cash_fraction": float(m["mean_cash_fraction"]),
        "mean_positions": float(m["mean_positions"]),
        "annualized_traded_notional_over_mean_nav": float(m["annualized_traded_notional_over_mean_nav"]),
        "fees": float(m["fees"]), "dividends_accrued": float(m["dividends_accrued"]),
        "terminal_receivables": float(m["terminal_receivables"]),
        "ending_unresolved_fraction_of_nav": float(m["ending_unresolved_fraction_of_nav"]),
        "mean_unresolved_exposure": float(m["mean_unresolved_exposure"]),
    }
