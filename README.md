# Alpha Research Factory

An offline-only research foundation for discovering and defending cross-sectional equity signals.  It intentionally separates three questions:

1. **Discovery:** can a bounded formula generate an observable predictive signal?
2. **Proof:** does that claim survive a leakage-safe, full-tournament evaluation?
3. **Monetisation:** can a separately specified portfolio implementation survive costs and capacity?

No execution, broker integration, or live-trading path is included or authorised.

## Current status

The factory now has an executable daily US-equity price/volume baseline. It
reads the linked `shared/history` data using the point-in-time conventions
reviewed in the sister `aggregation` project, constructs an exact-session
panel, runs a deterministic 800-attempt random tournament, and records every
registration and outcome in an append-only SQLite event ledger. Options and
GEX are explicitly inactive because their history is incomplete.

AlphaSearch01 is discovery only. AlphaSearch02 applies four-axis diversity,
two matched 800-attempt negative-control tournaments, HAC uncertainty, DSR,
and full-tournament CSCV/PBO. The frozen development proof gates determine
whether the sealed 2025 holdout may be read; a failed gate ends this study
without tuning toward a preferred result.

AlphaSearch03 is now complete. Its fixed 12-minus-1 momentum portfolio showed
positive 2024 prediction and return evidence, but failed the predeclared
drawdown and missing-price gates. Its decision is
`stop_before_contextual_2025`; the study did not read 2025. AlphaSearch04 is a
frozen prospective risk-managed trend protocol and cannot accumulate evidence
until genuinely new dates and the required security/delisting metadata exist.

## Reproduction

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m alpha_research.alphasearch01 build-panel \
  --config config/alphasearch01_daily_price_volume.json \
  --output artifacts/alphasearch01
PYTHONPATH=src python -m alpha_research.alphasearch01 run \
  --config config/alphasearch01_daily_price_volume.json \
  --output artifacts/alphasearch01
PYTHONPATH=src python -m alpha_research.canonical_trend build-stage-one \
  --config config/alphasearch03_canonical_trend.json \
  --output artifacts/alphasearch03/stage_one
PYTHONPATH=src python -m alpha_research.canonical_trend evaluate-stage-one \
  --config config/alphasearch03_canonical_trend.json \
  --output artifacts/alphasearch03/stage_one
PYTHONPATH=src python -m alpha_research.prospective_trend check-readiness \
  --config config/alphasearch04_prospective_risk_managed_trend.json \
  --evidence config/alphasearch04_data_readiness.json \
  --output artifacts/alphasearch04/readiness.json
```

Large generated evidence is kept under `artifacts/` and excluded from version
control. See the [architecture](docs/ARCHITECTURE.md), [baseline protocol](docs/BASELINE_PROTOCOL.md),
[implementation plan](docs/IMPLEMENTATION_PLAN.md), [AlphaSearch01 report](docs/alphasearch01_daily_price_volume_report.md),
the [AlphaSearch02 frozen proof plan](docs/alphasearch02_proof_plan.md), and the
[AlphaSearch02 proof report](docs/alphasearch02_proof_report.md), the
[AlphaSearch03 report](docs/alphasearch03_canonical_trend_report.md), and the
[AlphaSearch04 prospective plan](docs/alphasearch04_prospective_risk_managed_trend_plan.md).
The [AlphaSearch04 readiness and implementation report](docs/alphasearch04_data_readiness_and_implementation_report.md)
records the current gate audit and shadow-ledger state; the
[aggregation reference-data audit](docs/alphasearch04_aggregation_reference_data_audit.md)
traces the main, `ml`, `new_approach`, and `third_approach` data lineage and
separates reusable staging evidence from authoritative security/action data; the
[AlphaML01 GPU methodology review](docs/alphaml01_gpu_methodology_review.md)
defines the highest-value future ML direction without fitting on exposed data.
The [hypothesis index](docs/HYPOTHESIS_INDEX.md) is the authoritative registry
of valuable, rejected, untested, and data-blocked research directions; its
portable visual summary is under `artifacts/hypothesis_index/report.html`.
