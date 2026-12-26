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

## 22 Pytest Tests (`tests/test_waterfall_evals.py` — 20 numbered inventory items; 2 duplicate entries removed)
> Note: The numbered list below has **20** entries (strict parity with the 2 duplicate placeholders removed), while `pytest` collects **22** test cases because `test_mfn_boundary_conditions` is parametrized into 3 cases.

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
14. `test_cache_lru_eviction_and_hit_metrics` — verifies LRU eviction order, hit/miss counters, and `corpus_version` isolation.
15. `test_acl_fail_closed_and_wildcard_roles` — verifies empty scopes fail closed and wildcard `*` controller grants work as expected.
16. `test_mfn_boundary_conditions` — parametrized check of MFN conflict flags and cap clamping at `0`, `25`, and `50 bps`.
17. `test_ledger_rejects_double_reversal_and_missing_key` — rejects duplicate reversals and unknown `original_key` lookups.
18. `test_hitl_no_clobber_on_reenqueue` — ensures re-enqueueing an already-decided proposal does not overwrite HITL state.
19. `test_audit_scope_enforcement_and_webhook_dedup` — verifies JWT scope `403` on cross-fund/LP audit reads and `webhook_deliveries` deduplication.
20. `test_ledger_reversal_preserves_attribution` — verifies reversal entries record distinct reviewer/proposer attribution and negated amounts.

## Recorded Live-Mode Benchmark (`--mode llm`)

| Metric | Value | Notes |
| --- | --- | --- |
| Model ID | `claude-haiku-4-5` | `temperature=0`, untrusted-data system prompt |
| Input / Output Tokens | `1886` / `610` | From recorded `demo_realtime.py --mode llm` run |
| Latency (end-to-end) | `5512 ms` | Matches recorded `SUBMISSION_CHECKLIST.md` `demo_realtime.py --mode llm` run |
| Prompt Hash | `6424efd94e56ca15` | Deterministic SHA-256 over system + user prompt |
| Field-Level Precision / Recall | _Populate after running live eval harness_ | Run `python scripts/run_golden_evals.py --mode llm` |
| Injection Block Rate | _Target: 100%_ | Enforced deterministically by `verify_citation_grounding()` |
| Abstention Accuracy (unanswerable) | _Target: 100%_ | Verify missing clauses return abstention, not hallucinated bps |


