# Evaluations & Test Inventory — FundWaterfallAgent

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

## 20 Pytest Cases
| File | Cases | Covers |
| :--- | :--- | :--- |
| `tests/test_waterfall_evals.py` | 3 | Waterfall breakdown, grounding, fail-closed staging |
| `tests/test_waterfall_regressions.py` | 5 | GP catch-up, separation of duties, idempotency and reversal, ACL, cache, MCP gate |
| `tests/test_term_binding_and_close.py` | 5 | LPA term binding, period close, eval corpus, paid-in capital |
| `tests/test_strict_grounding_and_evals.py` | 2 | Unit-aware grounding, eval flags |
| `tests/test_access_control.py` | 5 | RBAC/scope isolation, exact `exp`/`nbf` JWT checks, empty-audit scope guard, `closed_periods` DB error propagation |
