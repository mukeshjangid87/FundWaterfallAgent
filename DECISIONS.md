# Architecture Decision Records (DECISIONS.md)

## ADR-001: Green vs. Red MCP Boundary
* **Decision:** Separate read-only perception (`GREEN_READ_ONLY`) from write-gated execution (`RED_WRITE_GATED`) via `MCPTool`.
* **Why:** An LLM parsing untrusted legal PDFs must never have direct authority to mutate accounting ledgers.

## ADR-002: Dual Extraction Mode (`--mode offline` vs. `--mode llm`)
* **Decision:** Keep `run_offline_extraction()` (0 tokens, deterministic) and `run_llm_extraction()` (Claude Haiku JSON) cleanly separated in `scripts/demo_realtime.py`.
* **Why:** Offline mode guarantees reproducible CI/pytest runs and zero-token demos; LLM mode validates live extraction over retrieved chunks without mixed fallback ambiguity.

## ADR-003: Deterministic Grounding Verifier & Prompt-Injection Defense
* **Decision:** Every LLM-extracted `ClauseCitation` passes `verify_citation_grounding()` before entering downstream calculation—checking `doc_ref`, `page_num`, numeric tokens, and prompt-injection patterns.
* **Why:** JSON schema validity alone does not prevent hallucinated `bps` values, wrong page references, or adversarial footnote instructions inside third-party side letters.

## ADR-004: Hybrid Keyword + Synonym Retrieval
* **Decision:** Expand retrieval queries via `SYNONYM_MAP` (e.g., `offset` ↔ `discount`, `pref` ↔ `hurdle`) on top of overlapping `900`-char (`150`-char overlap) chunks.
* **Why:** Real LPAs use varied terminology across schedules and amendments; synonym expansion reduces false misses while keeping the baseline zero-dependency.

## ADR-005: Persistent SQLite Audit Store & Separation of Duties
* **Decision:** Wire `HITLQueue` and `LedgerWriter` to SQLite (`db/schema.sql`) with `UNIQUE` primary keys on `idempotency_key`, strict `PENDING_HITL -> APPROVED|REJECTED` transitions, and `proposer_id != reviewer_id`.
* **Why:** In-memory queues lose state on crash and allow self-approval; SQLite enforces transactional integrity and maker-checker governance locally.

## ADR-006: Bounded Retry, Dead-Letter Queue & Reversal Semantics
* **Decision:** `LedgerWriter` retries `TransientAdapterError` with bounded exponential backoff, routes `PermanentAdapterError` to `dead_letter_queue`, and exposes `reverse_entry()` to post offsetting negative entries.
* **Why:** Financial ledgers never `DELETE` posted history; transient ERP errors (429/502) must replay safely via scoped idempotency keys.

## ADR-007: Cost & Latency Telemetry
* **Decision:** Record `input_tokens`, `output_tokens`, `latency_ms`, `model_id`, `prompt_hash`, and `chunk_hashes` in `audit_events`.
* **Why:** Senior FDE deployments track unit economics per fund close and require replayable audit trails.
