# Scoping & Pilot Rollout — FundWaterfallAgent v3.0.0

## System Design Requirements

### Functional Requirements
* **Ingestion & Provenance:** Chunk PDFs into immutable `DocumentChunk` records (with `chunk_hash`) and extract `ClauseCitation` records scoped to `fund_id` and optional `lp_id`.
* **Grounding Gate:** Deterministically verify citations (page, numbers, prompt-injection checks) before math runs; populate `grounding_verified` and `verification_notes`.
* **Waterfall & MFN Math:** Evaluate `LPCommitment` and `WaterfallInput` rules, clamp MFN discounts to `mfn_cap_bps`, and emit audit/risk flags.
* **Append-Only Ledger:** Support `CAPITAL_CALL` (inflow), `DISTRIBUTION` (outflow), `TRUE_UP` (closed-period adjustment), and `REVERSAL` (offset linked via `reverses_key`) while keeping closed periods immutable.
* **Maker-Checker HITL:** Stage `AllocationProposal` records in `PENDING_HITL`, enforce `reviewer_id != proposer_id`, and gate ledger writes behind `MCPBadge.RED_WRITE_GATED`.
* **Idempotency & Telemetry:** Deduplicate retries using scoped `idempotency_key` values and record `RunTelemetry` (tokens, latency, `prompt_hash`, `chunk_hashes`, retries) per run.

### Non-Functional Requirements
* **Financial Accuracy:** Exact `Decimal` arithmetic (`ROUND_HALF_UP`); no binary floats.
* **Security & Least Privilege:** Fail-closed grounding verification, tenant/RBAC scoping, and strict `GREEN_READ_ONLY` vs. `RED_WRITE_GATED` tool separation.
* **Auditability & Lineage:** Frozen dataclasses for chunks, citations, commitments, inputs, and telemetry, paired with append-only reversal chains.
* **Reliability & Fault Tolerance:** Bounded retries, DLQ routing for permanent/exhausted failures, and replay-safe idempotent commits.
* **Observability & Portability:** Structured logs/telemetry and dual-schema readiness (`SQLite` for pilot to `PostgreSQL` + `pgvector` for GA).

### Out of Scope (v3.0.0)
* Scanned / OCR PDF ingestion
* Automated outbound wire / ACH cash execution

### Pilot vs. GA Hardening Path

| Dimension | v3.0.0 Pilot (Current) | GA Production Target | ADR Ref |
| :--- | :--- | :--- | :--- |
| **Persistence** | SQLite default (`db/schema.sql`) | PostgreSQL + `pgvector` (`db/schema_pg.sql`) | ADR-006, ADR-007 |
| **Ledger Adapter** | In-memory mock (`services/mock_ledger_api.py`) | Durable ERP connector + reconciliation | ADR-004, ADR-007 |
| **API Auth** | Static `X-API-Key` + fail-closed HMAC webhooks | OIDC/JWT + mTLS + rotated secrets | ADR-007 |
| **CI / QA Gates** | Local `pytest` + `.github/workflows/ci.yml` | Required PR checks (`pytest`, `ruff`, `mypy`) | ADR-007 |


## Target Persona & Environment
- **Primary users:** Alternative asset manager GCC fund accountants, LP reporting leads, and controllers.
- **Core workflow:** Ingest LPA/Side Letter/MFN PDFs -> verify grounding & block prompt injections -> compute Decimal waterfall -> maker-checker HITL review -> idempotent ledger posting with DLQ & reversals.

## Rollout Phases
1. **Shadow Mode (Weeks 1–2):** Run `GREEN_READ_ONLY` extraction and `Decimal` waterfall in parallel with spreadsheets; zero ledger writes.
2. **Gated Staging (Weeks 3–4):** Enable `PENDING_HITL` with SoD (`proposer_id != reviewer_id`) and `mock-ledger-api` fault-injection tests.
3. **Controlled Production (Week 5+):** Switch persistence to PostgreSQL + `pgvector` (`db/schema_pg.sql`), enforce OIDC/JWT auth at API gateway, and monitor DLQ alerts.

