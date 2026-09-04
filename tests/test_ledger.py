import sqlite3
from contextlib import closing
import unittest

from alpha_research.formula import Formula
from alpha_research.ledger import ExperimentLedger
from alpha_research.search import run_random_search


class LedgerTests(unittest.TestCase):
    def test_random_search_records_every_trial_and_outcome(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            ledger = ExperimentLedger(f"{directory}/events.sqlite")
            run_random_search(ledger, seed=11, budget=4, config={"fixed": True})
            with closing(sqlite3.connect(ledger.path)) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM experiment_events WHERE event_type = 'registered'").fetchone()[0], 4)
                self.assertEqual(conn.execute("SELECT count(*) FROM experiment_events WHERE event_type = 'rejected'").fetchone()[0], 4)

    def test_ledger_refuses_mutation(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            ledger = ExperimentLedger(f"{directory}/events.sqlite")
            trial = ledger.register(Formula.feature("price.close"), tournament_id="t", seed=1, ordinal=0, config_hash="c")
            with closing(sqlite3.connect(ledger.path)) as conn:
                with self.assertRaises(sqlite3.DatabaseError):
                    conn.execute("UPDATE experiment_events SET trial_id = 'changed' WHERE trial_id = ?", (trial,))
