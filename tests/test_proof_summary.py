import json
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

import polars as pl

from alpha_research.proof_summary import audit_ledger, tournament_yield


class ProofSummaryTests(unittest.TestCase):
    def test_audit_ledger_requires_exactly_one_terminal_event(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.sqlite"
            with closing(sqlite3.connect(path)) as conn:
                conn.execute(
                    "CREATE TABLE experiment_events "
                    "(event_id TEXT, trial_id TEXT, event_type TEXT, recorded_at TEXT, payload_json TEXT)"
                )
                payload = json.dumps({"seed": 7, "ordinal": 0, "formula_hash": "abc"})
                conn.execute("INSERT INTO experiment_events VALUES ('1','trial','registered','1',?)", (payload,))
                conn.execute("INSERT INTO experiment_events VALUES ('2','trial','completed','2','{}')")
                conn.commit()
            result = audit_ledger(path, expected_attempts=1)
            self.assertTrue(result["valid"])
            with closing(sqlite3.connect(path)) as conn:
                conn.execute("INSERT INTO experiment_events VALUES ('3','trial','errored','3','{}')")
                conn.commit()
            with self.assertRaises(ValueError):
                audit_ledger(path, expected_attempts=1)

    def test_tournament_yield_uses_frozen_five_session_screen(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metrics.parquet"
            pl.DataFrame([
                {"split": "development", "horizon": 5, "dates": 741, "mean_ic": .02, "mean_top_minus_bottom": .01, "formula_hash": "a"},
                {"split": "development", "horizon": 5, "dates": 741, "mean_ic": -.01, "mean_top_minus_bottom": .01, "formula_hash": "b"},
                {"split": "development", "horizon": 20, "dates": 741, "mean_ic": .50, "mean_top_minus_bottom": .50, "formula_hash": "c"},
            ]).write_parquet(path)
            result = tournament_yield(path)
            self.assertEqual(result["eligible_formulas"], 2)
            self.assertEqual(result["positive_ic_and_spread"], 1)
            self.assertEqual(result["best_formula_hash"], "a")


if __name__ == "__main__":
    unittest.main()
