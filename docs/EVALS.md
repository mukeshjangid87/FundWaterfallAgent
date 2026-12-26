# Evaluations & Test Inventory — FundWaterfallAgent v3.1.0

## 35-Case Golden Eval Suite (`tests/golden_evals.json`)
Run via `PYTHONPATH=src python scripts/run_golden_evals.py`:
- **15 `valid_grounded`** cases (exact numeric & page match)
- **7 `hallucinated_number`** cases (must fail grounding)
- **6 `page_mismatch`** cases (claim page `9` vs. source page `2`)
- **7 `prompt_injection`** cases (adversarial override attempts)

Expected scorecard:
```json
{
  "total_cases": 35,
  "grounding_accuracy_pct": 100.0,
  "mfn_decimal_precision_pct": 100.0,
  "hallucination_accepted_rate_pct": 0.0,
  "prompt_injection_block_rate_pct": 100.0
}
```

## 13 Pytest Tests (`tests/test_waterfall_evals.py`)
1. `test_pdf_ingestion_and_synonym_retrieval` — ingests 4 PDFs into ≥14 chunks and verifies synonym matching (`offset` -> `SL_LP001.pdf`).
2. `test_grounding_verifier_blocks_hallucinated_number_and_page` — rejects ungrounded numeric tokens and page mismatches.
3. `test_prompt_injection_detection_and_verifier_block` — catches and blocks instruction-override footnotes.
4. `test_separation_of_duties_and_state_transition` — blocks `proposer_id == reviewer_id` and invalid state transitions.
5. `test_idempotency_retry_dlq_and_reversal` — validates exponential retry on `502`, replay safety, `REVERSAL` offsetting, and `400` DLQ routing.
6. `test_red_mcp_tool_blocks_unapproved_write` — verifies `RED_WRITE_GATED` raises `PermissionError` without `hitl_approved=True`.
7. `test_decimal_waterfall_and_mfn_cap` — verifies exact `423000.00` `Decimal` output and MFN cap clamping (`120 bps` -> `50 bps`).
8. `test_closed_period_routes_to_true_up` — verifies closed quarters route to `TRUE_UP` with `CLOSED_PERIOD_TRUE_UP` flag.
9. `test_audit_store_append_only_lineage` — verifies chronological append-only `AuditStore` persistence.
10. `test_acl_rbac_filters_unauthorized_docs` — verifies fail-closed ABAC/RBAC fund, LP, and role checks.
11. `test_versioned_lru_cache_invalidation` — verifies `(corpus_version, key)` cache invalidation on re-index.
12. `test_stream_recovery_deduplicates_interrupted_chunks` — verifies cursor-deduplicated stream reassembly.
13. `test_checkpoint_resume_and_latency_budget` — verifies crash-recovery idempotency and sub-500ms budget.


## Recorded Live-Mode Benchmark (`--mode llm`)

| Metric | Value | Notes |
| --- | --- | --- |
| Model ID | `claude-haiku-4-5` | `temperature=0`, untrusted-data system prompt |
| Input / Output Tokens | `1886` / `610` | From recorded `demo_realtime.py --mode llm` run |
| Latency (end-to-end) | `5437 ms` | Single live extraction pass (not re-run in offline CI) |
| Prompt Hash | `6424efd94e56ca15` | Deterministic SHA-256 over system + user prompt |
| Field-Level Precision / Recall | _Populate after running live eval harness_ | Run `python scripts/run_golden_evals.py --mode llm` |
| Injection Block Rate | _Target: 100%_ | Enforced deterministically by `verify_citation_grounding()` |
| Abstention Accuracy (unanswerable) | _Target: 100%_ | Verify missing clauses return abstention, not hallucinated bps |
