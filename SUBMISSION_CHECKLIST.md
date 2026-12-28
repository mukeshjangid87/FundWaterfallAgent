# Submission Verification Log — FundWaterfallAgent v3.2.4

Attach or paste the exact local outputs below before final submission.

## Bundle & Hygiene Check
- [x] Extracted `fund-waterfall-agent.zip` into a clean directory
- [x] Confirmed no `.env` secrets, `__pycache__/`, or `*.pyc` files are included
- [x] Confirmed `LICENSE`, `README.md`, `DECISIONS.md`, and `SCOPING.md` are present

## Local Command Outputs
- [x] `python scripts/run_messy_llm_eval.py --live (reports no failures)
- [x] `python -m pytest -v` (15/15 passing)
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
collected 15 items                                                                                                       

tests/test_review_v3_2_4.py::test_lpa_term_binding_blocks_99_pct_hurdle_and_carry_without_override PASSED          [  6%]
tests/test_review_v3_2_4.py::test_explicit_closed_periods_table_and_no_ledger_inference PASSED                     [ 13%]
tests/test_review_v3_2_4.py::test_messy_clauses_30_corpus_distinct PASSED                                          [ 20%]
tests/test_review_v3_2_4.py::test_close_period_endpoint_seeds_fund_and_blocks_missing_lpa_terms PASSED             [ 26%]
tests/test_review_v3_2_4.py::test_compute_request_paid_in_capital_suppresses_commitment_fallback PASSED            [ 33%]
tests/test_strict_grounding_and_evals.py::test_rejects_bps_mismatch_and_section_number_collision PASSED            [ 40%]
tests/test_strict_grounding_and_evals.py::test_metrics_and_eval_script_honors_mode_llm_flag PASSED                 [ 46%]
tests/test_waterfall_evals.py::test_waterfall_breakdown_and_10m_vs_100m_reconciliation PASSED                      [ 53%]
tests/test_waterfall_evals.py::test_quote_span_chunk_hash_and_unit_aware_grounding PASSED                          [ 60%]
tests/test_waterfall_evals.py::test_fail_closed_staging_and_provenance_override PASSED                             [ 66%]
tests/test_waterfall_regressions.py::test_gp_carry_not_double_counted_full_catchup PASSED                          [ 73%]
tests/test_waterfall_regressions.py::test_partial_catchup_splits_tier3_with_lp PASSED                              [ 80%]
tests/test_waterfall_regressions.py::test_separation_of_duties_and_state_transition PASSED                         [ 86%]
tests/test_waterfall_regressions.py::test_idempotency_retry_dlq_and_reversal PASSED                                [ 93%]
tests/test_waterfall_regressions.py::test_acl_cache_streaming_and_red_mcp_gate PASSED                              [100%]

=================================================== 15 passed in 0.77s ===================================================

```text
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

- Eval note: 30 hand-written cases, self-labelled (not general accuracy).
- Rule-guard note: M-01 abstention when commitment input is missing is enforced by a deterministic rule guard, not LLM classification; re-run `run_messy_llm_eval.py --live` and replace the JSON block below so abstention_rate (~0.7333) matches the report.
