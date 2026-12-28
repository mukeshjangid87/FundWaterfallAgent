## 6-Point FDE Design Framework

| # | Dimension | How `FundWaterfallAgent ` Answers It |
| :--- | :--- | :--- |
| **1** | **Failure Cost & Scope** | Wrong carry splits or missed MFN caps cause silent LP over/under-payments; prompt-injected footnotes risk unauthorized discounts. **Boundary:** text-based PDFs → grounded proposals → HITL → ledger staging (no OCR or cash wire release). |
| **2** | **LLM vs. Deterministic (+ MCP Badges)** | **LLM/RAG (`GREEN_READ_ONLY`):** PDF chunking, synonym retrieval (`offset` ↔ `discount`), citation extraction, and injection scanning. **Deterministic Python (`Decimal`):** waterfall math (`ROUND_HALF_UP`), MFN cap clamping, and closed-period `TRUE_UP`. **Gated writes (`RED_WRITE_GATED`):** `MCPTool.invoke()` fails closed unless `hitl_approved=True`. |
| **3** | **Hold & Review (`PENDING_HITL`)** | Every allocation proposal pauses in `PENDING_HITL` with explicit risk flags (`MFN_OVERRIDE_APPLIED`, `CLOSED_PERIOD_TRUE_UP`, `UNGROUNDED_CITATION_REVIEW`). Maker-checker SoD enforces `reviewer_id != proposer_id` before approval or rejection. |
| **4** | **Resilient Writes** | Every ledger entry carries its `citation_id`, `chunk_hash`, and scoped `Idempotency-Key` (`fund_id:lp_id:period:entry_kind`). Transient `502`/timeout errors retry with exponential backoff; permanent `400`/exhausted errors go to `dead_letter_queue`; posted mistakes are fixed via offsetting negative `REVERSAL` entries (never deleted/overwritten). |
| **5** | **Evals & Tests** | **35-case golden eval suite** (`tests/golden_evals.json`): 15 valid grounded, 7 hallucinated numbers, 6 page mismatches, 7 prompt injections. **22 pytest tests** (20 numbered inventory items in `docs/EVALS.md`; `tests/test_waterfall_evals.py`) covering RAG, grounding, SoD, idempotency/DLQ/reversal, Decimal MFN cap, ACL, versioned LRU cache, stream recovery, and latency budget. |
| **6** | **Honest Gaps / Out of Scope** | Out of scope: scanned/image-only OCR PDFs, automated outbound wire/ACH release, and tax K-1 filings/novel fund structures. Pilot trade-offs (ADR-007): SQLite default (Production: Postgres + `pgvector`), in-memory mock ledger, and HS256 Bearer JWT auth (Production: OIDC/JWT + mTLS). |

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

## Post-Review Verification Update (v3.2.1)
- Fixed GP carry double-counting in `WaterfallEngine`: `tier3_gp_catch_up` uses `pref * carry / (catch_up_rate - carry)` capped at remaining cash, and partial catch-up tiers split remaining catch-up dollars with the LP (`$1M` profit, `$80k` pref, `20%` carry => `$200,000` total GP carry).
- Enforced `CONTROLLER` / `ADMIN` role check on `allow_ungrounded_override` and `structured_covenant_override` in `src/waterfall_agent/api.py`.
- Added regression tests covering full/partial catch-up, SoD, idempotency/retries/DLQ, append-only reversals, ACL, versioned LRU cache, stream recovery, and `RED_WRITE_GATED` MCP blocking.
- Cleaned `[FDE-n]` and `# REVIEW:` comments across source files while preserving this scorecard intact.

## Staff Review Remediation (v3.2.2)
- Added `tier3_lp_catch_up` and gross-proceeds reconciliation assertion in `WaterfallEngine`.
- Switched preferred return basis to `paid_in_capital` (with flagged commitment fallback).
- Bound hurdle/carry/catch-up and closed periods from verified LPA/ledger records.
- Added 32-clause messy corpus (`data/eval/messy_clauses_32.json`) and eval runner (`scripts/run_messy_llm_eval.py`).
