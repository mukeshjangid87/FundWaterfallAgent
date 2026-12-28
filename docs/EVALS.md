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

## 15 Pytest Cases
| File | Cases | Covers |
| :--- | :--- | :--- |
| `tests/test_waterfall_evals.py` | 3 | Waterfall breakdown, grounding, fail-closed staging |
| `tests/test_waterfall_regressions.py` | 5 | GP catch-up, separation of duties, idempotency and reversal, ACL, cache, MCP gate |
| `tests/test_review_v3_2_4.py` | 5 | LPA term binding, period close, eval corpus, paid-in capital |
| `tests/test_strict_grounding_and_evals.py` | 2 | Unit-aware grounding, eval flags |

## Recorded Live-Mode Benchmark (`--mode llm`)

| Metric | Value | Notes |
| --- | --- | --- |
| Model ID | `claude-haiku-4-5` | `temperature=0`, untrusted-data system prompt |
| Input / Output Tokens | `1886` / `610` | From recorded `demo_realtime.py --mode llm` run |
| Latency (end-to-end) | `5512 ms` | Matches recorded `SUBMISSION_CHECKLIST.md` `demo_realtime.py --mode llm` run |
| Prompt Hash | `6424efd94e56ca15` | Deterministic SHA-256 over system + user prompt |
| Injection Block Rate | _Target: 100%_ | Enforced deterministically by `verify_citation_grounding()` |
| Abstention Accuracy (unanswerable) | _Target: 100%_ | Verify missing clauses return abstention, not hallucinated bps |


