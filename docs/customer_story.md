# Customer Story: Fund Operations & LP Reporting

## Who Hurts
Fund controllers, partner solutions/operations leads, and auditors reconciling quarterly LP distributions against side letters, MFN elections, and closed-period adjustments.

## Baseline Effort
Manual spreadsheet-to-PDF cross-checking across funds and LPs, ad-hoc email/ticket approvals, and high rework when a fee discount or prior-quarter true-up is caught late.

## Success Metric
- Zero ungrounded or mismatched citations staged/posted without explicit provenance.
- Exact `Decimal` reconciliation between the waterfall engine and the controller's spreadsheet model.
- Zero duplicate ledger writes across retries and webhook replays.

## What We Cut & Why
- **Removed duplicate orchestration paths:** Consolidated extraction, grounding checks, and staging behind one pipeline instead of drifting CLI and API glue.
- **Cut permissive pass-throughs:** Replaced flag-only grounding warnings with blocking checks on unit/section mismatches and missing `quote_span` / `chunk_hash` lineage.
- **Kept non-target subsystems untouched:** Left audit, HITL, and ledger persistence intact to avoid regressions.

## How Adoption Works
1. **Shadow run (read-only):** Ingest fund PDFs, run the single extraction pipeline, and compare `WaterfallBreakdown` outputs against the spreadsheet workbook.
2. **Gated staging:** Turn on fail-closed grounding and require `override_provenance` for any exception.
3. **Maker-checker rollout:** Route proposals through HITL approval before idempotent ledger posting, starting with one fund/quarter.

## Assumed Business Impact & Targets (Assumptions)
- **Baseline effort (Assumption):** ~24 hours per quarter per fund reconciling LP distributions, side-letter discounts, MFN caps, and prior-period true-ups across spreadsheets.
- **Target effort (Assumption):** ~6 hours per quarter per fund (75% reduction in manual reconciliation time) once shadow runs pass controller sign-off.
- **Rework & defect target (Assumption):** <1% of quarterly LP allocations requiring post-close `REVERSAL` entries, with 0 duplicate ledger writes across retries.
