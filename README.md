# FundWaterfallAgent

Deterministic-first **Fund Waterfall & LP Covenant Agent** for alternative asset manager GCCs—ingesting multi-page PDFs (LPAs, side letters, MFN elections, and quarterly financials) over read-only **Green** tools, chunking and retrieving relevant passages with synonym expansion, verifying grounded citations against source chunks, running exact `Decimal` waterfall math, enforcing maker-checker `PENDING_HITL` governance in SQLite, and posting idempotent/reversible entries behind write-gated **Red** tools.

## Component Responsibilities

| Layer | Components | Key Invariant |
| :--- | :--- | :--- |
| **Perception (Green)** | PDF ingestion (`pypdf`), `ClauseExtractorRAG`, synonym-expanded retriever (`offline` / `llm`) | Reads unstructured PDFs and surfaces grounded citations only—never computes math, approves, or mutates state. |
| **Deterministic Gate** | `verify_citation_grounding()`, `detect_prompt_injection()`, `WaterfallEngine`, `HITLQueue` | Blocks hallucinated numbers/pages and prompt injections; evaluates `bps`, MFN caps, and closed-period `TRUE_UP` in `Decimal` (`ROUND_HALF_UP`); enforces `proposer_id != reviewer_id`. |
| **Execution (Red)** | `MCPTool` boundary guard, `LedgerWriter`, SQLite (`ledger_entries`, `dead_letter_queue`, `audit_events`) | Blocks unapproved writes (`PermissionError`), retries transient failures with backoff, routes permanent schema errors to DLQ, prevents duplicates via scoped idempotency keys, and uses `reverse_entry()` instead of deletes. |
| **Verification & Telemetry** | `tests/test_waterfall_evals.py`, `RunTelemetry` (`audit_events`) | Covers grounding checks, prompt-injection defense, maker-checker SoD, retries/DLQ, reversals, and records `input_tokens`, `output_tokens`, `latency_ms`, `prompt_hash`, and `chunk_hashes`. |

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Optional: only needed for --mode llm
pip install -e ".[llm]"
cp .env.example .env   # set ANTHROPIC_API_KEY (auto-loaded from repo root)
```

### Run Tests & Realtime Demo

```bash
# Run pytest eval suite (offline, 0 tokens)
python -m pytest -v

# Run demo in offline mode (default, 0 tokens)
PYTHONPATH=src python scripts/demo_realtime.py --mode offline

# Run demo in live LLM mode (loads ANTHROPIC_API_KEY & CLAUDE_MODEL from .env)
PYTHONPATH=src python scripts/demo_realtime.py --mode llm
```

## Token Usage & Chunking

| Parameter | Value | Notes |
| :--- | :--- | :--- |
| **Chunk size / overlap** | `900` / `150` chars | Preserves full clauses and prevents cutoffs on `bps` / percentages |
| **Retrieval fan-out** | 4 queries × `top_k=3` (deduplicated) | Uses keyword + synonym expansion (`offset` ↔ `discount`, `pref` ↔ `hurdle`) |
| **Offline mode** | `0` tokens | Purely local deterministic extraction |
| **LLM mode** | ~`1,100–2,400` in + ~`350–700` out (`max_tokens=1200`) | Single Messages API call; exact counts logged to `audit_events` |

## Out of Scope (v1)

* **Scanned PDF OCR:** v1 uses `pypdf` for text-based PDFs; scanned/image PDFs require upstream OCR preprocessing (e.g., Textract/DocAI/Tesseract).
* **Vector / Embedding Search & Rerankers:** v1 uses zero-dependency keyword + synonym retrieval; production should upgrade to hybrid BM25 + dense vector search with cross-encoder reranking.
* **Multi-Node Distributed Locking:** v1 persists to SQLite (`UNIQUE` constraints + transactions); multi-region production deployments should use PostgreSQL with row-level locks.
* **Live eFront/Investran Network Adapters:** v1 simulates adapter failures via injectable hooks (`TransientAdapterError` / `PermanentAdapterError`) rather than holding live vendor credentials.
* **Downstream Wire Releases & Tax Filings:** Final cash wires, core fund-structure/PRD rewrites, and K-1 tax filings remain manual downstream processes.

## Design Decisions & License

* See [DECISIONS.md](DECISIONS.md) for ADRs (ADR-001 through ADR-007).
* MIT License — see [LICENSE](LICENSE).
