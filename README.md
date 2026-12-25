# FundWaterfallAgent (v3.0.0)

Deterministic-first **Fund Waterfall & LP Covenant Agent** for alternative asset manager GCCs. LLMs extract and propose; pure-`Decimal` code computes; humans approve via maker-checker HITL; and `RED_WRITE_GATED` ledger writes fail closed unless idempotent and signed.

## Architecture

```text
PDFs (LPA / Side Letter / MFN / Q2 Financials)
  -> [GREEN_READ_ONLY] RAG + ACL + Versioned LRU Cache + Grounding Verifier
  -> WaterfallEngine (Decimal ROUND_HALF_UP, MFN cap, closed-period TRUE_UP)
  -> HITLQueue (PENDING_HITL, SoD: proposer_id != reviewer_id) + AuditStore
  -> [RED_WRITE_GATED] LedgerWriter (Idempotency-Key, retries, DLQ, REVERSAL)
```

## Quick Start

```bash
cp .env.example .env
pip install -e ".[api,dev]"
python -m pytest -v                                   # 13 unit & adversarial tests
PYTHONPATH=src python scripts/run_golden_evals.py     # 35-case golden eval scorecard
PYTHONPATH=src python scripts/demo_realtime.py --mode offline
```

## Scope & Known Limitations
- **Out of scope (v3.0.0):** Scanned/OCR PDFs, automated outbound wire/ACH release, and full multi-entity ERP connectors.
- **Pilot trade-offs:** In-memory mock ledger (`services/mock_ledger_api.py`), static `X-API-Key` auth (GA: OIDC/JWT + mTLS), and SQLite default (GA: PostgreSQL + `pgvector`). See `DECISIONS.md` (ADR-007).

## Documentation
- [SCOPING.md](SCOPING.md) — Problem statement, target KPIs, and rollout phases
- [DECISIONS.md](DECISIONS.md) — ADR-001 through ADR-007 and Pilot vs. GA matrix
- [docs/API.md](docs/API.md) — FastAPI endpoints and `curl` walkthrough
- [docs/EVALS.md](docs/EVALS.md) — 35-case golden evals and 13-test inventory
- [docs/FDE_SCORECARD.md](docs/FDE_SCORECARD.md) — 12-item FDE challenge mapping
- [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) — Local verification log
