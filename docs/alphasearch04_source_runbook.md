# AlphaSearch04 Eroya Source Runbook

## Purpose and boundary

This runbook keeps AlphaSearch04's prospective source evidence current under
Eroya's free-plan limit of five requests per minute. It produces research-only
files and ledger inputs. It does not place orders or connect to a broker.

The scripts default to five requests per minute. A higher value may be supplied
only while the account dashboard explicitly shows a higher active entitlement.
The API key belongs in ignored `.env` as `EROYA_API_KEY`; never paste a key into
commands, reports, receipts, or chat.

## Daily completed-session capture

After Eroya has published the prior session, load `.env`, then run:

```bash
PYTHONPATH=src .venv/bin/python scripts/collect_eroya_daily_files.py \
  --start YYYY-MM-DD --end YYYY-MM-DD

PYTHONPATH=src .venv/bin/python scripts/collect_eroya_actions.py \
  --start YYYY-MM-DD --end YYYY-MM-DD --skip-ticker-event-sample
```

The price operation normally uses two requests: one listing and one presigned-
URL request. Same-date split and dividend queries normally use one page each.
Run the commands serially. If pagination makes the action pull incomplete,
resume the saved directory with `--resume-dir`; do not delete partial pages.

Normalize and audit the resulting daily capture:

```bash
PYTHONPATH=src .venv/bin/python scripts/normalize_eroya_daily_capture.py \
  artifacts/alphasearch04/source_captures/eroya_daily/<capture-id>
```

Every downloaded file must match the listed byte count and have a source
publication timestamp, retrieval timestamp, and SHA-256. A ticker-date conflict
excludes the whole ticker for that observation; it is never resolved by choosing
the more plausible price.

## Month-end security capture

After the month-end daily file is complete and before signal registration, run
both directory states:

```bash
PYTHONPATH=src .venv/bin/python scripts/collect_eroya_reference.py --active true
PYTHONPATH=src .venv/bin/python scripts/collect_eroya_reference.py --active false
```

The directory is paginated, so the default pacing may take several minutes.
Only an active US common-stock row with a non-null `share_class_figi` is
eligible. CIK, ticker, or a price-gap episode is not a substitute. Query the
ticker-event endpoint only when a held or candidate ticker changes/disappears.

## Signal admission

Before registering the month-end signal, rerun the readiness audit with the new
capture paths and verify:

1. price sessions and manifests are complete through month-end;
2. invalid rows are zero after deterministic validation;
3. every admitted ticker-date is unique;
4. every candidate has current common-stock type, active exchange status, and
   share-class FIGI;
5. all execution-date splits and known payable dividends have arrived; and
6. no unresolved terminal holding is being assigned a positive value.

If any check fails, register no signal for that month. Do not backfill after the
source is repaired. The first permissible date remains September 30, 2026, and
only if its own capture passes.

## Terminal events

When a held ticker disappears or becomes inactive:

- forbid a new entry;
- query its ticker-event record and the inactive directory;
- apply confirmed successor shares or cash only when observed;
- keep provisional value at zero while unresolved; and
- block any promotion decision until every terminal event resolves.
