# Architectural Decision Records (ADRs)

## ADR-001: Exact `Decimal` Arithmetic Over Float / LLM Math
- **Decision:** Compute hurdle rates, management fee discounts, capital calls, carry splits, and distribution waterfalls exclusively in Python `Decimal` with explicit rounding rules (`ROUND_HALF_UP`).
- **Rationale:** Floating-point drift and LLM arithmetic are unacceptable for LP capital accounts and audit trails.

## ADR-002: Green (Read-Only) vs. Red (Write-Gated) MCP Channels
- **Decision:** Separate document/RAG retrieval (`GREEN_READ_ONLY`) from ledger staging and posting (`RED_WRITE_GATED`).
- **Rationale:** Prevents prompt-injected or hallucinated extractions from directly mutating fund accounting state.

## ADR-003: Mandatory `PENDING_HITL` Gate for All Allocations & Outliers
- **Decision:** Every allocation—and especially outliers, extreme discounts, MFN conflicts, or high-cost items—requires explicit controller sign-off.
- **Rationale:** Matches GCC maker-checker controls prior to eFront/Investran posting.

## ADR-004: Idempotency Scope & Forward-Looking True-Ups
- **Decision:** Scope idempotency keys to `fund_id:lp_id:period:entry_kind` and record retroactive MFN/side-letter deltas as linked true-up entries rather than overwriting closed periods.
- **Rationale:** Preserves auditability and prevents duplicate postings across retries.

## ADR-005: Multi-Page PDF Corpus & Chunking Strategy
- **Decision:** Store realistic multi-page PDFs (`LPA_2025.pdf` 6 pages, `SL_LP001.pdf` 3 pages, `MFN_ELECTION_Q3.pdf` 3 pages, `Q2_2026_FINANCIALS.pdf` 2 pages) in `data/docs/`. Extract text page-by-page using `pypdf`, split into overlapping character windows (`chunk_size=900`, `overlap=150`) preserving `doc_ref` and `page_num` metadata, and retrieve top-*k* chunks via keyword scoring before extraction.
- **Rationale:** Real LPAs bury key fee/hurdle rules inside boilerplate definitions. Overlapping chunks prevent clauses that straddle boundaries from being split, while keeping `page_num` ensures every citation maps back to an auditable page.
- **Assumptions:** Text-based (non-scanned) PDFs are used in v1; scanned PDFs would require OCR (e.g., Tesseract or Vision LLM) prior to chunking. Keyword scoring is used as a zero-dependency retriever in v1; production deployments should swap in hybrid BM25 + vector embeddings.

## ADR-006: Dual Extraction Mode (`--mode offline` vs. `--mode llm`)
- **Decision:** Provide a single runtime flag (`--mode offline` default, or `--mode llm`) in `ClauseExtractorRAG` and `scripts/demo_realtime.py`.
  - **`offline` mode (0 tokens):** Deterministic regex/structured parser over retrieved PDF chunks—fast, free, and reproducible for CI/CD and demos.
  - **`llm` mode:** Calls the Anthropic Messages API (`CLAUDE_MODEL`, defaulting to `claude-haiku-4-5`) on the top-*k* retrieved chunks only, requesting strict JSON matching `ClauseCitation`.
- **Rationale:** Lets reviewers verify the full PDF → chunk → retrieve → extract → verify → `Decimal` math → `PENDING_HITL` → idempotent Red-write pipeline with zero API cost, while supporting live LLM extraction with a single flag when `ANTHROPIC_API_KEY` is configured.
- **Assumptions:** If `--mode llm` is requested without `ANTHROPIC_API_KEY` or the `anthropic` package, the extractor fails fast with a clear `RuntimeError` rather than silently fabricating data.
