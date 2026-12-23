# FundWaterfallAgent

Deterministic-first **Fund Waterfall & LP Covenant Agent** for alternative asset manager GCCs—ingesting multi-page PDFs (LPAs, side letters, MFN elections, and quarterly financials) over read-only **Green** tools, chunking and retrieving relevant passages, extracting structured citations in **offline** or **LLM (Claude Haiku)** mode, computing waterfalls/fees/capital calls in exact `Decimal` math, pausing every allocation in `PENDING_HITL`, and posting idempotent entries to eFront/Investran behind write-gated **Red** tools.

## Architecture & Guarantees

* **Green vs. Red MCP Boundary:** PDF parsing, chunking, RAG retrieval, and clause extraction run on `GREEN_READ_ONLY` tools; waterfall math, idempotency guards, and ledger writes are gated behind `RED_WRITE_GATED` tools requiring explicit approval.
* **Multi-Page PDF Corpus (`data/docs/`):** Realistic multi-page PDFs (`LPA_2025.pdf`, `SL_LP001.pdf`, `MFN_ELECTION_Q3.pdf`, `Q2_2026_FINANCIALS.pdf`) with boilerplate definitions, cross-references, and buried economic clauses.
* **Chunking & Retrieval Strategy:** Text is extracted page-by-page with `pypdf`, split into overlapping chunks (`chunk_size=900`, `overlap=150`) tagged with `doc_ref` and `page_num`, and filtered to top-*k* relevant chunks before extraction.
* **Dual Extraction Mode (`--mode offline | llm`):**
  * `--mode offline` *(default, 0 tokens)*: Purely deterministic extraction over `rag.chunks` with no API key or `anthropic` SDK required.
  * `--mode llm`: Calls Anthropic Claude Haiku (`CLAUDE_MODEL`, default `claude-haiku-4-5`) on deduplicated top-*k* retrieved chunks from 4 covenant/financial queries and parses strict JSON into `ClauseCitation`.
* **Exact Monetary Math:** Hurdle rates, carry splits, fee-discount basis points (`bps`), capital calls, and distributions use Python `Decimal` (`ROUND_HALF_UP`).
* **Mandatory `PENDING_HITL` Gate:** Every allocation routes to `PENDING_HITL` with clause citations and risk flags before any ledger write.
* **Closed-Period Immutability & Idempotency:** Closed quarters (`2026-Q1`, `2026-Q2`) stage as `TRUE_UP` entries; ledger keys are scoped by `fund_id:lp_id:period:entry_kind`.

## Repository Layout

```text
fund-waterfall-agent/
├── data/docs/
│   ├── LPA_2025.pdf                # 6-page LPA (Art. 6.2(a) hurdle/carry/base fee on page 4)
│   ├── SL_LP001.pdf                # 3-page Side Letter (Sec. 3 25 bps discount on page 2)
│   ├── MFN_ELECTION_Q3.pdf         # 3-page MFN Notice (Sec. 1 50 bps election on page 2)
│   └── Q2_2026_FINANCIALS.pdf      # 2-page Q2 Financials (Schedule B proceeds/ROC on page 2)
├── db/
│   ├── schema.sql
│   └── seed.sql
├── scripts/
│   └── demo_realtime.py            # CLI demo supporting --mode offline | --mode llm
├── src/waterfall_agent/
│   ├── __init__.py
│   ├── models.py                   # MCPBadge, HITLStatus, EntryKind, ClauseCitation, LPCommitment, AllocationProposal
│   ├── mcp_tools.py                # MCPTool Green/Red enforcement wrapper
│   ├── rag.py                      # PDF chunker, keyword retriever, and offline/LLM ClauseExtractorRAG
│   ├── engine.py                   # WaterfallEngine (Decimal waterfall, cap calls, true-ups, flags)
│   ├── hitl.py                     # HITLQueue maker-checker queue
│   └── ledger.py                   # LedgerWriter idempotent eFront/Investran poster
├── tests/
│   ├── __init__.py
│   └── test_waterfall_evals.py     # PDF ingestion, chunking, MFN, HITL, idempotency & MCP tests
├── .env.example
├── DECISIONS.md
├── LICENSE
├── pyproject.toml
└── README.md
```

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Optional: only needed if you want to run --mode llm
pip install -e ".[llm]"
cp .env.example .env   # set ANTHROPIC_API_KEY (no export needed when .env is at repo root)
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

### Expected Demo Output (`--mode offline`)

```text
[GREEN] Mode=offline (model=claude-haiku-4-5) | Loaded 4 PDFs -> 19 overlapping chunks
[GREEN] Extracted 4 grounded citations (mode=offline)
[GREEN] MFN conflict=True, lp_bps=25 -> effective_discount_bps=50 (source=MFN_ELECTION_Q3.pdf Sec. 1)
[HITL] Queued PROP-DEMO-01 kind=TRUE_UP amount=429000.00 flags=['MANDATORY_HITL_ALLOCATION', 'MFN_OVERRIDE_APPLIED', 'CLOSED_PERIOD_TRUE_UP'] status=PENDING_HITL
[GUARD] Blocked unapproved write: Red tool 'post_ledger_entry' requires explicit HITL approval.
[RED] Posted key=FUND-PE-IV:LP-001:2026-Q2:TRUE_UP ledger_count=1 same_timestamp=True
```

## Chunking, Retrieval, Token Usage & Assumptions

| Parameter / Assumption | Value / Choice | Rationale |
| :--- | :--- | :--- |
| **Chunk size** | `900` chars | Keeps complete legal clauses together while bounding LLM token usage |
| **Chunk overlap** | `150` chars | Prevents clause boundaries from cutting off `bps` or percentage values |
| **Retrieval fan-out** | 4 queries × `top_k=3` (deduplicated) | Captures LPA, Side Letter, MFN, and Financials chunks without sending full PDFs |
| **Offline token usage** | `0` tokens | Runs `run_offline_extraction()` locally; no API call or key required |
| **LLM token usage** | ~`1,100–2,400` input + ~`350–700` output (`max_tokens=1200`) | Single Messages API call per run; stays bounded by retrieved chunks even on larger LPAs |
| **`.env` loading** | Repo root (`FundWaterfallAgent/.env`) | Auto-loaded via `_load_dotenv_if_present()`; use `unset ANTHROPIC_API_KEY` if an empty shell var blocks it |
| **PDF assumption** | Text-based PDFs | v1 uses `pypdf`; scanned PDFs require OCR preprocessing |
| **Retriever assumption** | Keyword scoring | Zero-dependency baseline; production should use hybrid BM25 + vector search |
| **LLM safety** | Read-only + strict JSON | LLM never performs arithmetic or triggers ledger writes |

To log exact per-run usage in `run_llm_extraction()`, print `msg.usage` (`input_tokens` and `output_tokens`) right after `client.messages.create(...)`.

## Design Decisions & Scope

* **Architecture Decision Records:** See [DECISIONS.md](DECISIONS.md).
* **Out of Scope (v1):** Core fund-structure/PRD rewrites, legacy accounting migrations, final cash wire releases, and K-1 tax filings remain manual downstream.

## License

MIT — see [LICENSE](LICENSE).