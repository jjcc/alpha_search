#!/usr/bin/env python3
"""Patch the complete AlphaSearch04 report artifact with Eroya readiness evidence."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json


ARTIFACT = Path("artifacts/alphasearch04/report/artifact.json")


def upsert(items: list[dict], item: dict) -> None:
    for index, existing in enumerate(items):
        if existing.get("id") == item["id"]:
            items[index] = item
            return
    items.append(item)


def main() -> None:
    artifact = json.loads(ARTIFACT.read_text())
    manifest = artifact["manifest"]
    snapshot = artifact["snapshot"]
    generated = datetime.now(timezone.utc).isoformat()
    manifest["generatedAt"] = generated
    snapshot["generatedAt"] = generated
    manifest["description"] = (
        "Eroya data-quality evidence, prospective source policy, aggregation lineage, "
        "shadow-ledger implementation, and GPU/ML next-method review."
    )
    for source in manifest["sources"]:
        if source.get("id") == "data_audit":
            source["label"] = "Pre-amendment linked-data readiness audit (historical baseline)"
        elif source.get("id") == "readiness":
            source["label"] = "Pre-amendment machine readiness decision (historical baseline)"

    readiness_rows = [
        {"requirement": "Global session calendar", "short_requirement": "Calendar", "passed": 1, "status": "Pass", "reason": "Historical union sessions match SPY; future captures are revalidated.", "remediation": "Revalidate every future delivery."},
        {"requirement": "Point-in-time security type", "short_requirement": "Security type", "passed": 1, "status": "Pass prospectively", "reason": "Dated Eroya directory; only common stocks with share-class FIGI are admitted.", "remediation": "Capture again at each signal."},
        {"requirement": "Listing and exchange eligibility", "short_requirement": "Listing", "passed": 1, "status": "Pass prospectively", "reason": "Active status and primary exchange are captured at decision time.", "remediation": "Do not infer historical intervals."},
        {"requirement": "Terminal-event handling", "short_requirement": "Terminal events", "passed": 1, "status": "Pass under amendment", "reason": "Inactive/ticker events plus zero pending value prevent optimistic exits.", "remediation": "Block promotion until resolved."},
        {"requirement": "Adjustment semantics", "short_requirement": "Adjustments", "passed": 1, "status": "Pass", "reason": "105 of 106 joined split examples are unadjusted-like; none adjusted-like.", "remediation": "Apply execution-date split ratios."},
        {"requirement": "Source-arrival timestamps", "short_requirement": "Arrival time", "passed": 1, "status": "Pass", "reason": "31 daily files and reference/action calls have immutable timestamps and hashes.", "remediation": "Repeat at each signal."},
    ]
    coverage_rows = [
        {"check": "Active common stocks with FIGI", "rate": 4182 / 5318, "numerator": 4182, "denominator": 5318, "scope": "September 4 directory", "interpretation": "Missing identifiers are excluded"},
        {"check": "Diagnostic candidates with FIGI", "rate": 1787 / 1968, "numerator": 1787, "denominator": 1968, "scope": "August 31 diagnostic only", "interpretation": "Not point-in-time August evidence"},
        {"check": "Unique usable new price rows", "rate": 385799 / 385861, "numerator": 385799, "denominator": 385861, "scope": "July 23 to September 3", "interpretation": "Two ambiguous tickers excluded"},
        {"check": "Decisive splits unadjusted-like", "rate": 105 / 105, "numerator": 105, "denominator": 105, "scope": "Matched execution dates", "interpretation": "Use causal split correction"},
    ]
    snapshot["datasets"]["readiness"] = readiness_rows
    snapshot["datasets"]["eroya_coverage"] = coverage_rows
    snapshot["status"] = "ready"
    snapshot["accessIssues"] = []

    for chart in manifest["charts"]:
        if chart["id"] == "readiness_chart":
            chart["title"] = "AlphaSearch04 amended infrastructure prerequisites"
            chart["subtitle"] = "All six pass for prospective infrastructure; no market outcome has been observed."
            chart["sourceId"] = "eroya_readiness"
    coverage_chart = {
        "id": "eroya_coverage_chart",
        "title": "Eroya admissible coverage and source checks",
        "subtitle": "Rates use each row's stated numerator and denominator; August membership is diagnostic only.",
        "type": "bar",
        "dataset": "eroya_coverage",
        "sourceId": "eroya_readiness",
        "valueFormat": "percent",
        "encodings": {
            "x": {"field": "check", "type": "nominal", "label": "Quality check"},
            "y": {"field": "rate", "type": "quantitative", "label": "Coverage"},
            "tooltip": [
                {"field": "numerator", "type": "quantitative", "label": "Passing rows", "format": "integer"},
                {"field": "denominator", "type": "quantitative", "label": "Rows checked", "format": "integer"},
                {"field": "scope", "type": "nominal", "label": "Scope"},
                {"field": "interpretation", "type": "nominal", "label": "Interpretation"},
            ],
        },
    }
    upsert(manifest["charts"], coverage_chart)

    for table in manifest["tables"]:
        if table["id"] == "readiness_table":
            table["title"] = "Prospective readiness evidence and recurring control"
            table["subtitle"] = "Six prerequisites under the September 4 pre-observation amendment."
            table["sourceId"] = "eroya_readiness"

    eroya_source = {
        "id": "eroya_readiness",
        "label": "AlphaSearch04 Eroya existing-source readiness audit",
        "path": "artifacts/alphasearch04/eroya_existing_source_readiness.json",
        "query": {
            "language": "sql",
            "engine": "DuckDB",
            "description": "Reads the machine readiness audit and presents bounded prerequisite and coverage evidence.",
            "sql": "SELECT * FROM read_json_auto('artifacts/alphasearch04/eroya_existing_source_readiness.json')",
            "tables_used": ["artifacts/alphasearch04/eroya_existing_source_readiness.json"],
            "filters": ["Prospective infrastructure only", "Options excluded", "No backfilled signals"],
            "metric_definitions": {
                "coverage rate": "Passing rows divided by the row-specific audited population",
                "passed": "One only when the amended prerequisite has saved source evidence and an executable control",
            },
        },
    }
    upsert(manifest["sources"], eroya_source)
    artifact["sources"] = manifest["sources"]

    block_by_id = {block["id"]: block for block in manifest["blocks"]}
    block_by_id["technical_summary"].update(
        sourceId="eroya_readiness",
        body="## Technical summary\n\n**AlphaSearch04 infrastructure is ready; wait for the first complete future signal.** Eroya supplied dated active/inactive directories, action endpoints, and 31 new daily files through **September 3, 2026** with immutable receipts. The amended gate passes all six infrastructure requirements. The actual ledger still contains **zero events**, so this is data readiness—not alpha evidence—and August is not backfilled.",
    )
    block_by_id["key_findings"].update(
        sourceId="eroya_readiness",
        body="## All amended infrastructure prerequisites pass\n\nThe policy admits only active US common stocks with share-class FIGI, excludes ambiguous ticker-only prices, applies splits causally, and gives unresolved terminal holdings zero provisional value. September 30 remains conditional on a fresh complete month-end capture; a failed capture creates a missed month, not a retrospective signal.",
    )
    eroya_block = {
        "id": "eroya_findings",
        "type": "markdown",
        "sourceId": "eroya_readiness",
        "body": "## Existing-source coverage is sufficient but not complete\n\nThe live active directory contains **13,154 rows**, including **5,318 US common stocks** and **4,182 with share-class FIGI (78.64%)**. On an August 31 diagnostic liquidity/history screen, **1,787 of 1,968 common stocks (90.80%)** retained FIGI and exceeded the 500-name breadth gate. That directory arrived September 4, so the August count checks implementation coverage only. Missing-ID names are excluded rather than assigned provisional identities.",
    }
    upsert(manifest["blocks"], eroya_block)
    coverage_block = {"id": "eroya_coverage_chart_block", "type": "chart", "chartId": "eroya_coverage_chart"}
    upsert(manifest["blocks"], coverage_block)
    # Put new evidence immediately after the readiness table while preserving all existing blocks.
    ids = [block["id"] for block in manifest["blocks"]]
    for wanted in ("eroya_findings", "eroya_coverage_chart_block"):
        item = manifest["blocks"].pop(ids.index(wanted))
        ids.pop(ids.index(wanted))
        insert_at = next(i for i, block in enumerate(manifest["blocks"]) if block["id"] == "readiness_table_block") + 1
        if wanted == "eroya_coverage_chart_block":
            insert_at += 1
        manifest["blocks"].insert(insert_at, item)
        ids = [block["id"] for block in manifest["blocks"]]

    block_by_id = {block["id"]: block for block in manifest["blocks"]}
    block_by_id["scope_definitions"].update(
        sourceId="eroya_readiness",
        body="## Scope and metric definitions\n\nThe source audit covers Eroya reference observations captured September 4, 31 session files from **July 23 through September 3**, **7,441 split events**, **1,092,562 dividend events**, ticker-event capability, and the earlier linked history. A security is eligible only when current type is common stock and share-class FIGI is present. Coverage rates use the stated row-specific denominator. The August 31 join is explicitly diagnostic because its reference observation arrived later. Future-dated announced actions are retained but only information available at each observation can affect its ledger.",
    )
    block_by_id["methodology"].update(
        sourceId="implementation",
        body="## The shadow engine now handles raw prices causally\n\nThe engine requires 64 exact-session closes, applies the frozen 15% volatility target without leverage, reserves transaction costs, and leaves missing entries in cash. For raw Eroya files, returns multiply the execution-date close by `split_to/split_from`, and holdings receive the same share multiplier before valuation. Confirmed dividends enter cash on pay date. Unresolved terminal holdings remain zero-valued and prevent promotion.",
    )
    block_by_id["validation"].update(
        sourceId="tests",
        body="## Forty-one synthetic checks pass; no return claim exists\n\nThe suite covers canonical formulas, ledgers, strict historical and prospective reference contracts, credential redaction, provider-cursor routing, immutable captures, daily/action normalization, nullable-schema reconciliation, split-neutral returns and shares, explicit zero-valued terminal claims and settlement, conservative identity linking, cost reservation, configured future-only readiness, and hash-chain integrity. The admitted security snapshot has **4,180 rows** with zero null/duplicate identity or exchange failures. Separately, **105 of 106** joined split examples were unadjusted-like, zero adjusted-like, and one ambiguous. These checks establish data/accounting invariants only; they do not estimate future IC, return, drawdown, or capacity.",
    )
    block_by_id["limitations"].update(
        body="## Limitations and robustness boundary\n\nThe source still lacks complete merger/liquidation consideration and a vendor delisting return. Zero pending value prevents optimistic bias but can temporarily understate equity; promotion is prohibited until resolution. **181** diagnostic common-stock candidates lacked FIGI and were excluded, changing the AlphaSearch03 population. Two ticker strings carry simultaneous security types in every new file and are excluded completely. A September 4 directory cannot prove August 31 membership, and every future signal requires its own complete capture.",
    )
    block_by_id["next_steps"].update(
        body="## Recommended next steps\n\n1. Run the free-plan cadence within five requests per minute: daily price/action capture and month-end active/inactive directories; query ticker events only for exceptions.\n2. At September 30, rerun identity, ambiguity, arrival, action, calendar, and price checks before signal registration.\n3. Register the first shadow signal only if that capture passes; otherwise record a missed month and wait.\n4. Observe at least 18 rebalances and both frozen market states. No live trading or threshold revision is authorized.\n\nThe checkpointed historical action archive is complete and normalized. Its historical ticker-to-FIGI links remain staging-only, and it does not supply complete terminal consideration.",
    )
    block_by_id["questions"].update(
        body="## Further questions\n\n- Can ticker events resolve every future inactive holding, or will some remain zero-valued and promotion-blocking?\n- Can the five-request-per-minute free allowance complete month-end directory pagination in a predeclared window?\n- Are statement revisions available by accession number before AlphaML01 is considered?",
    )
    ARTIFACT.write_text(json.dumps(artifact, indent=2) + "\n")


if __name__ == "__main__":
    main()
