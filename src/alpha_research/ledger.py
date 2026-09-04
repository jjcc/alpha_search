"""Append-only experiment-event ledger; no mutable trial status exists."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
from typing import Any, Mapping
from uuid import uuid4

from .formula import Formula


class ExperimentLedger:
    """SQLite event store. A trial is represented by registration plus outcome events."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS experiment_events (
                    event_id TEXT PRIMARY KEY, trial_id TEXT NOT NULL,
                    event_type TEXT NOT NULL CHECK(event_type IN ('registered','completed','rejected','errored')),
                    recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_events_trial ON experiment_events(trial_id, recorded_at);
                CREATE TRIGGER IF NOT EXISTS no_event_update BEFORE UPDATE ON experiment_events
                    BEGIN SELECT RAISE(ABORT, 'experiment ledger is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS no_event_delete BEFORE DELETE ON experiment_events
                    BEGIN SELECT RAISE(ABORT, 'experiment ledger is append-only'); END;
            """)
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def append(self, trial_id: str, event_type: str, payload: Mapping[str, Any]) -> str:
        event_id = str(uuid4())
        stamped = datetime.now(UTC).isoformat()
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        with closing(self._connect()) as conn:
            conn.execute("INSERT INTO experiment_events VALUES (?, ?, ?, ?, ?)", (event_id, trial_id, event_type, stamped, encoded))
            conn.commit()
        return event_id

    def register(self, formula: Formula, *, tournament_id: str, seed: int, ordinal: int, config_hash: str) -> str:
        formula.validate()
        trial_id = str(uuid4())
        self.append(trial_id, "registered", {
            "formula": formula.to_dict(), "formula_hash": formula.formula_hash,
            "tournament_id": tournament_id, "seed": seed, "ordinal": ordinal, "config_hash": config_hash,
        })
        return trial_id

    def outcome(self, trial_id: str, status: str, payload: Mapping[str, Any]) -> str:
        if status not in {"completed", "rejected", "errored"}:
            raise ValueError("status must be completed, rejected, or errored")
        return self.append(trial_id, status, payload)

    def events_for(self, trial_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT event_type, payload_json FROM experiment_events WHERE trial_id = ? ORDER BY recorded_at", (trial_id,)).fetchall()
        return [{"event_type": kind, "payload": json.loads(payload)} for kind, payload in rows]
