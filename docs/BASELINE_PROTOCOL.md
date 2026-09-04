# Frozen Baseline Protocol v1

## Purpose and state definitions

This is a discovery baseline, not a trading strategy. *Rejected* means the candidate failed a predeclared structural or evidence gate. *Errored* means evaluation did not complete; it is evidence and remains in the ledger. *Forward-test eligible* means a hypothesis has passed proof gates, not that it is approved to trade.

## Freeze before running

- Commit data snapshot identifier, eligible universe, decision timestamp, feature availability/as-of policy, price adjustment policy, labels/horizons, folds, embargo, regime definitions, transaction-cost/capacity assumptions, grammar, seed, budget, and code/config hashes.
- Fix a random-search seed and a count budget. Search objective is validation IC-based and must not be portfolio Sharpe.
- Give each negative-control family the same grammar, folds, seed schedule, and trial budget as the real tournament.

## Required outputs per completed trial

Store the canonical AST/hash; daily IC series; decile portfolio return series; horizon-decay table; coverage and turnover; regime/fold results; data/config/code hashes; evaluator version; and any warning. Store rejected and errored candidates with reason/error stage.

## Promotion gates

1. Causal, point-in-time construction and fold leakage checks pass.
2. Effect is directionally stable across predeclared folds/regimes and survives diversity filtering.
3. DSR and CSCV/PBO are calculated on the full logged tournament, not just finalists, with dependence-aware uncertainty reported.
4. Negative controls do not show comparable discovery yield.
5. A written causal/economic mechanism states what would falsify it.
6. A distinct implementation study shows costs, turnover, liquidity/capacity, and portfolio constraints are acceptable.

Failure at any gate leaves the result as a research observation only. There is no live-trading promotion path in this repository.
