# Parallel work on 104 | 16 December 2026

The priority is finding a profitable base and learning which stock selection ideas merit full portfolio testing. AS05R remains responsible for correcting the common stock simulator. The two assignments below can begin immediately without waiting for it.

| Available capacity | Assignment | Decision it buys |
|---|---|---|
| First additional worker | [AS06](AS06_PLAN.md) | Can sector rotation beat SPY after costs in an independent funded account? |
| Second additional worker | [AS07](AS07_PLAN.md) | Which, if any, stock ranking deserves the next funded run once settlement is reliable? |

## Paste into separate agent sessions

**AS06**

> Work only on AS06 in alpha_search on 104. Read docs/plan_design/PARALLEL_104.md and docs/plan_design/AS06_PLAN.md. Implement, test, run offline through the decision and return the report and compact evidence. Observe the ownership rules. No tuning or follow-up run outside the plan.

**AS07**

> Work only on AS07 in alpha_search on 104. Read docs/plan_design/PARALLEL_104.md and docs/plan_design/AS07_PLAN.md. Implement, test, run offline through the decision and return the report and compact evidence. Observe the ownership rules. No tuning or follow-up run outside the plan.

## Shared operating rules

* Use separate branches or worktrees if available. Within a shared checkout do not switch branches, reset, clean, pull, stage other files or change dependencies. Use the existing 104 environment. For worktrees resolve the original 104 shared data and output roots explicitly. Never assume a symlink survived the copy.
* Replace NN with the assignment number. Write only in `experiments/asNN/`, `tests/test_asNN*.py`, `config/asNN_*.json`, `output/asNN/<unique_run_id>/` and `docs/report_audit_review/ASNN_*`. No changes to README, index, existing code, previous results, plans, shared caches or input data. Treat AS05 as read-only. Do not import AS05R. AS05R owns shared documentation updates during these runs.
* Read paths from `config/as05_primary_momentum_v1.json`. Before scoring, save a manifest with source hashes, revision, owned code/config hashes, dates, rules and seeds. Use independent output names and atomic writes. Never overwrite a run. Cap each additional job at two compute threads by default, stream or memory-map arrays, avoid full parallel copies of raw history. No external data collection or model calls in calculations.
* Test timing, splits, dividends, missing observations, costs, first-day losses and invariance of past decisions to future mutations. Reconcile dollar accounts independently to $0.01. Use initial capital as a drawdown peak and actual elapsed days / 365.25 for CAGR. If essentials fail, report DATA_BLOCKED or AUDIT_FAILED with the precise cause and finished diagnostics. Never replace missing inputs with favorable assumptions.
* Return `ASNN_REPORT.md` and `ASNN_SUMMARY.csv` under the owned report prefix. Put the verdict, paired economics, biggest caveat and one reusable discovery first. Include exact command, runtime, memory, tests, artifact paths and hashes. Leave detailed matrices and logs on NAS. No backtest authorizes live use. These thresholds are proposed screening choices on exposed history.
