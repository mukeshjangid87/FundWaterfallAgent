# Architectural Decisions (ADR) — FundWaterfallAgent v3.0.0

## ADR-001: Deterministic Decimal Financial Engine
- **Context:** Fund waterfalls, fee discounts, and MFN adjustments require exact currency precision.
- **Decision:** Use Python `Decimal` with `ROUND_HALF_UP` across `WaterfallEngine` and reject IEEE-754 `float` math.
- **Consequences:** Eliminates binary floating-point drift; requires explicit string/Decimal serialization at API boundaries.

## ADR-002: Green/Red MCP Security Boundaries
- **Context:** LLM extraction and RAG must never directly mutate general-ledger balances.
- **Decision:** Classify ingestion/retrieval as `GREEN_READ_ONLY` and ledger posting as `RED_WRITE_GATED` enforced by `MCPTool.invoke(..., hitl_approved=True)`.
- **Consequences:** Unapproved writes fail closed with `PermissionError`.

## ADR-003: Maker-Checker HITL & Separation of Duties
- **Context:** Regulatory and GCC audit controls prohibit self-approval of allocation proposals.
- **Decision:** Stage all allocations in `PENDING_HITL` and enforce `reviewer_id != proposer_id` in `HITLQueue`.
- **Consequences:** Self-approvals raise `PermissionError` (HTTP `403` in FastAPI).

## ADR-004: Idempotent Ledger Writes, Retries, DLQ, and Append-Only Reversals
- **Context:** Downstream ledger APIs (e.g., eFront/Investran) can experience transient faults or duplicate retries.
- **Decision:** Scope `idempotency_key` as `fund_id:lp_id:period:entry_kind` (plus `reverses_key` for reversals), retry `TransientAdapterError` with exponential backoff, route `PermanentAdapterError` and exhausted retries to `dead_letter_queue`, and reverse mistakes with offsetting `REVERSAL` entries.
- **Consequences:** Historical ledger rows remain immutable and auditable.

## ADR-005: Grounding Verification & Prompt-Injection Defense
- **Context:** PDF side letters and footnotes may contain untrusted instructions or hallucinated numbers.
- **Decision:** Scan retrieved chunks for prompt-injection patterns and run `verify_citation_grounding()` on `doc_ref`, `page_num`, and numeric tokens before compute.
- **Consequences:** Ungrounded or adversarial citations are blocked prior to waterfall calculation.

## ADR-006: SQLite Default + PostgreSQL/pgvector Production Path
- **Context:** Local development and CI need zero-dependency persistence, while multi-node deployments need concurrency and vector indexing.
- **Decision:** Ship SQLite (`db/schema.sql`) as default and provide `db/schema_pg.sql` with `pgvector` for production.
- **Consequences:** Two schema files must stay aligned on core audit/HITL/ledger columns.

## ADR-007: Pilot Trade-offs & Production Hardening Path
- **Context:** A Senior FDE submission must distinguish intentional v3.0.0 non-goals from simplified pilot controls and unverified CI gates.
- **Decision:** Keep OCR, automated wires, and full ERP connectors out of scope for v3.0.0; document in-memory mock ledger state, static `X-API-Key` auth, and local `pytest` verification as known pilot constraints; provide `.github/workflows/ci.yml` and `SUBMISSION_CHECKLIST.md` for GA promotion.
- **Consequences:** Reviewers get transparent risk ownership without conflating operational caveats with product non-goals.


## Pilot vs. GA Matrix
| Dimension | v3.0.0 Pilot (Current) | GA Production Target | ADR Ref |
| :--- | :--- | :--- | :--- |
| **Persistence** | SQLite default (`db/schema.sql`) | PostgreSQL + `pgvector` (`db/schema_pg.sql`) | ADR-006, ADR-007 |
| **Ledger Adapter** | In-memory mock (`services/mock_ledger_api.py`) | Durable ERP connector + reconciliation | ADR-004, ADR-007 |
| **API Auth** | Static `X-API-Key` + fail-closed HMAC webhooks | OIDC/JWT + mTLS + rotated secrets | ADR-007 |
| **CI / QA Gates** | Local `pytest` + `.github/workflows/ci.yml` | Required PR checks (`pytest`, `ruff`, `mypy`) | ADR-007 |
