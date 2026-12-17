"""Independent replay of corrected fills/actions to one-cent daily NAV."""
from __future__ import annotations

from datetime import date
import math
import re
from typing import Any, Mapping

import numpy as np
import polars as pl


def _finite_positive(v: float) -> bool:
    return bool(np.isfinite(v) and v > 0.0)


def _detail_float(detail: str, key: str) -> float | None:
    m = re.search(rf"(?:^|;){re.escape(key)}=([^;]+)", detail or "")
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def reconcile_corrected_ledger(
    market: Any,
    fills: pl.DataFrame,
    actions: pl.DataFrame,
    *,
    start_session: int,
    end_session: int,
    starting_capital: float,
    cost_bps: float,
    expected_nav_carry: np.ndarray,
    expected_nav_stress: np.ndarray | None = None,
) -> dict[str, Any]:
    """Replay exported fills and corporate actions with separate accounting code."""
    cost_rate = float(cost_bps) / 10_000.0
    tol_qty = 1e-12
    cash = float(starting_capital)
    shares: dict[int, float] = {}
    receivables: dict[int, float] = {}
    next_rid = -1
    last_mark: dict[int, float] = {}
    fills_by_session: dict[int, list[dict[str, Any]]] = {}
    actions_by_session: dict[int, list[dict[str, Any]]] = {}
    for r in actions.to_dicts():
        actions_by_session.setdefault(int(r["session_index"]), []).append(r)
    for r in fills.to_dicts():
        fills_by_session.setdefault(int(r["session_index"]), []).append(r)
    issues: list[str] = []
    nav_rows: list[float] = []
    stress_rows: list[float] = []
    max_diff_carry = 0.0
    max_diff_stress = 0.0
    for t in range(start_session, end_session + 1):
        for row in actions_by_session.get(t, []):
            et = row["event_type"]
            asset = int(row["asset_id"])
            detail = row.get("detail") or ""
            qty_event = float(row.get("quantity") or 0.0)
            if et == "split":
                old_qty = _detail_float(detail, "old_quantity")
                ratio = _detail_float(detail, "ratio")
                if ratio is None:
                    ratio = (qty_event / old_qty) if old_qty else None
                cur = shares.get(asset, 0.0)
                if old_qty is not None and abs(cur - old_qty) > max(1e-5, abs(old_qty) * 1e-8):
                    issues.append(f"split old quantity mismatch t={t} asset={asset}")
                if ratio is None:
                    issues.append(f"split ratio missing t={t} asset={asset}")
                else:
                    shares[asset] = cur * ratio
                    if asset in last_mark:
                        last_mark[asset] /= ratio
            elif et == "spinoff_parent_reverse_split":
                old_qty = _detail_float(detail, "old_quantity")
                mult = _detail_float(detail, "multiplier")
                cur = shares.get(asset, 0.0)
                if old_qty is not None and abs(cur - old_qty) > max(1e-5, abs(old_qty) * 1e-8):
                    issues.append(f"spinoff parent qty mismatch t={t} asset={asset}")
                if mult is not None:
                    shares[asset] = cur * mult
                    if asset in last_mark:
                        last_mark[asset] /= mult
            elif et == "spinoff_child":
                parent = _detail_float(detail, "parent_asset")
                per_share = _detail_float(detail, "per_share")
                if parent is not None and per_share is not None:
                    parent_qty = shares.get(int(parent), 0.0)
                    child_qty = parent_qty * per_share
                    if abs(child_qty - qty_event) > max(1e-5, abs(qty_event) * 1e-8):
                        issues.append(f"spinoff child qty mismatch t={t} asset={asset}")
                    shares[asset] = shares.get(asset, 0.0) + child_qty
                    last_mark.setdefault(asset, 0.0)
            elif et == "dividend_accrual":
                per_share = _detail_float(detail, "per_share")
                cur = shares.get(asset, 0.0)
                if abs(cur - qty_event) > max(1e-5, abs(qty_event) * 1e-8):
                    issues.append(f"dividend entitlement mismatch t={t} asset={asset}")
                expected_amt = cur * (per_share or 0.0)
                amount = float(row.get("amount") or 0.0)
                if abs(expected_amt - amount) > max(1e-5, abs(amount) * 1e-8):
                    issues.append(f"dividend amount mismatch t={t} asset={asset}")
                rid = row.get("receivable_id")
                if rid is None:
                    rid = next_rid; next_rid -= 1
                receivables[int(rid)] = amount
            elif et in {"receivable_payment", "dividend_payment"}:
                rid = row.get("receivable_id")
                amount = float(row.get("amount") or 0.0)
                if rid is not None and int(rid) in receivables:
                    rec = receivables.pop(int(rid))
                    if abs(rec - amount) > max(1e-5, abs(amount) * 1e-8):
                        issues.append(f"receivable payment amount mismatch t={t} rid={rid}")
                elif rid is not None:
                    issues.append(f"payment without accrual t={t} rid={rid}")
                cash += amount
            elif et == "cash_acquisition_claim":
                amount = float(row.get("amount") or 0.0)
                rid = row.get("receivable_id")
                if rid is None:
                    rid = next_rid; next_rid -= 1
                receivables[int(rid)] = amount
                if asset in shares:
                    shares.pop(asset, None)
                    last_mark.pop(asset, None)
            elif et == "stock_acquisition_conversion":
                existing = _detail_float(detail, "existing_new") or 0.0
                new_asset = _detail_float(detail, "new_asset")
                if new_asset is not None:
                    new_asset = int(new_asset)
                    shares.pop(asset, None)
                    last_mark.pop(asset, None)
                    shares[new_asset] = existing + float(row.get("amount") or 0.0)
                    last_mark.setdefault(new_asset, 0.0)
            elif et == "extinguishment":
                shares.pop(asset, None)
                last_mark.pop(asset, None)
            elif et == "hypothetical_settlement":
                cash += float(row.get("amount") or 0.0)
                shares.pop(asset, None)
                last_mark.pop(asset, None)
        for row in fills_by_session.get(t, []):
            asset = int(row["asset_id"])
            side = row["side"]
            qty = float(row["quantity"])
            price = float(row["price"])
            notional = float(row["notional"])
            fee = float(row["fee"])
            if abs(notional - qty * price) > max(1e-5, abs(notional) * 1e-9):
                issues.append(f"fill notional mismatch t={t} asset={asset}")
            if abs(fee - notional * cost_rate) > max(1e-5, max(abs(notional), 1.0) * 1e-9):
                issues.append(f"fill fee mismatch t={t} asset={asset}")
            execution = row["execution"]
            if execution == "open":
                if t >= len(market.sessions) or not _finite_positive(float(market.opens[asset, t])) or abs(float(market.opens[asset, t]) - price) > 1e-8:
                    issues.append(f"fill price not raw open t={t} asset={asset}")
            elif execution == "close":
                if t >= len(market.sessions) or not _finite_positive(float(market.closes[asset, t])) or abs(float(market.closes[asset, t]) - price) > 1e-8:
                    issues.append(f"fill price not raw close t={t} asset={asset}")
            if side == "buy":
                cash -= notional + fee
                shares[asset] = shares.get(asset, 0.0) + qty
                if asset not in last_mark:
                    last_mark[asset] = price
            else:
                cur = shares.get(asset, 0.0)
                if qty > cur + max(1e-5, cur * 1e-8):
                    issues.append(f"oversell t={t} asset={asset}")
                remaining = cur - qty
                if remaining <= tol_qty:
                    shares.pop(asset, None)
                    last_mark.pop(asset, None)
                else:
                    shares[asset] = remaining
                cash += notional - fee
            if cash < -1e-5:
                issues.append(f"negative reconstructed cash t={t}: {cash}")
        rec_total = float(sum(receivables.values()))
        carry_mv = 0.0
        stress_mv = 0.0
        for asset, qty in list(shares.items()):
            if _finite_positive(float(market.closes[asset, t])):
                price = float(market.closes[asset, t])
                last_mark[asset] = price
                carry_mv += qty * price
                stress_mv += qty * price
            else:
                carry_mv += qty * float(last_mark.get(asset, 0.0))
                # Stress marks missing-close recorded holdings at zero.
        nav_carry = cash + rec_total + carry_mv
        nav_stress = cash + rec_total + stress_mv
        nav_rows.append(float(nav_carry))
        stress_rows.append(float(nav_stress))
        exp_c = float(expected_nav_carry[t - start_session])
        diff_c = abs(nav_carry - exp_c)
        max_diff_carry = max(max_diff_carry, diff_c)
        if diff_c > 0.01:
            issues.append(f"carry NAV mismatch t={t}: {nav_carry:.6f} vs {exp_c:.6f}")
        if expected_nav_stress is not None:
            exp_s = float(expected_nav_stress[t - start_session])
            diff_s = abs(nav_stress - exp_s)
            max_diff_stress = max(max_diff_stress, diff_s)
            if diff_s > 0.01:
                issues.append(f"stress NAV mismatch t={t}: {nav_stress:.6f} vs {exp_s:.6f}")
    return {
        "passed": not issues,
        "days_compared": len(nav_rows),
        "max_abs_nav_difference_carry": float(max_diff_carry),
        "max_abs_nav_difference_stress": float(max_diff_stress),
        "issues": issues[:100],
    }
