# Submission Verification Log — FundWaterfallAgent v3.2.4

Attach or paste the exact local outputs below before final submission.

## Bundle & Hygiene Check
- [x] Extracted `fund-waterfall-agent.zip` into a clean directory
- [x] Confirmed no `.env` secrets, `__pycache__/`, or `*.pyc` files are included
- [x] Confirmed `LICENSE`, `README.md`, `DECISIONS.md`, and `SCOPING.md` are present

## Local Command Outputs
- [x] `python scripts/run_messy_llm_eval.py --live` (reports no failures)
- [x] `python -m pytest -v` (all passing)
- [x] `PYTHONPATH=src python scripts/run_golden_evals.py` (`total_cases: 35`, `100.0%` grounding & prompt-injection block)
- [x] `PYTHONPATH=src python scripts/demo_realtime.py --mode offline` (exit `0`, `PROP-DEMO-01`, `idempotent_replay=True`, `clock_collision=False`)
- [x] `PYTHONPATH=src python scripts/demo_realtime.py --mode llm` (exit `0`, `PROP-DEMO-01`, `idempotent_replay=True`, `clock_collision=False`)
```
text
# python scripts/run_messy_llm_eval.py --live
{
  "mode": "live-anthropic",
  "model_id": "claude-haiku-4-5",
  "total_cases": 30,
  "precision": 1.0,
  "recall": 1.0,
  "f1": 1.0,
  "abstention_rate": 0.7333,
  "rule_guard_note": "M-01 requires_commitment_input guard is deterministic/rule-based, not model success.",
  "input_tokens": 2989,
  "output_tokens": 2480,
  "estimated_cost_usd": 0.015389,
  "latency_ms": 41069,
  "raw_responses_path": "data/eval/messy_llm_raw_responses.json",
  "failures": []
}
```

```text
# pytest -v output here
================================================== test session starts ===================================================
platform linux -- Python 3.13.5, pytest-9.2.0, pluggy-1.7.0 -- /home/mukeshjangid87/jupyter-proj/venv/bin/python
cachedir: .pytest_cache
rootdir: /home/mukeshjangid87/jupyter-proj/FundWaterfallAgent
configfile: pyproject.toml
testpaths: tests
plugins: platformdirs-4.15.1, anyio-4.16.0
collected 29 items                                                                                                       

tests/test_access_control.py::test_viewer_cannot_propose PASSED                                                    [  3%]
tests/test_access_control.py::test_controller_of_another_fund_cannot_approve PASSED                                [  6%]
tests/test_access_control.py::test_jwt_exp_exact_boundary_and_nbf_enforced PASSED                                  [ 10%]
tests/test_access_control.py::test_audit_empty_unknown_proposal_requires_scope PASSED                              [ 13%]
tests/test_access_control.py::test_closed_periods_db_error_propagates PASSED                                       [ 17%]
tests/test_access_control.py::test_compute_request_invalid_decimal_returns_422 PASSED                              [ 20%]
tests/test_access_control.py::test_configure_runtime_webhook_secret_precedence PASSED                              [ 24%]
tests/test_access_control.py::test_strict_grounding_direct_import PASSED                                           [ 27%]
tests/test_access_control.py::test_webhook_non_dict_payload_returns_400 PASSED                                     [ 31%]
tests/test_access_control.py::test_webhook_replay_deduplication PASSED                                             [ 34%]
tests/test_access_control.py::test_audit_cross_lp_denial_with_existing_events PASSED                               [ 37%]
tests/test_strict_grounding_and_evals.py::test_rejects_bps_mismatch_and_section_number_collision PASSED            [ 41%]
tests/test_strict_grounding_and_evals.py::test_metrics_and_eval_script_honors_mode_llm_flag PASSED                 [ 44%]
tests/test_term_binding_and_close.py::test_lpa_term_binding_blocks_99_pct_hurdle_and_carry_without_override PASSED [ 48%]
tests/test_term_binding_and_close.py::test_explicit_closed_periods_table_and_no_ledger_inference PASSED            [ 51%]
tests/test_term_binding_and_close.py::test_messy_clauses_30_corpus_distinct PASSED                                 [ 55%]
tests/test_term_binding_and_close.py::test_close_period_endpoint_seeds_fund_and_blocks_missing_lpa_terms PASSED    [ 58%]
tests/test_term_binding_and_close.py::test_compute_request_paid_in_capital_suppresses_commitment_fallback PASSED   [ 62%]
tests/test_waterfall_evals.py::test_waterfall_breakdown_and_10m_vs_100m_reconciliation PASSED                      [ 65%]
tests/test_waterfall_evals.py::test_quote_span_chunk_hash_and_unit_aware_grounding PASSED                          [ 68%]
tests/test_waterfall_evals.py::test_fail_closed_staging_and_provenance_override PASSED                             [ 72%]
tests/test_waterfall_evals.py::test_compute_and_stage_proposal_happy_path_verified_citations PASSED                [ 75%]
tests/test_waterfall_regressions.py::test_gp_carry_not_double_counted_full_catchup PASSED                          [ 79%]
tests/test_waterfall_regressions.py::test_partial_catchup_splits_tier3_with_lp PASSED                              [ 82%]
tests/test_waterfall_regressions.py::test_separation_of_duties_and_state_transition PASSED                         [ 86%]
tests/test_waterfall_regressions.py::test_idempotency_retry_dlq_and_reversal PASSED                                [ 89%]
tests/test_waterfall_regressions.py::test_acl_cache_streaming_and_red_mcp_gate PASSED                              [ 93%]
tests/test_waterfall_regressions.py::test_hitl_reenqueue_terminal_state_protected PASSED                           [ 96%]
tests/test_waterfall_regressions.py::test_versioned_lru_cache_eviction_and_recency PASSED                          [100%]

=================================================== 29 passed in 1.13s ===================================================```text
# run_golden_evals.py output here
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
# demo_realtime.py --mode offline output here
[GREEN] Mode=offline (model=deterministic-offline) | Loaded 4 PDFs -> 157 chunks
[GREEN] Extracted 4 citations (4 grounding-verified)
[HITL] Queued PROP-DEMO-01 kind=TRUE_UP amount=175000.00
[GUARD] Blocked unapproved write: Red tool 'post_ledger_entry' requires explicit HITL approval.
[RED] Posted key=FUND-PE-IV:LP-001:2026-Q2:TRUE_UP replay=True

# demo_realtime.py --mode llm output here
[GREEN] Mode=llm (model=claude-haiku-4-5) | Loaded 4 PDFs -> 157 chunks
[GREEN] Extracted 4 citations (4 grounding-verified)
[HITL] Queued PROP-DEMO-01 kind=TRUE_UP amount=175000.00
[GUARD] Blocked unapproved write: Red tool 'post_ledger_entry' requires explicit HITL approval.
[HITL] PROP-DEMO-01 already APPROVED (reusing persisted state)
[RED] Posted key=FUND-PE-IV:LP-001:2026-Q2:TRUE_UP replay=True
```

```
text
# Test is as a real mockup server and see requests access
[Terminal 1] To run it as a real server: uvicorn waterfall_agent.api:app --reload
[Terminal 2] 
curl -i http://127.0.0.1:8000/healthz   # 200
curl -i -X POST http://127.0.0.1:8000/v1/ingest # 401
HTTP/1.1 200 OK
date: Tue, 29 Dec 2026 13:42:52 GMT
server: uvicorn
content-length: 41
content-type: application/json
x-request-id: 27bf2360-dfb7-4940-9a5c-46cc4eb23a03

{"status":"ok","service":"waterfall-api"}HTTP/1.1 401 Unauthorized
date: Tue, 29 Dec 2026 13:42:52 GMT
server: uvicorn
content-length: 37
content-type: application/json
x-request-id: bc20b586-5c0d-492b-9a9e-79d19d995a03

```
- Eval note: 30 hand-written cases, self-labelled (not general accuracy); `M-01` raw LLM output was a false positive (`model_precision: 0.9`, `model_f1: 0.9474`) before the `requires_commitment_input` guard. `messy_clauses_32.json` contains templated repeats flagged via `is_templated_duplicate`.
