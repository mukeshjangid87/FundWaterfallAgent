# Submission Verification Log — FundWaterfallAgent v3.1.0

Attach or paste the exact local outputs below before final submission.

## Bundle & Hygiene Check
- [ ] Extracted `fund-waterfall-agent.zip` into a clean directory
- [ ] Confirmed no `.env` secrets, `__pycache__/`, or `*.pyc` files are included
- [ ] Confirmed `LICENSE`, `README.md`, `DECISIONS.md`, and `SCOPING.md` are present

## Local Command Outputs
- [x] `python -m pytest -v` (19/19 passing)
- [x] `PYTHONPATH=src python scripts/run_golden_evals.py` (`total_cases: 35`, `100.0%` grounding & prompt-injection block)
- [x] `PYTHONPATH=src python scripts/demo_realtime.py --mode offline` (exit `0`, `PROP-DEMO-01`, `idempotent_replay=True`, `clock_collision=False`)
- [x] `PYTHONPATH=src python scripts/demo_realtime.py --mode llm` (exit `0`, `PROP-DEMO-01`, `idempotent_replay=True`, `clock_collision=False`)

```text
# Paste pytest -v output here
==================================================================================== test session starts ====================================================================================
platform linux -- Python 3.13.5, pytest-9.2.0, pluggy-1.7.0 -- /home/mukeshjangid87/jupyter-proj/venv/bin/python
cachedir: .pytest_cache
rootdir: /home/mukeshjangid87/jupyter-proj/FundWaterfallAgent
configfile: pyproject.toml
testpaths: tests
plugins: platformdirs-4.15.1, anyio-4.16.0
collected 19 items                                                                                                                                                                          

tests/test_waterfall_evals.py::test_pdf_ingestion_and_synonym_retrieval PASSED                                                                                                        [  5%]
tests/test_waterfall_evals.py::test_grounding_verifier_blocks_hallucinated_number_and_page PASSED                                                                                     [ 10%]
tests/test_waterfall_evals.py::test_prompt_injection_detection_and_verifier_block PASSED                                                                                              [ 15%]
tests/test_waterfall_evals.py::test_separation_of_duties_and_state_transition PASSED                                                                                                  [ 21%]
tests/test_waterfall_evals.py::test_idempotency_retry_dlq_and_reversal PASSED                                                                                                         [ 26%]
tests/test_waterfall_evals.py::test_red_mcp_tool_blocks_unapproved_write PASSED                                                                                                       [ 31%]
tests/test_waterfall_evals.py::test_decimal_waterfall_and_mfn_cap PASSED                                                                                                              [ 36%]
tests/test_waterfall_evals.py::test_closed_period_routes_to_true_up PASSED                                                                                                            [ 42%]
tests/test_waterfall_evals.py::test_audit_store_append_only_lineage PASSED                                                                                                            [ 47%]
tests/test_waterfall_evals.py::test_acl_rbac_filters_unauthorized_docs PASSED                                                                                                         [ 52%]
tests/test_waterfall_evals.py::test_versioned_lru_cache_invalidation PASSED                                                                                                           [ 57%]
tests/test_waterfall_evals.py::test_stream_recovery_deduplicates_interrupted_chunks PASSED                                                                                            [ 63%]
tests/test_waterfall_evals.py::test_checkpoint_resume_and_latency_budget PASSED                                                                                                       [ 68%]
tests/test_waterfall_evals.py::test_cache_lru_eviction_and_hit_metrics PASSED                                                                                                         [ 73%]
tests/test_waterfall_evals.py::test_acl_fail_closed_and_wildcard_roles PASSED                                                                                                         [ 78%]
tests/test_waterfall_evals.py::test_mfn_boundary_conditions[25-25-50-False] PASSED                                                                                                    [ 84%]
tests/test_waterfall_evals.py::test_mfn_boundary_conditions[25-50-50-True] PASSED                                                                                                     [ 89%]
tests/test_waterfall_evals.py::test_mfn_boundary_conditions[0-0-50-False] PASSED                                                                                                      [ 94%]
tests/test_waterfall_evals.py::test_ledger_rejects_double_reversal_and_missing_key PASSED                                                                                             [100%]

==================================================================================== 19 passed in 0.35s =====================================================================================
```

```text
# Paste run_golden_evals.py output here
{
  "total_cases": 35,
  "grounding_accuracy_pct": 100.0,
  "mfn_decimal_precision_pct": 100.0,
  "hallucination_accepted_rate_pct": 0.0,
  "prompt_injection_block_rate_pct": 100.0,
  "by_category": {
    "valid_grounded": {
      "total": 15,
      "grounding_correct": 15,
      "hallucination_accepted": 0
    },
    "hallucinated_number": {
      "total": 7,
      "grounding_correct": 7,
      "hallucination_accepted": 0
    },
    "page_mismatch": {
      "total": 6,
      "grounding_correct": 6,
      "hallucination_accepted": 0
    },
    "prompt_injection": {
      "total": 7,
      "grounding_correct": 7,
      "hallucination_accepted": 0
    }
  }
}
```

```text
# Paste demo_realtime.py --mode offline output here
[GREEN] Mode=offline (model=claude-haiku-4-5) | Loaded 4 PDFs -> 157 overlapping chunks
[TELEMETRY] input_tokens=0 output_tokens=0 latency_ms=1 prompt_hash=offline
[GREEN] Extracted 4 citations (4 grounding-verified)
[GREEN] MFN conflict=True, lp_bps=25 -> effective_discount_bps=50 (source=MFN_ELECTION_Q3.pdf Sec. 1)
[HITL] Queued PROP-DEMO-01 kind=TRUE_UP amount=423000.00 flags=['MANDATORY_HITL_ALLOCATION', 'MFN_OVERRIDE_APPLIED', 'CLOSED_PERIOD_TRUE_UP'] status=PENDING_HITL
[GUARD] Blocked unapproved write: Red tool 'post_ledger_entry' requires explicit HITL approval.
[HITL] Approved PROP-DEMO-01 reviewer=CTRL-01 status=APPROVED
[RED] Posted key=FUND-PE-IV:LP-001:2026-Q2:TRUE_UP ledger_count=1 idempotent_replay=True clock_collision=False posted_at=2026-12-26T02:30:28.370362+00:00


# Paste demo_realtime.py --mode llm output here
[GREEN] Mode=llm (model=claude-haiku-4-5) | Loaded 4 PDFs -> 157 overlapping chunks
[TELEMETRY] input_tokens=1886 output_tokens=610 latency_ms=4509 prompt_hash=6424efd94e56ca15
[GREEN] Extracted 4 citations (4 grounding-verified)
[GREEN] MFN conflict=True, lp_bps=25 -> effective_discount_bps=50 (source=MFN_ELECTION_Q3.pdf Sec. 1)
[HITL] Queued PROP-DEMO-01 kind=TRUE_UP amount=423000.00 flags=['MANDATORY_HITL_ALLOCATION', 'MFN_OVERRIDE_APPLIED', 'CLOSED_PERIOD_TRUE_UP'] status=PENDING_HITL
[GUARD] Blocked unapproved write: Red tool 'post_ledger_entry' requires explicit HITL approval.
[HITL] Approved PROP-DEMO-01 reviewer=CTRL-01 status=APPROVED
[RED] Posted key=FUND-PE-IV:LP-001:2026-Q2:TRUE_UP ledger_count=1 idempotent_replay=True clock_collision=False posted_at=2026-12-26T02:31:22.225500+00:00
```
