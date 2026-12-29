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

## Pytest Suite
| File | Cases | Covers |
| :--- | :--- | :--- |
| `tests/test_access_control.py` | 11 | RBAC/scope isolation, exact `exp`/`nbf` JWT checks, empty-audit scope guard, `closed_periods` DB error propagation, invalid decimal `422`, webhook secret precedence, strict grounding import, signed non-dict webhook `400`, webhook replay deduplication, cross-LP audit denial with existing events |
| `tests/test_strict_grounding_and_evals.py` | 2 | BPS/section collision rejection, eval metrics and `--mode llm` flag enforcement |
| `tests/test_term_binding_and_close.py` | 5 | LPA term binding, explicit `closed_periods` table without ledger inference, 30-clause corpus uniqueness, period close seeding/blocking, `paid_in_capital` fallback suppression |
| `tests/test_waterfall_evals.py` | 4 | Waterfall breakdown & `$10M` vs. `$100M` reconciliation, quote-span/chunk-hash/unit grounding, fail-closed staging & provenance override, happy-path verified citations |
| `tests/test_waterfall_regressions.py` | 7 | GP catch-up (full & partial), separation of duties & state transitions, idempotency/retry/DLQ/reversal, ACL/cache/streaming/MCP gate, HITL terminal-state re-enqueue protection, `VersionedLRUCache` eviction & recency |
