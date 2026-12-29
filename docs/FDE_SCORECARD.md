## 7-Point FDE Design Framework

| # | Dimension | How `FundWaterfallAgent` Answers It |
| :--- | :--- | :--- |
| **1** | **Failure Cost & Scope** | Wrong carry splits or missed MFN caps cause silent LP over/under-payments; prompt-injected footnotes risk unauthorized discounts. **Boundary:** text-based PDFs → grounded proposals → HITL → ledger staging (no OCR or cash wire release). |
| **2** | **LLM vs. Deterministic (+ MCP Badges)** | **LLM/RAG (`GREEN_READ_ONLY`):** PDF chunking, synonym retrieval (`offset` ↔ `discount`), citation extraction, and injection scanning. **Deterministic Python (`Decimal`):** waterfall math (`ROUND_HALF_UP`), MFN cap clamping, and closed-period `TRUE_UP`. **Gated writes (`RED_WRITE_GATED`):** `MCPTool.invoke()` fails closed unless `hitl_approved=True`. |
| **3** | **Hold & Review (`PENDING_HITL`)** | Every allocation proposal pauses in `PENDING_HITL` with explicit risk flags (`MFN_OVERRIDE_APPLIED`, `CLOSED_PERIOD_TRUE_UP`, `UNGROUNDED_CITATION_REVIEW`). Maker-checker SoD enforces `reviewer_id != proposer_id` before approval or rejection. |
| **4** | **Resilient Writes** | Every ledger entry carries its `citation_id`, `chunk_hash`, and scoped `Idempotency-Key` (`fund_id:lp_id:period:entry_kind`, plus `:{reverses_key}` for reversals; intra-quarter event IDs are queued in `SCOPING.md`). Transient `502`/timeout errors retry with exponential backoff; permanent `400`/exhausted errors go to `dead_letter_queue`; posted mistakes are fixed via offsetting append-only `REVERSAL` entries (never deleted/overwritten). |
| **5** | **Evals & Tests** | **35-case golden eval suite** (`tests/golden_evals.json`): 15 valid grounded, 7 hallucinated numbers, 6 page mismatches, 7 prompt injections. **22 pytest tests** (20 numbered inventory items in `docs/EVALS.md`; `tests/test_waterfall_evals.py`) covering RAG, grounding, SoD, idempotency/DLQ/reversal, Decimal MFN cap, ACL, versioned LRU cache, stream recovery, and latency budget. |
| **6** | **Honest Gaps / Out of Scope** | Out of scope: scanned/image-only OCR PDFs, automated outbound wire/ACH release, and tax K-1 filings/novel fund structures. Pilot trade-offs (ADR-007): SQLite default (Production: Postgres + `pgvector`), in-memory mock ledger, and HS256 Bearer JWT auth (Production: OIDC/JWT + mTLS). |
| **7** | **AI Data, Retrieval & Serving Architecture** | Sliding-window `pypdf` chunks (`900`/`150`, SHA-256 `chunk_hash`), synonym retrieval (`v3.2.4`), and `VersionedLRUCache` (`(corpus_version, key)`). **GA / Roadmap:** layout/section chunking, hybrid BM25 + `pgvector` + ACL filters, shared Redis/Valkey prefix/KV caching, Little's Law queue sizing, LoRA/QLoRA/DPO/RLVR boundaries, and row/namespace/silo multi-tenancy. See details below. |
#### 7. AI Data, Retrieval & Serving Architecture — FundWaterfallAgent

- **Chunking & lineage**
  - **Today (v3.2.4):** Page-by-page PDF text extraction via `pypdf` with a deterministic sliding-window character chunker (`900`-char window, `150`-char overlap, ~16.7%), indexing immutable `DocumentChunk` records by `(doc_ref, page_num, chunk_index)` and SHA-256 `chunk_hash`.
  - **GA / Roadmap:** Upgrade to layout/section-aware or parent-child chunking so tables, schedules, and footnotes stay intact without losing `page_num` lineage.

- **Hybrid retrieval**
  - **Today (v3.2.4):** Deterministic synonym-expanded keyword retrieval (`SYNONYM_MAP`) for zero-dependency pilot/CI baselines (exact terms like `MFN`, `offset`, `discount`, `bps`).
  - **GA / Roadmap (ADR-014):** Migrate to hybrid search (lexical/BM25 + dense vectors in `pgvector` + Reciprocal Rank Fusion + reranking) with pre-query fund/LP ACL filtering, plus explicit negation and supersession handling (e.g., `"no discount of 25 bps applies"`).

- **Prefix & KV-cache hygiene**
  - **Today (v3.2.4):** In-process `VersionedLRUCache` keyed by `(corpus_version, key)` with atomic `invalidate_all(new_version)` under `threading.RLock` so re-indexing never serves stale citations.
  - **GA / Roadmap:** Move to shared Redis/Valkey caching keyed by `(tenant_id, corpus_version, acl_hash, prompt_hash, model_id)` (evolving from today's in-process `(corpus_version, key)` cache), front-loading static system instructions and covenant schemas to maximize prefix/KV-cache reuse.

- **Throughput & queues**
  - **Today (v3.2.4):** Low-concurrency pilot with explicit `offline` (0 tokens, regex) and `llm` (Claude Haiku, `temperature=0`) CLI modes; API ingestion defaults to `offline`.
  - **GA / Roadmap:** Separate TTFT-sensitive controller review calls from batch PDF ingestion, size KV-cache concurrency and tokens/sec using Little's Law ($L = \lambda W$), and add bounded tiered queues with token-aware admission control and retry backoff.

- **Adaptation boundaries**
  - **Today (v3.2.4):** Prompting + RAG only (no fine-tuning). Deterministic offline regex handles marker-structured regression tests; Claude Haiku handles paraphrased extraction behind `verify_citation_grounding()`.
  - **GA / Roadmap:** Default to prompting, RAG, and model routing. Only add **LoRA/QLoRA** for modular covenant-schema adapters, **DPO** for reviewer explanation style, or **RLVR/GRPO** graded by deterministic grounding/math verifiers—gated on frozen capability and math slices.

- **Multi-tenancy**
  - **Today (v3.2.4):** Single SQLite default database (`db/schema.sql`) with HS256 JWT claim binding (`fund_id` / `lp_id`) and scope-tagged `audit_events`.
  - **GA / Roadmap:** Target PostgreSQL + `pgvector` (`db/schema_pg.sql`, per ADR-006) using row/filter isolation for standard funds and namespace/schema or dedicated silo/VPC isolation for regulated asset managers, plus per-tenant RPM/TPM quotas, fair scheduling, and retention/offboarding TTLs.

# 12-Item Senior FDE Readiness Scorecard

| # | Challenge | Status | Implementation / Simulation |
| :--- | :--- | :--- | :--- |
| 1 | Broken RAG Retrieval | Strong | Synonym expansion, overlapping chunks, grounding verifier (`rag.py`) |
| 2 | Duplicate Agentic Tool Execution | Strong | Scoped `Idempotency-Key` + `RED_WRITE_GATED` MCP gate (`ledger.py`, `mcp_tools.py`) |
| 3 | Asynchronous Python Pipeline | Good | FastAPI middleware, async mock ledger client, documented batch worker path |
| 4 | Enterprise API Integration | Strong | Exponential backoff retries, DLQ, append-only `REVERSAL`s (`ledger.py`) |
| 5 | Document-Level Access Control | Simulated | Fail-closed ABAC/RBAC fund & LP scoping (`acl.py`) |
| 6 | LRU Cache Debugging | Simulated | Thread-safe versioned LRU cache with atomic invalidation (`cache.py`) |
| 7 | Streaming LLM Responses | Simulated | Cursor-deduplicated stream recovery buffer (`streaming.py`) |
| 8 | Data Reconciliation | Strong | MFN conflict/cap & closed-period `TRUE_UP` routing (`engine.py`) |
| 9 | Agentic Workflow State Management | Strong | SQLite state + idempotent crash-resume test (`hitl.py`, `ledger.py`) |
| 10 | Production Latency Regression | Good | Request telemetry + latency budget test (`api.py`, `tests/test_waterfall_evals.py`) |
| 11 | Structured Output Validation | Good | Deterministic JSON/citation grounding checks (`rag.py`, `demo_realtime.py`) |
| 12 | AI Evaluation Regression | Strong | 35-case golden eval suite + pytest + CI workflow |
