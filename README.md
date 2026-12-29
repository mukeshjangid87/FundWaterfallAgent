## Problem Statement

Global alternative asset manager GCCs reconcile quarterly LP payouts across 150-page LPAs, side letters, MFN elections, and portfolio financials for hundreds of LPs. Spreadsheets and naive LLM agents fail in costly, silent ways:

- **Math & covenant errors:** Float rounding drift, missed MFN caps, or mutating already-closed quarters.
- **Hallucinated or poisoned clauses:** Mis-cited page numbers or prompt injections hidden in footnotes.
- **Unsafe ledger writes:** Duplicate postings on retries, unapproved writes, or destructive edits instead of audit trails.

This project resolves those failure modes by keeping LLMs strictly read-only for extraction, computing waterfalls in deterministic `Decimal` (`ROUND_HALF_UP`), gating approvals behind maker-checker HITL (`PENDING_HITL` with SoD), and enforcing idempotent, reversible `RED_WRITE_GATED` ledger commits.

# FundWaterfallAgent

Deterministic-first **Fund Waterfall & LP Covenant Agent** for alternative asset manager GCCs. LLMs extract and propose; pure-`Decimal` code computes; humans approve via maker-checker HITL; and `RED_WRITE_GATED` ledger writes fail closed unless idempotent and signed.

## Architecture

```text
+-------------------------------------------------------------------------+
| Entrypoints: FastAPI (api.py) | CLI Demo (demo_realtime.py) | Eval CLI  |
| Auth: HS256 JWT (sub, role, funds/lps) | X-Request-ID | HMAC webhooks  |
+------------------------------------+------------------------------------+
                                     |
                                     v  [shared orchestration: pipeline.py]
+------------------------------------+------------------------------------+
| [GREEN_READ_ONLY] Ingestion & Grounding (rag.py + strict_grounding.py) |
| - PDFs (LPA, SL, MFN, Q2 Fin) -> 900c/150o chunks + SHA-256 hash       |
| - ACL/RBAC (acl.py) + Versioned LRU Cache (cache.py) + Injection scan |
| - Fail-closed check: doc_ref, page, chunk_hash, quote_span, bps/%/sec |
+-----------------+-----------------------------------+-------------------+
                  | verified citations                | ungrounded + no provenance
                  v                                   x (HTTP 422 / blocked)
+------------------------------------+
| Deterministic Engine (engine.py)   |
| - Decimal (ROUND_HALF_UP)          |
| - Pro-rata, ROC, pref, catch-up,   |
|   carry split, MFN cap, TRUE_UP    |
+-----------------+------------------+
                  | AllocationProposal (PENDING_HITL)
                  v
+------------------------------------+     +------------------------------+
| Governance & Lineage               |     | [RED_WRITE_GATED]            |
| - HITLQueue (hitl.py)              |---->| MCPTool (mcp_tools.py)       |
|   BEGIN IMMEDIATE + SoD            |     | LedgerWriter (ledger.py)     |
| - AuditStore (audit.py)            |     | - Idempotency-Key + retries  |
|   SQLite (pgvector schema in GA)   |     | - DLQ + append-only REVERSAL |
+------------------------------------+     +--------------+---------------+
                                                          |
                                                          v
                                            [Mock / ERP Ledger API]

```


### Authentication & API Access
Protected endpoints (`/v1/ingest`, `/v1/proposals/compute`, `/v1/hitl/{proposal_id}/decision`, `/v1/audit/{proposal_id}`) require a signed **HS256 JWT** via `Authorization: Bearer <token>` (replacing the earlier static `X-API-Key` header).

- **Claims & scoping:** Tokens must include `exp`, `sub` (actor identity), and `role`, with `iss` (`waterfall-auth`) and `aud` (`waterfall-api`) checks. Fund/LP access is enforced from token claims (`fund_id`/`funds`, `lp_id`/`lps`), and `proposer_id` / `reviewer_id` are derived from `sub` rather than caller-supplied request fields.
- **HITL decisions:** Only `CONTROLLER` or `ADMIN` roles may approve or reject proposals.
- **Env vars:** `WATERFALL_JWT_SECRET`, `WATERFALL_JWT_ISSUER`, `WATERFALL_JWT_AUDIENCE` (plus `LEDGER_WEBHOOK_SECRET` for inbound ledger webhooks).

### Ingestion & Extraction Modes
PDF chunking is deterministic and LLM-free (page-scoped `pypdf` text split into 900-char windows with 150-char overlap and SHA-256 chunk hashes). Run with `--mode offline` (0-token regex extraction for CI/checks) or `--mode llm` (synonym retrieval + Claude Haiku, verified via `verify_citation_grounding()` before HITL/ledger gating). See `DECISIONS.md` (ADR-010) for full rationale.

```text
PDFs (LPA / Side Letter / MFN / Q2 Financials)
  -> [GREEN_READ_ONLY] RAG + ACL + Versioned LRU Cache + Grounding Verifier
  -> WaterfallEngine (Decimal ROUND_HALF_UP, MFN cap, closed-period TRUE_UP)
  -> HITLQueue (atomic BEGIN IMMEDIATE, PENDING_HITL, SoD) + AuditStore
  -> [RED_WRITE_GATED] LedgerWriter (Idempotency-Key, retries, DLQ, REVERSAL)
```

## Quick Start

```bash
cp .env.example .env
pip install -e ".[api,dev]"
python -m pytest -q
PYTHONPATH=src python scripts/run_golden_evals.py
PYTHONPATH=src python scripts/demo_realtime.py --mode offline --db :memory:

# With Tokens usage
PYTHONPATH=src python scripts/run_messy_llm_eval.py --live
python -m pytest -v
PYTHONPATH=src python scripts/run_golden_evals.py
PYTHONPATH=src python scripts/demo_realtime.py --mode offline
PYTHONPATH=src python scripts/demo_realtime.py --mode llm       # 2 modes to run the demo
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

## Results & Worked Example
- Waterfall math uses `Decimal` (`ROUND_HALF_UP`) across pro-rata share, return of capital, preferred return, GP catch-up, carry split, and MFN-capped fee offsets.
- Reconcile the worked example against your spreadsheet before approving a distribution; see `SCOPING.md` for release gates and `docs/customer_story.md` for the one-page adoption summary.
- Live LLM eval metrics (precision, recall, abstention, cost, latency, and failure cases) must be populated from real runs on messy, unmarked documents rather than hand-written fixtures.

## Limitations
- Fixture evals (`data/eval/gold_citations.json`) do not substitute for real LLM evals on messy, unmarked PDFs.
- `--mode llm` in the eval runner requires an explicit live/recorded harness and will not silently fall back to offline mode.
- Overrides that bypass grounding require explicit provenance and still route through HITL.


## Documentation
- [SCOPING.md](SCOPING.md) — Problem statement, target KPIs, and rollout phases
- [DECISIONS.md](DECISIONS.md) — Decisions on System Architecture
- [docs/API.md](docs/API.md) — FastAPI endpoints and `curl` walkthrough
- [docs/EVALS.md](docs/EVALS.md) — 35-case golden evals and test inventory (17 pytest cases)
- [docs/customer_story.md](docs/customer_story.md) — Customer problem, assumed baseline and targets, adoption plan
- [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) — Local verification log

## Glossary (Fund Accounting & Private Markets)

| Abbreviation | Meaning |
| :--- | :--- |
| **LP** | Limited Partner (fund investor) |
| **GP** | General Partner (fund manager) |
| **GA** | General Availability |
| **LPA** | Limited Partnership Agreement (governing fund contract) |
| **MFN** | Most-Favored-Nation (side-letter clause letting an LP elect better peer terms, subject to caps) |
| **SL** | Side Letter (bilateral LP-specific amendment to the LPA) |
| **bps** | Basis points (1 bps = 0.01%, so 50 bps = 0.50%) |
| **ROC** | Return of Capital |
| **ERP** | Enterprise Resource Planning |
| **GCC** | Global Capability Center |

