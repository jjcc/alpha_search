"""Deterministic random-search baseline. MCTS belongs only after this is benchmarked."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from typing import Callable, Mapping, Any
from uuid import uuid4

from .formula import Formula, FormulaError
from .ledger import ExperimentLedger

DEFAULT_FEATURES = ("price.close", "price.return_1d", "volume.relative", "trend.slope_20d", "emergence.score", "relative_strength.sector_20d", "options.iv_skew", "gex.total")
UNARY = ("neg", "abs", "cs_rank", "cs_zscore")
WINDOWED = ("ts_mean", "ts_std", "ts_zscore", "delta")
BINARY = ("add", "sub", "mul", "safe_div", "min", "max")


class RandomFormulaGenerator:
    def __init__(self, seed: int, features: tuple[str, ...] = DEFAULT_FEATURES) -> None:
        self.rng, self.features = random.Random(seed), features

    def sample(self, depth: int = 0) -> Formula:
        if depth >= 2 or self.rng.random() < 0.35:
            return Formula.feature(self.rng.choice(self.features))
        kind = self.rng.choice(("unary", "windowed", "binary"))
        if kind == "unary":
            return Formula(self.rng.choice(UNARY), (self.sample(depth + 1),), {})
        if kind == "windowed":
            return Formula(self.rng.choice(WINDOWED), (self.sample(depth + 1),), {"lookback": self.rng.choice((5, 10, 20, 63, 126))})
        return Formula(self.rng.choice(BINARY), (self.sample(depth + 1), self.sample(depth + 1)), {})


def run_random_search(ledger: ExperimentLedger, *, seed: int, budget: int, config: Mapping[str, Any], evaluator: Callable[[Formula], Mapping[str, Any]] | None = None) -> str:
    """Record every candidate before its validation/evaluation outcome."""
    if budget <= 0:
        raise ValueError("budget must be positive")
    config_hash = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    tournament_id = str(uuid4())
    generator = RandomFormulaGenerator(seed)
    for ordinal in range(budget):
        formula = generator.sample()
        try:
            trial_id = ledger.register(formula, tournament_id=tournament_id, seed=seed, ordinal=ordinal, config_hash=config_hash)
            if evaluator is None:
                ledger.outcome(trial_id, "rejected", {"reason": "no_point_in_time_panel_adapter", "stage": "structural_baseline"})
            else:
                ledger.outcome(trial_id, "completed", dict(evaluator(formula)))
        except FormulaError as exc:
            # A generated invalid candidate still receives an immutable attempted-trial record.
            trial_id = str(uuid4())
            ledger.append(trial_id, "registered", {"formula_unvalidated": formula.to_dict(), "tournament_id": tournament_id, "seed": seed, "ordinal": ordinal, "config_hash": config_hash})
            ledger.outcome(trial_id, "rejected", {"reason": str(exc), "stage": "grammar_validation"})
        except Exception as exc:  # evaluator errors are evidence, not silently dropped trials
            ledger.outcome(trial_id, "errored", {"error_type": type(exc).__name__, "message": str(exc), "stage": "evaluation"})
    return tournament_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a ledgered structural random-search baseline.")
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--budget", type=int, required=True)
    args = parser.parse_args()
    run_id = run_random_search(ExperimentLedger(args.ledger), seed=args.seed, budget=args.budget, config={"baseline": "structural-v1", "budget": args.budget})
    print(run_id)


if __name__ == "__main__":
    main()
