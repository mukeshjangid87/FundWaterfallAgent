# Scoping & Pilot Rollout — FundWaterfallAgent v3.0.0

## Target Persona & Environment
- **Primary users:** Alternative asset manager GCC fund accountants, LP reporting leads, and controllers.
- **Core workflow:** Ingest LPA/Side Letter/MFN PDFs -> verify grounding & block prompt injections -> compute Decimal waterfall -> maker-checker HITL review -> idempotent ledger posting with DLQ & reversals.

## Rollout Phases
1. **Shadow Mode (Weeks 1–2):** Run `GREEN_READ_ONLY` extraction and `Decimal` waterfall in parallel with spreadsheets; zero ledger writes.
2. **Gated Staging (Weeks 3–4):** Enable `PENDING_HITL` with SoD (`proposer_id != reviewer_id`) and `mock-ledger-api` fault-injection tests.
3. **Controlled Production (Week 5+):** Switch persistence to PostgreSQL + `pgvector` (`db/schema_pg.sql`), enforce OIDC/JWT auth at API gateway, and monitor DLQ alerts.

## Explicit Non-Goals (v3.0.0)
- Scanned/image-only OCR PDF ingestion.
- Automated outbound wire/ACH release without treasury sign-off.

## 6-Point FDE Design Framework

| # | Dimension | How `FundWaterfallAgent v3.0.0` Answers It |
| :--- | :--- | :--- |
| **1** | **Failure Cost & Scope** | Wrong carry splits or missed MFN caps cause silent LP over/under-payments; prompt-injected footnotes risk unauthorized discounts. **v3.0.0 boundary:** text-based PDFs → grounded proposals → HITL → ledger staging (no OCR or cash wire release). |
| **2** | **LLM vs. Deterministic (+ MCP Badges)** | **LLM/RAG (`GREEN_READ_ONLY`):** PDF chunking, synonym retrieval (`offset` ↔ `discount`), citation extraction, and injection scanning. **Deterministic Python (`Decimal`):** waterfall math (`ROUND_HALF_UP`), MFN cap clamping, and closed-period `TRUE_UP`. **Gated writes (`RED_WRITE_GATED`):** `MCPTool.invoke()` fails closed unless `hitl_approved=True`. |
| **3** | **Hold & Review (`PENDING_HITL`)** | Every allocation proposal pauses in `PENDING_HITL` with explicit risk flags (`MFN_OVERRIDE_APPLIED`, `CLOSED_PERIOD_TRUE_UP`, `UNGROUNDED_CITATION_REVIEW`). Maker-checker SoD enforces `reviewer_id != proposer_id` before approval or rejection. |
| **4** | **Resilient Writes** | Every ledger entry carries its `citation_id`, `chunk_hash`, and scoped `Idempotency-Key` (`fund_id:lp_id:period:entry_kind`). Transient `502`/timeout errors retry with exponential backoff; permanent `400`/exhausted errors go to `dead_letter_queue`; posted mistakes are fixed via offsetting negative `REVERSAL` entries (never deleted/overwritten). |
| **5** | **Evals & Tests** | **35-case golden eval suite** (`tests/golden_evals.json`): 15 valid grounded, 7 hallucinated numbers, 6 page mismatches, 7 prompt injections. **13 pytest tests** (`tests/test_waterfall_evals.py`) covering RAG, grounding, SoD, idempotency/DLQ/reversal, Decimal MFN cap, ACL, versioned LRU cache, stream recovery, and latency budget. |
| **6** | **Honest Gaps / Out of Scope** | Out of scope in v3.0.0: scanned/image-only OCR PDFs, automated outbound wire/ACH release, and tax K-1 filings/novel fund structures. Pilot trade-offs (ADR-007): SQLite default (GA: Postgres + `pgvector`), in-memory mock ledger, and static `X-API-Key` auth (GA: OIDC/JWT + mTLS). |
