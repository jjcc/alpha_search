import unittest
from contextlib import closing
from datetime import date
import sqlite3
import tempfile

import numpy as np

from alpha_research.prospective_trend import (
    ProspectiveLedger,
    basket_exposure_decision,
    mark_to_close,
    readiness,
    rebalance_at_open,
    selected_basket_returns,
    validate_prospective_signal_date,
    volatility_scaled_exposure,
)


class ProspectiveTrendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = {
            "study_id": "AlphaSearch04",
            "frozen_at": "2026-09-03T00:00:00-04:00",
            "earliest_signal_date": "2026-09-30",
            "evidence_mode": "prospective_only",
            "required_data_evidence": ["security_type", "delisting_returns"],
        }

    def test_exposure_is_capped_at_one_without_leverage(self) -> None:
        returns = np.tile([0.0001, -0.0001, 0.0], 21)
        decision = volatility_scaled_exposure(returns)
        self.assertEqual(decision.status, "scaled")
        self.assertEqual(decision.exposure, 1.0)

    def test_exposure_scales_high_realized_volatility(self) -> None:
        returns = np.tile([0.02, -0.02, 0.0], 21)
        decision = volatility_scaled_exposure(returns)
        self.assertEqual(decision.status, "scaled")
        self.assertGreater(decision.estimated_annualized_volatility, 0.15)
        self.assertGreater(decision.exposure, 0.0)
        self.assertLess(decision.exposure, 1.0)

    def test_incomplete_or_nonfinite_history_holds_cash(self) -> None:
        short = volatility_scaled_exposure([0.01] * 62)
        bad = volatility_scaled_exposure([0.01] * 62 + [float("nan")])
        self.assertEqual(short.exposure, 0.0)
        self.assertEqual(bad.exposure, 0.0)
        self.assertEqual(short.status, "cash_invalid_or_incomplete_history")

    def test_readiness_names_every_missing_prerequisite(self) -> None:
        result = readiness(self.config, {"as_of": "2026-09-03", "security_type": True})
        self.assertFalse(result["ready_for_prospective_observation"])
        self.assertEqual(result["missing_requirements"], ["delisting_returns"])
        self.assertEqual(result["decision"], "blocked_data_prerequisites")

    def test_exposed_date_is_rejected_and_future_date_is_allowed(self) -> None:
        with self.assertRaises(ValueError):
            validate_prospective_signal_date(date(2026, 9, 2), self.config)
        with self.assertRaises(ValueError):
            validate_prospective_signal_date(date(2026, 9, 29), self.config)
        validate_prospective_signal_date(date(2026, 9, 30), self.config)

    def test_selected_basket_requires_every_exact_session(self) -> None:
        a = np.linspace(100.0, 110.0, 64)
        b = np.linspace(50.0, 55.0, 64)
        result = selected_basket_returns({"A": a, "B": b}, ["A", "B"])
        self.assertEqual(result.size, 63)
        self.assertTrue(np.all(np.isfinite(result)))
        self.assertIsNone(selected_basket_returns({"A": a, "B": b[:-1]}, ["A", "B"]))
        decision = basket_exposure_decision({"A": a}, ["A", "MISSING"])
        self.assertEqual(decision.exposure, 0.0)
        self.assertEqual(decision.status, "cash_invalid_or_incomplete_basket_history")

    def test_rebalance_reserves_cash_for_costs_and_missing_entries(self) -> None:
        decision = rebalance_at_open(
            current_shares={},
            current_cash=100_000.0,
            open_prices={"A": 10.0},
            selected_tickers=["A", "B"],
            target_exposure=1.0,
            one_way_cost_bps=10.0,
            intended_portfolio_size=2,
        )
        self.assertEqual(decision.missing_entries, ("B",))
        self.assertGreater(decision.cash, 49_000.0)
        self.assertGreater(decision.transaction_cost, 0.0)
        self.assertLess(decision.equity_after_cost, 100_000.0)
        mark = mark_to_close(decision.shares, decision.cash, {"A": 11.0})
        self.assertGreater(mark.equity, decision.equity_after_cost)

    def test_rebalance_refuses_implicit_stale_exit(self) -> None:
        with self.assertRaisesRegex(ValueError, "missing explicit exit"):
            rebalance_at_open(
                current_shares={"DELISTED": 10.0},
                current_cash=0.0,
                open_prices={},
                selected_tickers=["A"],
                target_exposure=0.5,
                one_way_cost_bps=10.0,
            )

    def test_prospective_ledger_is_append_only_unique_and_hash_chained(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ledger = ProspectiveLedger(f"{directory}/prospective.sqlite")
            signal_date = date(2026, 9, 30)
            observation = ledger.register_signal(signal_date, "config", {"selected": ["A"]})
            self.assertFalse(ledger.verify()["cardinality_valid"])
            self.assertEqual(ledger.verify()["incomplete_observations"], 1)
            ledger.terminal_signal(
                observation, signal_date, "config", accepted=True, payload={"exposure": 0.5}
            )
            ledger.append_daily_mark(
                observation, date(2026, 10, 1), "config", {"equity": 100_100.0}
            )
            verification = ledger.verify()
            self.assertTrue(verification["hash_chain_valid"])
            self.assertTrue(verification["cardinality_valid"])
            self.assertEqual(verification["registered_signals"], 1)
            self.assertEqual(verification["terminal_signals"], 1)
            self.assertEqual(verification["daily_marks"], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                ledger.terminal_signal(
                    observation, signal_date, "config", accepted=False, payload={"reason": "late"}
                )
            with closing(sqlite3.connect(ledger.path)) as conn:
                with self.assertRaises(sqlite3.DatabaseError):
                    conn.execute("DELETE FROM prospective_events")

    def test_daily_mark_requires_accepted_signal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ledger = ProspectiveLedger(f"{directory}/prospective.sqlite")
            signal_date = date(2026, 9, 30)
            observation = ledger.register_signal(signal_date, "config", {})
            with self.assertRaisesRegex(ValueError, "accepted signal"):
                ledger.append_daily_mark(observation, date(2026, 10, 1), "config", {})

    def test_terminal_must_match_registered_date_and_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ledger = ProspectiveLedger(f"{directory}/prospective.sqlite")
            observation = ledger.register_signal(date(2026, 9, 30), "config", {})
            with self.assertRaisesRegex(ValueError, "match registration"):
                ledger.terminal_signal(
                    observation, date(2026, 9, 30), "different", accepted=False, payload={}
                )


if __name__ == "__main__":
    unittest.main()
