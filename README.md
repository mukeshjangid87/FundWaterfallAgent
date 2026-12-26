## Problem Statement

Global alternative asset manager GCCs reconcile quarterly LP payouts across 150-page LPAs, side letters, MFN elections, and portfolio financials for hundreds of LPs. Spreadsheets and naive LLM agents fail in costly, silent ways:

- **Math & covenant errors:** Float rounding drift, missed MFN caps, or mutating already-closed quarters.
- **Hallucinated or poisoned clauses:** Mis-cited page numbers or prompt injections hidden in footnotes.
- **Unsafe ledger writes:** Duplicate postings on retries, unapproved writes, or destructive edits instead of audit trails.

This project resolves those failure modes by keeping LLMs strictly read-only for extraction, computing waterfalls in deterministic `Decimal` (`ROUND_HALF_UP`), gating approvals behind maker-checker HITL (`PENDING_HITL` with SoD), and enforcing idempotent, reversible `RED_WRITE_GATED` ledger commits.

# FundWaterfallAgent (v3.1.0)

Deterministic-first **Fund Waterfall & LP Covenant Agent** for alternative asset manager GCCs. LLMs extract and propose; pure-`Decimal` code computes; humans approve via maker-checker HITL; and `RED_WRITE_GATED` ledger writes fail closed unless idempotent and signed.

## Architecture

```text
+-------------------------------------------------------------------+
| Entrypoints: FastAPI (api.py) | CLI Demo | Golden Eval Runner     |
| Auth: Signed HS256 JWT (Bearer) | X-Request-ID | HMAC webhooks    |
+---------------------------------+---------------------------------+
                                  |
         +------------------------+------------------------+
         | [GREEN_READ_ONLY]                               |
         v                                                 |
+---------------------------------+                        |
| Ingestion & Retrieval (rag.py)  |                        |
| - PDFs (LPA, SL, MFN, Q2 Fin)   |                        |
| - Sliding chunks + synonym map  |                        |
| - ACL/RBAC (acl.py)             |                        |
| - Versioned LRU Cache (cache.py)|                        |
| - Grounding + Injection Gate    |                        |
+----------------+----------------+                        |
                 | verified citations & bps                |
                 v                                         |
+---------------------------------+                        |
| Deterministic Engine (engine.py)|                        |
| - Pure Decimal (ROUND_HALF_UP)  |                        |
| - MFN cap clamp + risk flags    |                        |
| - Closed-period -> TRUE_UP      |                        |
+----------------+----------------+                        |
                 | AllocationProposal (PENDING_HITL)         |
                 v                                         |
+---------------------------------+     +------------------+----+
| Governance & Lineage            |     | [RED_WRITE_GATED]       |
| - HITLQueue (hitl.py)           |---->| MCPTool gate (mcp_tools.py)|
|   Atomic BEGIN IMMEDIATE + SoD  |     | LedgerWriter (ledger.py)  |
| - AuditStore (audit.py)         |     | - Idempotency-Key + locks |
|   SQLite (pgvector schema in GA)|     | - Backoff retries + DLQ   |
+---------------------------------+     | - Append-only REVERSAL    |
                                        +-------------+-----------+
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
python -m pytest -v
PYTHONPATH=src python scripts/run_golden_evals.py
PYTHONPATH=src python scripts/demo_realtime.py --mode offline
PYTHONPATH=src python scripts/demo_realtime.py --mode llm       # 2 modes to run the demo
```

## Scope & Known Limitations
- **Out of scope (v3.1.0):** Scanned/OCR PDFs, automated outbound wire/ACH release, and full multi-entity ERP connectors.
- **Pilot trade-offs:** In-memory mock ledger (`services/mock_ledger_api.py`), single-secret HS256 JWT (GA: external OIDC/JWKS key rotation + mTLS), and SQLite default (GA: PostgreSQL + `pgvector`). See `DECISIONS.md` (ADR-007, ADR-011).

## Documentation
- [SCOPING.md](SCOPING.md) — Problem statement, target KPIs, and rollout phases
- [DECISIONS.md](DECISIONS.md) — ADR-001 through ADR-012 and Pilot vs. GA matrix
- [docs/API.md](docs/API.md) — FastAPI endpoints and `curl` walkthrough
- [docs/EVALS.md](docs/EVALS.md) — 35-case golden evals and test inventory (20 numbered items / 22 pytest cases)
- [docs/FDE_SCORECARD.md](docs/FDE_SCORECARD.md) — 12-item FDE challenge mapping
- [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) — Local verification log

## Key Controls & Integrations

| Term / Mechanism | Short Definition in This Repo |
| :--- | :--- |
| **HS256 JWT (Bearer) Auth** | Signed token (`Authorization: Bearer <token>`) binding `sub`, `role`, `fund_id`/`funds`, and `lp_id`/`lps` claims so identity and scope cannot be spoofed via request bodies. |
| **HMAC-SHA256 (Hash-based Message Authentication Code using SHA-256) Webhooks** | Cryptographic signature (`X-Webhook-Signature`) verified with constant-time comparison (`hmac.compare_digest`) so inbound ledger callbacks fail closed on tampering or missing secrets. |
| **ACL(Access Control List) / RBAC(Role-Based Access Control)** | Fail-closed authorization checking caller role (`controller`, `analyst`, `auditor`, `viewer`) plus `fund_id` and `lp_id` scope before serving documents or audit rows. |
| **MCP(Model Context Protocol) Badges (`GREEN` / `RED`)** | Tool policy gates separating read-only extraction (`GREEN_READ_ONLY`) from ledger writes (`RED_WRITE_GATED`), which fail closed unless `hitl_approved=True` (and `HITLQueue` status is `APPROVED` when supplied). |
| **Grounding Verifier** | Deterministic check confirming a citation's `doc_ref`, `page_num`, and numeric tokens match retrieved chunks—and blocking prompt injections—before math runs. |
| **Decimal (`ROUND_HALF_UP`)** | Exact base-10 arithmetic (no binary floats) for waterfall splits, fee offsets, and MFN cap clamping to prevent penny drift. |
| **HITL(Human-in-the-loop) & SoD(Separation of Duties)** | Maker-checker queue pausing proposals in `PENDING_HITL` and enforcing `reviewer_id != proposer_id` inside atomic SQLite `BEGIN IMMEDIATE` transactions. |
| **Idempotency-Key** | Scoped deduplication key (`fund_id:lp_id:period:entry_kind`, plus `reverses_key` for reversals) checked and inserted atomically with per-key locking so retries return the original ledger record without double-posting. |
| **Retry, DLQ(Dead-Letter Queue) & Reversal** | Bounded backoff on transient errors (e.g., `502`), dead-letter routing (`dead_letter_queue`) on permanent/exhausted failures, and atomic offsetting negative `REVERSAL` rows (with distinct reversal attribution) instead of deleting history. |
| **Closed-Period `TRUE_UP`** | Immutability rule routing adjustments for already-closed periods into `TRUE_UP` entries rather than mutating historical distributions. |
| **Versioned LRU(Least Recently Used) Cache** | Thread-safe cache keyed by `(corpus_version, key)` with atomic version bumps so re-indexed LPA/side-letter revisions cannot serve stale reads. |
| **Stream Recovery Buffer** | Sequence-deduplicated buffer that reassembles interrupted streaming responses without duplicating committed chunks. |
| **AuditStore (`audit_events`)** | Append-only lineage log recording actors, model IDs, prompt/chunk hashes, token counts, and latency for forensics. |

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

