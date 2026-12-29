# Architectural Decisions (ADR) — FundWaterfallAgent v3.2.4

## ADR-001: Deterministic Decimal Financial Engine
- **Context:** Fund waterfalls, fee discounts, and MFN adjustments require exact currency precision.
- **Decision:** Use Python `Decimal` with `ROUND_HALF_UP` across `WaterfallEngine` and reject IEEE-754 `float` math.
- **Consequences:** Eliminates binary floating-point drift; requires explicit string/Decimal serialization at API boundaries.

## ADR-002: Green/Red MCP Security Boundaries
- **Context:** LLM extraction and RAG must never directly mutate general-ledger balances.
- **Decision:** Classify ingestion/retrieval as `GREEN_READ_ONLY` and ledger posting as `RED_WRITE_GATED` enforced by `MCPTool.invoke(..., hitl_approved=True, hitl_queue=queue)`.
- **Consequences:** Unapproved writes fail closed with `PermissionError`.

## ADR-003: Maker-Checker HITL & Separation of Duties
- **Context:** Regulatory and GCC audit controls prohibit self-approval of allocation proposals and concurrent state-transition races.
- **Decision:** Stage all allocations in `PENDING_HITL` and enforce `reviewer_id != proposer_id` inside atomic SQLite `BEGIN IMMEDIATE` conditional `UPDATE`s in `HITLQueue`.
- **Consequences:** Self-approvals raise `PermissionError` (HTTP `403` in FastAPI), and only one concurrent transition can succeed.

## ADR-004: Idempotent Ledger Writes, Retries, DLQ, and Append-Only Reversals
- **Context:** Downstream ledger APIs (e.g., eFront/Investran) can experience transient faults or duplicate retries.
- **Decision:** Scope `idempotency_key` as `fund_id:lp_id:period:entry_kind` (with `:{reverses_key}` for `REVERSAL` entries; planned extension adds an event ID so intra-quarter distributions never collide), serialize same-key calls and commit atomically via `BEGIN IMMEDIATE`, retry `TransientAdapterError` with exponential backoff, route `PermanentAdapterError` and exhausted retries to `dead_letter_queue`, and reverse mistakes with offsetting `REVERSAL` entries.
- **Consequences:** Historical ledger rows remain immutable and auditable without double-posting under retries or concurrency.

## ADR-005: Grounding Verification & Prompt-Injection Defense
- **Context:** PDF side letters and footnotes may contain untrusted instructions or hallucinated numbers.
- **Decision:** Scan retrieved chunks for prompt-injection patterns and run `verify_citation_grounding()` / `verify_citation_strict()` on `doc_ref`, `page_num`, `chunk_hash`, `quote_span`, and unit-scoped numeric tokens before compute.
- **Consequences:** Ungrounded or adversarial citations are blocked prior to waterfall calculation.

## ADR-006: SQLite Default + PostgreSQL/pgvector Production Path
- **Context:** Local development and CI need zero-dependency persistence, while multi-node deployments need concurrency and vector indexing.
- **Decision:** Ship SQLite (`db/schema.sql`) with explicit `BEGIN IMMEDIATE` transactions and `PRAGMA busy_timeout = 5000` as default, and provide `db/schema_pg.sql` with `pgvector` for production.
- **Consequences:** Both schemas stay aligned on `funds`, `lp_commitments`, `clause_citations`, `closed_periods`, `audit_events`, `hitl_queue`, `ledger_entries`, `dead_letter_queue`, and `webhook_deliveries` (with `clause_citations` added to `db/schema_pg.sql` for parity).

## ADR-007: Pilot Trade-offs & Production Hardening Path
- **Context:** A Senior FDE submission must distinguish intentional pilot non-goals from simplified pilot controls and CI coverage.
- **Decision:** Keep OCR, automated wires, and full ERP connectors out of scope for the current pilot; document in-memory mock ledger state, single-secret HS256 JWT (no external JWKS/OIDC rotation yet), and `.github/workflows/ci.yml` verification as known pilot constraints; promote to GA via `SUBMISSION_CHECKLIST.md` and `ADR-014`.
- **Consequences:** Reviewers get transparent risk ownership without conflating operational caveats with product non-goals.

## ADR-008: RAG — Sliding-Window PDF Chunking (900 chars / 150-char overlap)
- **Context:** Fund legal documents (LPAs, side letters, MFN notices) contain dense, multi-line covenants where numeric rules and conditions frequently straddle line or page boundaries, and every retrieved slice requires a deterministic `chunk_hash` for grounding verification.
- **Decision:** Use a deterministic sliding-window character chunker with a **900-character window** and **150-character overlap** (~16.7%), producing immutable `DocumentChunk` records indexed by `(doc_ref, page_num, chunk_index)` and SHA-256 `chunk_hash`.
- **Why This Over Alternatives:**
  - *Fixed non-overlapping:* Splits clauses between conditions and numbers (e.g., `"capped at"` / `"50 bps"`), causing false grounding failures.
  - *Sentence/paragraph:* Brittle on PDF schedules, numbered sub-clauses, and irregular exports.
  - *Semantic chunking:* Non-deterministic across embedding model updates and slower to audit.
  - *Recursive/hierarchical:* Stronger GA upgrade (e.g., parent-document retrieval), but unnecessary schema complexity for the pilot.
- **Rationale for Sizing:**
  - **900 chars (~150–225 tokens):** Large enough to keep a full covenant and its qualifiers intact while keeping top-$k$ retrieval focused and token costs predictable.
  - **150-char overlap:** Preserves context across chunk boundaries so numeric terms, LP/fund references, and section labels remain intact in at least one slice.
- **Trade-offs & Mitigations:** Slightly larger index and potential near-duplicate hits across adjacent windows, mitigated by deduplicating on `chunk_hash` / `(doc_ref, page_num)`. Visual charts and scanned tables remain outside the pilot text-window chunker.

## ADR-009: Cache — Versioned In-Memory LRU Cache with Atomic Invalidation
- **Context:** Re-indexing fund documents (LPAs, side letters, MFN notices) can cause stale retrieval or citation reads if cached entries are not namespace-isolated or cleared atomically.
- **Decision:** Use an in-process `VersionedLRUCache` keyed by `(corpus_version, key)` composite key with `invalidate_all(new_version)` to bump the version and clear entries under a single lock (`threading.RLock` in the current pilot).
- **Trade-offs & Alternatives:**
  - *`Lock` vs. `RLock`:* `Lock` is sufficient for non-reentrant methods; `RLock` adds minor overhead and is kept only if nested locked helpers are introduced.
  - *TTL / byte caps:* Current pilot bounds by entry count (`max_size`), not age or memory footprint.
  - *GA scaling:* Single-process memory does not share state across replicas; GA moves shared caching/versioning to Redis/Valkey alongside content-hash keys (`chunk_hash`, `prompt_hash`).

## ADR-010: Deterministic Chunking & Dual-Mode (`offline` / `llm`) Extraction
- **Status:** Partially Superseded on API Ingest by ADR-014
- **Context:** FundWaterfallAgent ingests LPA, side-letter, and quarterly PDFs to extract covenant rules and feed deterministic financial math (`WaterfallEngine`), HITL review (`HITLQueue`), and idempotent ledger writes (`LedgerWriter`). Extraction can drift due to paraphrasing, untrusted PDF text, or external LLM/API unavailability.
- **Decision:**
  - **Deterministic, LLM-free chunking (`src/waterfall_agent/rag.py`)**: Extract PDF text page-by-page via `pypdf` and split each page with a character sliding window (`chunk_size=900`, `overlap=150`), tagging each chunk with `doc_ref`, `page_num`, `chunk_index`, and a SHA-256 `chunk_hash`.
  - **Two explicit execution modes (`scripts/demo_realtime.py`, `ClauseExtractorRAG`)**:
    - `offline`: Deterministic regex extraction (`extract_citation_offline`) with 0 tokens and `model_id="deterministic-offline"`.
    - `llm`: Synonym-expanded keyword retrieval (`SYNONYM_MAP`) + Claude Haiku extraction (`temperature=0`), gated by `verify_citation_grounding()` before caching or downstream use.
- **Alternatives Considered:**
  - **LLM/semantic chunking or external vector embeddings**: Higher cost, non-deterministic boundaries, and extra infrastructure for a small demo corpus.
  - **Single LLM-only extraction path**: Couples CI/invariant checks to live API availability, credentials, and token spend.
- **Consequences:**
  - **Pros**: Page-scoped windows preserve `page_num` lineage; overlap reduces mid-clause splits; `offline` gives fast, zero-cost regression checks while `llm` handles paraphrase recall behind the same grounding and HITL controls.
  - **Trade-offs**: Character slicing is layout-blind (tables/footnotes can still break), and `offline` depends on structured `CITATION_ID:`/`RULE:` markers. API ingestion defaults to `offline` via internal non-recursive helper and honors `WATERFALL_INGEST_MODE` (`offline` or `llm`).

## ADR-011: Replace Static `X-API-Key` Auth with Signed HS256 JWT Claim Binding
- **Context:** `api.py` previously relied on a static `X-API-Key` header and accepted caller-supplied `proposer_id` / `reviewer_id` and scope fields in request payloads, leaving actor identity and tenant boundaries vulnerable to spoofing or trust-on-first-use mistakes.
- **Decision:**
  - **Remove `X-API-Key` enforcement** on protected API routes and require `Authorization: Bearer <token>` verified via `verify_jwt_token()` (`HS256`, `exp`, `iss`, `aud`, `sub`, `role`).
  - **Bind identity and scope to token claims**: Derive `proposer_id` and `reviewer_id` from `claims["sub"]`, enforce `CONTROLLER` / `ADMIN` on HITL decisions, and check `fund_id` / `lp_id` against token-bound fund/LP claims.
- **Alternatives Considered:**
  - **Keep `X-API-Key` + body IDs**: Simpler for local scripts, but cannot cryptographically bind actor identity or LP/fund scope.
  - **External OIDC/JWKS library only**: Stronger key rotation for production, but adds extra runtime dependencies for a self-contained service.
- **Consequences:**
  - **Pros**: Eliminates caller-trusted identity fields and enforces fail-closed scope checks at the API boundary.
  - **Trade-offs**: Clients and integration tests must mint valid HS256 JWTs with `WATERFALL_JWT_SECRET`; GA adds external OIDC/JWKS key rotation, revocation lists, and mTLS.

## ADR-012: End-to-End Audit Scope Metadata, Webhook Deduplication, and Atomic Reversals
- **Context:** `audit_events` defined `fund_id`/`lp_id` columns and `webhook_deliveries` existed in both schemas, `AuditStore.log_event()` omitted scope columns, `ledger_webhook()` did not deduplicate deliveries, and `LedgerWriter.reverse_entry()` split its existence check and posting across separate transactions while defaulting reversal `proposer_id` to the original `reviewer_id`.
- **Decision:** Add optional `fund_id` and `lp_id` parameters to `AuditStore.log_event()` and populate them from `HITLQueue`, `LedgerWriter`, and `ledger_webhook`; deduplicate webhook deliveries via `INSERT OR IGNORE INTO webhook_deliveries` inside `atomic_write()`; execute `reverse_entry()`'s lookup, double-reversal guard, and `INSERT OR IGNORE` reversal posting inside a single `key_lock` + `atomic_write()` transaction with distinct reversal attribution (`proposer_id` defaults to `REVERSAL_AGENT:<proposal_id>` unless overridden).
- **Consequences:** Cross-fund/LP audit checks, webhook deduplication, and reversal atomicity/attribution are enforced end-to-end without split-brain races or reviewer/proposer conflation.

## ADR-013: Pilot Keyword + Synonym Retrieval (Superseded for GA by ADR-014)
- **Status:** Superseded for GA Roadmap by ADR-014
- **Context:** Fund waterfall and side-letter workflows require exact provenance (`doc_ref`, `page_num`, `chunk_hash`, `citation_id`) for terms such as `MFN`, `offset`, `discount`, and `bps`. Full BM25 + dense vector retrieval introduces embedding/model dependencies, index-drift management, and non-deterministic ranking in offline/CI environments.
- **Decision:** Retain deterministic keyword + synonym-expanded retrieval (`SYNONYM_MAP` in `src/waterfall_agent/rag.py`) for zero-dependency pilot/CI baselines, and migrate GA retrieval to hybrid search (lexical + dense/rerank) under ADR-014.
- **Consequences:** Keeps offline tests fast and deterministic while removing the blocker against hybrid retrieval on multi-page, differently worded funds.

## ADR-014: Next Roadmap — Typed Terms, Fuller Waterfalls, Shadow Reconciliation, Harder Evals & Reviewer UX
- **Status:** Proposed (Post-v3.2.4)
- **Context:** Current ingestion/binding still leans on markers and text patterns, preferred return uses a single-period approximation, API ingestion is offline-only, and shadow reconciliation + reviewer UI do not exist yet. Detailed milestones and acceptance criteria are tracked in `SCOPING.md`.
- **Decision:** Execute the five milestones and three targeted fixes defined in `SCOPING.md` (typed confirmed fund terms, dated/compounding/European-American waterfalls, shadow-mode reconciliation, multi-page hybrid evals with negation & CI gates, reviewer UI, test restoration, intra-quarter event IDs in idempotency keys, and API LLM extraction).
- **Consequences:** Eliminates brittle term binding, closes API/eval gaps, and adds controller-grade reconciliation and auditability at the cost of schema migrations, eval compute, and UI upkeep.

## Pilot vs. GA Matrix
| Dimension | v3.2.4 Pilot (Current) | GA Production Target | ADR Ref |
| :--- | :--- | :--- | :--- |
| **Persistence** | SQLite default (`db/schema.sql`) with `BEGIN IMMEDIATE` atomic writes | PostgreSQL + `pgvector` (`db/schema_pg.sql`) | ADR-003, ADR-004, ADR-006 |
| **Ledger Adapter** | In-memory mock (`services/mock_ledger_api.py`) | Durable ERP connector + reconciliation | ADR-004, ADR-007, ADR-014 |
| **API Auth** | Signed HS256 JWT (`Authorization: Bearer <token>`) + fail-closed HMAC webhooks | External OIDC/JWKS key rotation + mTLS + rotated secrets | ADR-007, ADR-011 |
| **Extraction & Retrieval** | Deterministic chunking + synonym keyword + `offline`/`llm` CLI (`API` offline-only) | Typed schema + controller confirmation + hybrid retrieval + LLM API ingest | ADR-010, ADR-013, ADR-014 |
| **CI / QA Gates** | `.github/workflows/ci.yml` + `pytest` + golden/messy eval scripts | Required PR checks (`pytest`, `ruff`, `mypy`, multi-page/hybrid eval gate) | ADR-007, ADR-014 |
