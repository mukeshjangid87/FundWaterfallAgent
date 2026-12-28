# Scoping & Target KPIs

## Scope
- Deterministic LP waterfall and fee-offset calculations (`ROC`, preferred return, catch-up, carry split, pro-rata, MFN cap) using `Decimal`.
- Fail-closed citation grounding with typed rules and quoted source spans (`quote_span`, `chunk_hash`).
- Single extraction/staging pipeline shared by CLI and API, with HITL approval and idempotent ledger writes.

## Worked Example Checklist
- Cross-check `LPCommitment.pro_rata_share`, `WaterfallBreakdown` tiers, and `quarterly_mgmt_fee` against a spreadsheet workbook (`$10M` vs. `$100M` commitment reconciliation).
- Record exact inputs, rounding mode (`ROUND_HALF_UP`), and closed-period `TRUE_UP` behavior.

## Target KPIs (Release Gates)
| Metric | Target | Current Status |
| :--- | :--- | :--- |
| Real LLM Eval Precision / Recall / Abstention | Reported per run | Pending real messy-doc LLM run (do not fake from fixtures) |
| Real LLM Eval Cost & Latency | Logged per run | Pending real messy-doc LLM run |
| Bypassable Grounding False Positives | 0 | Enforced by strict unit/section/span checks |
| Ledger Duplicate Write Rate | 0 | Enforced by idempotency keys & webhook dedup |
