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
| Real LLM Eval Precision / Recall / Abstention | Reported per run | Baseline recorded in `SUBMISSION_CHECKLIST.md`; multi-page CI gate planned in Next Roadmap |
| Real LLM Eval Cost & Latency | Logged per run | Logged in `data/eval/messy_llm_eval_report.json`; per-model/prompt CI gate planned |
| Bypassable Grounding False Positives | 0 | Enforced by strict unit/section/span checks |
| Ledger Duplicate Write Rate | 0 | Enforced by idempotency keys & webhook dedup |

## Next Roadmap (Post-v3.2.4)

### 1. Typed fund terms with human confirmation
- **Problem:** Offline extraction relies on markers in synthetic PDFs, and term binding relies on text patterns. A differently worded LPA will not work.
- **Build:** A schema for hurdle, carry, catch-up, fees and MFN rules. The LLM fills it with a source quote and page for each field, and a controller confirms it once per fund.
- **Done when:** A second fund with different wording and terms onboards with no code changes, and a missing field blocks the calculation.

### 2. Fuller waterfall mechanics
- **Problem:** The preferred return is a simple single-period figure.
- **Build:** Dated cash flows, compounding preferred return, and European (whole-fund) and American (deal-by-deal) waterfalls.
- **Done when:** Results match hand-checked spreadsheet examples to the cent.

### 3. Shadow-mode reconciliation
- **Problem:** There is no evidence the results match a fund team's own numbers.
- **Build:** Import the team's spreadsheet, compare by LP and tier, and explain each variance. No ledger writes.
- **Done when:** One full quarter runs side by side with every difference explained.

### 4. Harder evaluation and better retrieval
- **Problem:** The eval is 30 short, self-labelled clauses, and keyword retrieval may miss unfamiliar wording.
- **Build:** Long multi-page documents, deduplicated/non-templated clauses (flagging `messy_clauses_32.json` template repeats), a second labeller, separate unguarded model vs. rule-guarded metrics, hybrid search, and an eval gate in CI. Include negations such as `"no discount of 25 bps applies"`.
- **Done when:** Retrieval recall, extraction accuracy, cost and latency are reported for each model or prompt change.

### 5. Reviewer screen
- **Problem:** Approvers cannot easily see why an amount was proposed.
- **Build:** A page showing the tier breakdown, the highlighted source clause, risk flags, and approve or reject with a reason.
- **Done when:** A reviewer can trace any figure to its source without reading code.

### Smaller fixes
- Completed/restored: webhook deduplication, non-dict signed webhook `400`, cross-LP audit denial with existing events, HITL terminal-state re-enqueue protection, and `VersionedLRUCache` eviction tests.
- Add an event ID to the idempotency key, so two real distributions in one quarter do not collide.
- API ingest uses a non-recursive internal helper honoring `WATERFALL_INGEST_MODE` (`offline` or `llm`), with `RuntimeState` override precedence and fail-closed JWT/audit/DB error handling.
