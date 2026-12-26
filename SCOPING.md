# Scoping & Pilot Rollout — FundWaterfallAgent v3.1.0

## System Design Requirements

### Functional Requirements
* **Ingestion & Provenance:** Chunk PDFs deterministically (page-scoped, 900-char window, 150-char overlap) into immutable `DocumentChunk` records (with SHA-256 `chunk_hash`) and extract `ClauseCitation` records scoped to `fund_id` and optional `lp_id` via dual `--mode offline` / `--mode llm` paths.
* **Grounding Gate:** Deterministically verify citations (page, numbers, prompt-injection checks) before math runs; populate `grounding_verified` and `verification_notes`.
* **Waterfall & MFN Math:** Evaluate `LPCommitment` and `WaterfallInput` rules, clamp MFN discounts to `mfn_cap_bps`, and emit audit/risk flags.
* **Append-Only Ledger:** Support `CAPITAL_CALL` (inflow), `DISTRIBUTION` (outflow), `TRUE_UP` (closed-period adjustment), and `REVERSAL` (offset linked via `reverses_key`) inside a single `BEGIN IMMEDIATE` transaction with distinct reversal attribution while keeping closed periods immutable.

* **Maker-Checker HITL:** Stage `AllocationProposal` records in `PENDING_HITL` without overwriting existing or decided proposals, enforce `reviewer_id != proposer_id` atomically via SQLite `BEGIN IMMEDIATE` conditional updates, and gate ledger writes behind `MCPBadge.RED_WRITE_GATED` (verifying `HITLQueue` status is `APPROVED` when supplied).
* **Authentication & Scope Binding:** Require signed HS256 JWTs (`Authorization: Bearer <token>`) binding `sub`, `role`, `fund_id`/`funds`, and `lp_id`/`lps` claims on protected API routes; derive `proposer_id` and `reviewer_id` from `sub`; enforce fund/LP scope on `GET /v1/audit/{proposal_id}` using `fund_id`/`lp_id` recorded on `audit_events`.
* **Webhook Replay & Idempotency:** Deduplicate retries using scoped `idempotency_key` values with per-key locking and atomic `BEGIN IMMEDIATE` commits, validate inbound webhook signatures plus `X-Webhook-Timestamp` skew and JSON payloads with `webhook_deliveries` deduplication, and record `RunTelemetry` (tokens, latency, `prompt_hash`, `chunk_hashes`, retries) per run.

### Non-Functional Requirements
* **Financial Accuracy:** Exact `Decimal` arithmetic (`ROUND_HALF_UP`); no binary floats.
* **Security & Least Privilege:** Fail-closed grounding verification, signed HS256 JWT claim-based tenant/RBAC scoping (including audit trails), fail-closed webhook validation, and strict `GREEN_READ_ONLY` vs. `RED_WRITE_GATED` tool separation.
* **Auditability & Lineage:** Frozen dataclasses for chunks, citations, commitments, inputs, and telemetry, paired with `fund_id`/`lp_id` event scoping and append-only reversal chains.
* **Reliability & Fault Tolerance:** Atomic SQLite write transactions (`BEGIN IMMEDIATE`, `PRAGMA busy_timeout = 5000`), bounded retries, DLQ routing for permanent/exhausted failures, and replay-safe idempotent commits.
* **Observability & Portability:** Structured logs/telemetry and dual-schema readiness (`SQLite` for pilot to `PostgreSQL` + `pgvector` for GA) with `webhook_deliveries` parity.

### Out of Scope (v3.1.0)
* Scanned / OCR PDF ingestion
* Automated outbound wire / ACH cash execution
* Full multi-entity ERP connectors

### Pilot vs. GA Hardening Path

| Dimension | v3.1.0 Pilot (Current) | GA Production Target | ADR Ref |
| :--- | :--- | :--- | :--- |
| **Persistence** | SQLite default (`db/schema.sql`) with `BEGIN IMMEDIATE` atomic writes & `webhook_deliveries` | PostgreSQL + `pgvector` (`db/schema_pg.sql`) | ADR-003, ADR-004, ADR-006, ADR-012 |
| **Ledger Adapter** | In-memory mock (`services/mock_ledger_api.py`) | Durable ERP connector + reconciliation | ADR-004, ADR-007 |
| **API Auth** | Signed HS256 JWT (`Authorization: Bearer <token>`) + timestamped HMAC webhooks | External OIDC/JWKS key rotation + mTLS + rotated secrets | ADR-007, ADR-011, ADR-012 |
| **CI / QA Gates** | Local `pytest` (22 test cases; 20 numbered items in `docs/EVALS.md`) + `.github/workflows/ci.yml` | Required PR checks (`pytest`, `ruff`, `mypy`) | ADR-007 |

## Target Persona & Environment
- **Primary users:** Alternative asset manager GCC fund accountants, LP reporting leads, and controllers.
- **Core workflow:** Ingest LPA/Side Letter/MFN PDFs -> verify grounding & block prompt injections -> compute Decimal waterfall -> maker-checker HITL review (JWT-bound `sub`, non-clobbering enqueue, atomic `BEGIN IMMEDIATE` SoD) -> scope-checked audit retrieval -> idempotent ledger posting with DLQ & atomic reversals.

## Rollout Phases
1. **Shadow Mode (Weeks 1–2):** Run `GREEN_READ_ONLY` extraction and `Decimal` waterfall in parallel with spreadsheets; zero ledger writes.
2. **Gated Staging (Weeks 3–4):** Enable `PENDING_HITL` with non-clobbering enqueue and atomic SoD (`proposer_id != reviewer_id`), HS256 JWT API + audit scope enforcement, timestamped webhook checks, and `mock-ledger-api` fault-injection tests.
3. **Controlled Production (Week 5+):** Switch persistence to PostgreSQL + `pgvector` (`db/schema_pg.sql`), upgrade API auth to external OIDC/JWKS key rotation + mTLS at the gateway, and monitor DLQ alerts.

