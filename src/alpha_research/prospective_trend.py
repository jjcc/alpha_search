"""Guards and pure calculations for AlphaSearch04 prospective trend research.

This module intentionally has no historical backtest or broker path. It makes
the frozen readiness boundary executable before any future signal is admitted.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Any, Mapping, Sequence
from uuid import uuid4

import numpy as np


@dataclass(frozen=True)
class ExposureDecision:
    exposure: float
    estimated_annualized_volatility: float | None
    observations: int
    status: str


@dataclass(frozen=True)
class RebalanceDecision:
    equity_before_cost: float
    transaction_cost: float
    equity_after_cost: float
    traded_notional: float
    target_exposure: float
    actual_exposure: float
    cash: float
    shares: Mapping[str, float]
    missing_entries: tuple[str, ...]


@dataclass(frozen=True)
class DailyMark:
    equity: float
    risky_value: float
    cash: float
    actual_exposure: float


def _hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def volatility_scaled_exposure(
    portfolio_daily_returns: Sequence[float],
    *,
    lookback_sessions: int = 63,
    annualization_sessions: int = 252,
    target_annualized_volatility: float = 0.15,
    maximum_exposure: float = 1.0,
) -> ExposureDecision:
    """Return the frozen no-leverage exposure or a recorded cash decision."""
    if lookback_sessions < 2 or annualization_sessions <= 0:
        raise ValueError("lookback and annualization sessions must be positive")
    if not 0 < target_annualized_volatility or not 0 < maximum_exposure <= 1:
        raise ValueError("target volatility must be positive and maximum exposure in (0, 1]")
    values = np.asarray(portfolio_daily_returns, dtype=float)
    observations = int(values.size)
    if observations != lookback_sessions or not np.all(np.isfinite(values)):
        return ExposureDecision(0.0, None, observations, "cash_invalid_or_incomplete_history")
    estimated = float(np.std(values, ddof=1) * math.sqrt(annualization_sessions))
    if not math.isfinite(estimated) or estimated <= 0:
        return ExposureDecision(0.0, estimated if math.isfinite(estimated) else None, observations, "cash_nonpositive_volatility")
    exposure = min(maximum_exposure, target_annualized_volatility / estimated)
    return ExposureDecision(float(exposure), estimated, observations, "scaled")


def selected_basket_returns(
    close_history: Mapping[str, Sequence[float]],
    selected_tickers: Sequence[str],
    *,
    lookback_sessions: int = 63,
    split_multipliers: Mapping[str, Sequence[float]] | None = None,
) -> np.ndarray | None:
    """Build strict equal-weight basket returns from 64 exact-session closes.

    A missing ticker, session, or valid positive close invalidates the estimate.
    This is deliberately stricter than filling a discontinued name forward.
    """
    if lookback_sessions < 2 or not selected_tickers:
        return None
    histories: list[np.ndarray] = []
    required_closes = lookback_sessions + 1
    for ticker in selected_tickers:
        if ticker not in close_history:
            return None
        values = np.asarray(close_history[ticker], dtype=float)
        if values.size != required_closes or not np.all(np.isfinite(values)) or np.any(values <= 0):
            return None
        histories.append(values)
    matrix = np.vstack(histories)
    multipliers: list[np.ndarray] = []
    for ticker in selected_tickers:
        values = (
            np.ones(lookback_sessions, dtype=float)
            if split_multipliers is None or ticker not in split_multipliers
            else np.asarray(split_multipliers[ticker], dtype=float)
        )
        if values.size != lookback_sessions or not np.all(np.isfinite(values)) or np.any(values <= 0):
            return None
        multipliers.append(values)
    split_matrix = np.vstack(multipliers)
    returns = (matrix[:, 1:] * split_matrix) / matrix[:, :-1] - 1.0
    basket = np.mean(returns, axis=0)
    return basket if basket.size == lookback_sessions and np.all(np.isfinite(basket)) else None


def basket_exposure_decision(
    close_history: Mapping[str, Sequence[float]],
    selected_tickers: Sequence[str],
    *,
    lookback_sessions: int = 63,
    annualization_sessions: int = 252,
    target_annualized_volatility: float = 0.15,
    maximum_exposure: float = 1.0,
    split_multipliers: Mapping[str, Sequence[float]] | None = None,
) -> ExposureDecision:
    returns = selected_basket_returns(
        close_history,
        selected_tickers,
        lookback_sessions=lookback_sessions,
        split_multipliers=split_multipliers,
    )
    if returns is None:
        return ExposureDecision(0.0, None, 0, "cash_invalid_or_incomplete_basket_history")
    return volatility_scaled_exposure(
        returns,
        lookback_sessions=lookback_sessions,
        annualization_sessions=annualization_sessions,
        target_annualized_volatility=target_annualized_volatility,
        maximum_exposure=maximum_exposure,
    )


def apply_split_to_holding(
    shares: Mapping[str, float], *, ticker: str, split_from: float, split_to: float
) -> dict[str, float]:
    """Apply a confirmed split at its execution date without changing value."""
    if not math.isfinite(split_from) or not math.isfinite(split_to) or split_from <= 0 or split_to <= 0:
        raise ValueError("split terms must be finite and positive")
    updated = dict(shares)
    if ticker in updated:
        updated[ticker] = float(updated[ticker]) * split_to / split_from
    return updated


def apply_cash_dividend(
    *, cash: float, shares: Mapping[str, float], ticker: str, cash_per_share: float
) -> float:
    """Credit a confirmed cash dividend without altering the price series."""
    if not math.isfinite(cash) or cash < 0 or not math.isfinite(cash_per_share) or cash_per_share < 0:
        raise ValueError("cash and cash_per_share must be finite and non-negative")
    return float(cash) + float(shares.get(ticker, 0.0)) * cash_per_share


def settle_terminal_cash(
    *, cash: float, shares: Mapping[str, float], ticker: str, cash_per_share: float
) -> tuple[dict[str, float], float]:
    """Append confirmed terminal cash and remove the zero-valued claim."""
    updated = dict(shares)
    quantity = float(updated.pop(ticker, 0.0))
    if not math.isfinite(quantity) or quantity < 0:
        raise ValueError("terminal quantity must be finite and non-negative")
    settled_cash = apply_cash_dividend(
        cash=cash, shares={ticker: quantity}, ticker=ticker, cash_per_share=cash_per_share
    )
    return updated, settled_cash


def rebalance_at_open(
    *,
    current_shares: Mapping[str, float],
    current_cash: float,
    open_prices: Mapping[str, float],
    selected_tickers: Sequence[str],
    target_exposure: float,
    one_way_cost_bps: float,
    intended_portfolio_size: int | None = None,
    unresolved_terminal_tickers: Sequence[str] = (),
) -> RebalanceDecision:
    """Rebalance a shadow account with costs and unavailable entries in cash.

    Existing holdings require an explicit valid open. A missing exit therefore
    raises instead of silently carrying forward a stale price. Target weights
    are solved after transaction costs, so a 100%-exposure decision never
    borrows cash merely to pay fees.
    """
    if not 0 <= target_exposure <= 1:
        raise ValueError("target_exposure must be in [0, 1]")
    if current_cash < 0 or not math.isfinite(current_cash):
        raise ValueError("current_cash must be finite and non-negative")
    if one_way_cost_bps < 0 or not math.isfinite(one_way_cost_bps):
        raise ValueError("one_way_cost_bps must be finite and non-negative")
    selected = list(dict.fromkeys(selected_tickers))
    if len(selected) != len(selected_tickers):
        raise ValueError("selected_tickers contains duplicates")
    slots = intended_portfolio_size if intended_portfolio_size is not None else len(selected)
    if slots <= 0 or len(selected) > slots:
        raise ValueError("intended_portfolio_size must cover every selected ticker")
    unresolved = set(unresolved_terminal_tickers)
    if unresolved & set(selected):
        raise ValueError("an unresolved terminal ticker cannot be selected")

    current_values: dict[str, float] = {}
    unresolved_shares: dict[str, float] = {}
    for ticker, shares in current_shares.items():
        price = float(open_prices.get(ticker, float("nan")))
        if not math.isfinite(shares) or shares < 0:
            raise ValueError(f"invalid shares for {ticker}")
        if ticker in unresolved:
            current_values[ticker] = 0.0
            unresolved_shares[ticker] = float(shares)
            continue
        if shares and (not math.isfinite(price) or price <= 0):
            raise ValueError(f"missing explicit exit/open value for existing holding {ticker}")
        current_values[ticker] = float(shares) * price
    equity = current_cash + sum(current_values.values())
    if not math.isfinite(equity) or equity <= 0:
        raise ValueError("marked equity must be positive")

    valid_entries = {
        ticker: float(open_prices[ticker])
        for ticker in selected
        if ticker in open_prices and math.isfinite(float(open_prices[ticker])) and float(open_prices[ticker]) > 0
    }
    missing_entries = tuple(ticker for ticker in selected if ticker not in valid_entries)
    cost_fraction = one_way_cost_bps / 10_000.0
    net_equity = equity
    traded_notional = 0.0
    target_values: dict[str, float] = {}
    for _ in range(100):
        per_slot = target_exposure * net_equity / slots
        target_values = {ticker: per_slot for ticker in valid_entries}
        names = set(current_values) | set(target_values)
        traded_notional = sum(abs(target_values.get(name, 0.0) - current_values.get(name, 0.0)) for name in names)
        updated = equity - cost_fraction * traded_notional
        if updated <= 0:
            raise ValueError("transaction costs exhaust equity")
        if abs(updated - net_equity) <= max(1e-10, equity * 1e-12):
            net_equity = updated
            break
        net_equity = updated
    else:
        raise RuntimeError("transaction-cost sizing did not converge")

    transaction_cost = equity - net_equity
    shares = {ticker: value / valid_entries[ticker] for ticker, value in target_values.items()}
    shares.update(unresolved_shares)
    risky_value = sum(target_values.values())
    cash = net_equity - risky_value
    if cash < -max(1e-8, equity * 1e-10):
        raise RuntimeError("rebalance produced negative cash")
    cash = max(0.0, cash)
    actual_exposure = risky_value / net_equity
    return RebalanceDecision(
        equity_before_cost=float(equity),
        transaction_cost=float(transaction_cost),
        equity_after_cost=float(net_equity),
        traded_notional=float(traded_notional),
        target_exposure=float(target_exposure),
        actual_exposure=float(actual_exposure),
        cash=float(cash),
        shares=shares,
        missing_entries=missing_entries,
    )


def mark_to_close(
    shares: Mapping[str, float],
    cash: float,
    close_prices: Mapping[str, float],
    *,
    unresolved_terminal_tickers: Sequence[str] = (),
) -> DailyMark:
    risky_value = 0.0
    unresolved = set(unresolved_terminal_tickers)
    for ticker, quantity in shares.items():
        price = float(close_prices.get(ticker, float("nan")))
        if ticker in unresolved:
            price = 0.0
        elif not math.isfinite(price) or price <= 0:
            raise ValueError(f"missing explicit close/corporate-action value for {ticker}")
        risky_value += float(quantity) * price
    equity = float(cash) + risky_value
    if not math.isfinite(equity) or equity <= 0:
        raise ValueError("daily marked equity must be positive")
    return DailyMark(
        equity=equity,
        risky_value=risky_value,
        cash=float(cash),
        actual_exposure=risky_value / equity,
    )


class ProspectiveLedger:
    """Append-only, hash-chained signal and daily-capital event store."""

    EVENT_TYPES = ("signal_registered", "signal_accepted", "signal_rejected", "daily_mark", "exception")

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS prospective_events (
                    sequence_no INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    observation_id TEXT NOT NULL,
                    event_type TEXT NOT NULL CHECK(event_type IN ('signal_registered','signal_accepted','signal_rejected','daily_mark','exception')),
                    effective_date TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    config_hash TEXT NOT NULL,
                    previous_event_hash TEXT,
                    event_hash TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_registration_per_observation
                    ON prospective_events(observation_id) WHERE event_type = 'signal_registered';
                CREATE UNIQUE INDEX IF NOT EXISTS one_terminal_per_observation
                    ON prospective_events(observation_id) WHERE event_type IN ('signal_accepted','signal_rejected');
                CREATE UNIQUE INDEX IF NOT EXISTS one_daily_mark_per_observation_date
                    ON prospective_events(observation_id, effective_date) WHERE event_type = 'daily_mark';
                CREATE TRIGGER IF NOT EXISTS no_prospective_event_update BEFORE UPDATE ON prospective_events
                    BEGIN SELECT RAISE(ABORT, 'prospective ledger is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS no_prospective_event_delete BEFORE DELETE ON prospective_events
                    BEGIN SELECT RAISE(ABORT, 'prospective ledger is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS terminal_requires_registration
                    BEFORE INSERT ON prospective_events
                    WHEN NEW.event_type IN ('signal_accepted','signal_rejected')
                    AND NOT EXISTS (
                        SELECT 1 FROM prospective_events
                        WHERE observation_id = NEW.observation_id AND event_type = 'signal_registered'
                    )
                    BEGIN SELECT RAISE(ABORT, 'terminal signal requires registration'); END;
                CREATE TRIGGER IF NOT EXISTS daily_mark_requires_acceptance
                    BEFORE INSERT ON prospective_events
                    WHEN NEW.event_type = 'daily_mark'
                    AND NOT EXISTS (
                        SELECT 1 FROM prospective_events
                        WHERE observation_id = NEW.observation_id AND event_type = 'signal_accepted'
                    )
                    BEGIN SELECT RAISE(ABORT, 'daily mark requires accepted signal'); END;
            """)
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    @staticmethod
    def _event_hash(fields: Mapping[str, Any]) -> str:
        return _hash(fields)

    def append(
        self,
        observation_id: str,
        event_type: str,
        effective_date: date,
        config_hash: str,
        payload: Mapping[str, Any],
    ) -> str:
        if event_type not in self.EVENT_TYPES:
            raise ValueError(f"unsupported prospective event type: {event_type}")
        event_id = str(uuid4())
        recorded_at = datetime.now(UTC).isoformat()
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            previous = conn.execute(
                "SELECT event_hash FROM prospective_events ORDER BY sequence_no DESC LIMIT 1"
            ).fetchone()
            previous_hash = previous[0] if previous else None
            fields = {
                "event_id": event_id,
                "observation_id": observation_id,
                "event_type": event_type,
                "effective_date": effective_date.isoformat(),
                "recorded_at": recorded_at,
                "config_hash": config_hash,
                "previous_event_hash": previous_hash,
                "payload_json": payload_json,
            }
            event_hash = self._event_hash(fields)
            conn.execute(
                """INSERT INTO prospective_events
                (event_id, observation_id, event_type, effective_date, recorded_at,
                 config_hash, previous_event_hash, event_hash, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id, observation_id, event_type, effective_date.isoformat(), recorded_at,
                    config_hash, previous_hash, event_hash, payload_json,
                ),
            )
            conn.commit()
        return event_id

    def register_signal(
        self, signal_date: date, config_hash: str, payload: Mapping[str, Any]
    ) -> str:
        observation_id = str(uuid4())
        self.append(observation_id, "signal_registered", signal_date, config_hash, payload)
        return observation_id

    def terminal_signal(
        self,
        observation_id: str,
        signal_date: date,
        config_hash: str,
        *,
        accepted: bool,
        payload: Mapping[str, Any],
    ) -> str:
        with closing(self._connect()) as conn:
            registered = conn.execute(
                """SELECT effective_date, config_hash FROM prospective_events
                WHERE observation_id = ? AND event_type = 'signal_registered'""",
                (observation_id,),
            ).fetchone()
        if not registered:
            raise ValueError("terminal signal requires a registered observation")
        if registered != (signal_date.isoformat(), config_hash):
            raise ValueError("terminal signal date/config must match registration")
        event_type = "signal_accepted" if accepted else "signal_rejected"
        return self.append(observation_id, event_type, signal_date, config_hash, payload)

    def append_daily_mark(
        self,
        observation_id: str,
        mark_date: date,
        config_hash: str,
        payload: Mapping[str, Any],
    ) -> str:
        with closing(self._connect()) as conn:
            accepted = conn.execute(
                """SELECT effective_date, config_hash FROM prospective_events
                WHERE observation_id = ? AND event_type = 'signal_accepted'""",
                (observation_id,),
            ).fetchone()
        if not accepted:
            raise ValueError("daily marks require an accepted signal observation")
        if config_hash != accepted[1] or mark_date.isoformat() <= accepted[0]:
            raise ValueError("daily mark must use the registered config after the signal date")
        return self.append(observation_id, "daily_mark", mark_date, config_hash, payload)

    def verify(self) -> dict[str, Any]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """SELECT event_id, observation_id, event_type, effective_date,
                recorded_at, config_hash, previous_event_hash, event_hash, payload_json
                FROM prospective_events ORDER BY sequence_no"""
            ).fetchall()
        previous_hash: str | None = None
        valid = True
        for row in rows:
            fields = {
                "event_id": row[0], "observation_id": row[1], "event_type": row[2],
                "effective_date": row[3], "recorded_at": row[4], "config_hash": row[5],
                "previous_event_hash": row[6], "payload_json": row[8],
            }
            valid = valid and row[6] == previous_hash and row[7] == self._event_hash(fields)
            previous_hash = row[7]
        registrations: dict[str, int] = {}
        terminals: dict[str, int] = {}
        accepted = rejected = daily_marks = 0
        for row in rows:
            observation_id, event_type = row[1], row[2]
            if event_type == "signal_registered":
                registrations[observation_id] = registrations.get(observation_id, 0) + 1
            elif event_type in {"signal_accepted", "signal_rejected"}:
                terminals[observation_id] = terminals.get(observation_id, 0) + 1
                accepted += int(event_type == "signal_accepted")
                rejected += int(event_type == "signal_rejected")
            elif event_type == "daily_mark":
                daily_marks += 1
        observation_ids = set(registrations) | set(terminals)
        cardinality_valid = all(
            registrations.get(observation_id, 0) == 1 and terminals.get(observation_id, 0) == 1
            for observation_id in observation_ids
        )
        return {
            "events": len(rows),
            "registered_signals": sum(registrations.values()),
            "terminal_signals": sum(terminals.values()),
            "accepted_signals": accepted,
            "rejected_signals": rejected,
            "daily_marks": daily_marks,
            "incomplete_observations": sum(
                terminals.get(observation_id, 0) != 1 for observation_id in registrations
            ),
            "cardinality_valid": bool(cardinality_valid),
            "hash_chain_valid": bool(valid),
            "head_hash": previous_hash,
        }


def readiness(config: Mapping[str, Any], evidence: Mapping[str, Any]) -> dict[str, Any]:
    required = list(config["required_data_evidence"])
    status = {name: bool(evidence.get(name, False)) for name in required}
    missing = [name for name, passed in status.items() if not passed]
    result = {
        "study_id": config["study_id"],
        "as_of": str(evidence.get("as_of", "unknown")),
        "evidence_mode": config["evidence_mode"],
        "earliest_signal_date": config["earliest_signal_date"],
        "requirements": status,
        "missing_requirements": missing,
        "ready_for_prospective_observation": not missing,
        "decision": "ready_wait_for_future_signal" if not missing else "blocked_data_prerequisites",
        "config_hash": _hash(config),
        "evidence_hash": _hash(evidence),
    }
    return result


def validate_prospective_signal_date(signal_date: date, config: Mapping[str, Any]) -> None:
    frozen = datetime.fromisoformat(config["frozen_at"]).date()
    earliest = date.fromisoformat(config["earliest_signal_date"])
    if signal_date <= frozen:
        raise ValueError("signal date must be strictly after the frozen protocol date")
    if signal_date < earliest:
        raise ValueError("signal date precedes the frozen earliest prospective month-end")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("check-readiness", "init-ledger", "verify-ledger"))
    parser.add_argument("--config", default="config/alphasearch04_prospective_risk_managed_trend.json")
    parser.add_argument("--evidence", default="config/alphasearch04_data_readiness.json")
    parser.add_argument("--output", default="artifacts/alphasearch04/readiness.json")
    parser.add_argument("--ledger", default="artifacts/alphasearch04/prospective_events.sqlite")
    args = parser.parse_args()
    if args.command == "init-ledger":
        ledger = ProspectiveLedger(args.ledger)
        print(json.dumps({"ledger": str(ledger.path), **ledger.verify()}, indent=2, sort_keys=True))
        return
    if args.command == "verify-ledger":
        print(json.dumps(ProspectiveLedger(args.ledger).verify(), indent=2, sort_keys=True))
        return
    config = json.loads(Path(args.config).read_text())
    evidence = json.loads(Path(args.evidence).read_text())
    result = readiness(config, evidence)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
