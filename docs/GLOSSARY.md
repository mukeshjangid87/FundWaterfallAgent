# FundWaterfallAgent — Protocols, Algorithms, Standards, LPA & Governance Glossary

## Protocols, Headers & Auth Standards

| Term / Standard | Description |
| :--- | :--- |
| FASTAPI | Modern, high-performance Python web framework used primarily for building RESTful(Representational State Transfer) APIs quickly and efficiently. |
| HTTP/1.1 & ASGI | Application-layer request/response protocols served by Uvicorn (`api.py`, `mock_ledger_api.py`) for health checks, JSON APIs, and webhook callbacks. |
| X-Request-ID | Non-standard HTTP header assigning a unique identifier (UUIDv4 in `api.py`) to each request so developers can trace and correlate logs across clients, proxies, and microservices. |
| Bearer Token Authentication (RFC 6750) | HTTP `Authorization: Bearer <token>` scheme used to transmit JWT credentials on protected FastAPI routes. |
| JSON Web Token (JWT — RFC 7519) | Compact claims-based token format carrying `sub` (user or service ID), `role` (access level), `exp` (expiration time), `nbf` (not-before start time), `iss` (token issuer), and `aud` (intended target API)—plus fund/LP scope claims (authorized fund or Limited Partner boundaries) —for stateless API authorization. |
| HS256 (HMAC-SHA256 JWT Signing — RFC 7518) | Symmetric message-authentication signing algorithm used to verify JWT integrity in `verify_jwt_token()`. |
| HMAC-SHA256 Webhook Signatures | Keyed-hash payload signatures (`X-Webhook-Signature`) with optional timestamp replay-window checks (`X-Webhook-Timestamp`) used to authenticate inbound ledger callbacks. |
| Idempotency-Key Header | Request/webhook deduplication header carrying a scoped business key (`fund_id:lp_id:period:entry_kind`, plus `:{reverses_key}` for reversals) to prevent duplicate ledger commits on retries. |
| MCP (Model Context Protocol) Security Boundaries | Policy classification (`GREEN_READ_ONLY` vs. `RED_WRITE_GATED`) wrapping tool invocations so ledger writes fail closed without explicit HITL approval. |
| SSE / Stream Framing (Conceptual/Simulated) | Sequence-numbered chunk delivery model (`StreamRecoveryBuffer`) for reassembling interrupted streaming responses without duplicates. |

## Financial & Waterfall Algorithms

| Term / Standard | Description |
| :--- | :--- |
| IEEE-754 Decimal Arithmetic (`ROUND_HALF_UP`) | Fixed-point base-10 arithmetic used in `WaterfallEngine` (avoiding binary floating-point drift) to quantize currency amounts to two decimal places. |
| Pro-Rata Allocation | Proportional share calculation (`commitment_amount / total_fund_commitment`, quantized to 8 decimal places) distributing fund proceeds and ROC across LPs. |
| Tiered Waterfall Distribution (ROC, Pref, Catch-Up, Carry) | Sequential cash-waterfall algorithm allocating Return of Capital, preferred return (hurdle), GP catch-up (including exact partial catch-up tier-cap formula), and residual LP/GP carry splits. |
| MFN Cap & Fee-Offset Clamping | Rule-based covenant reconciliation taking `min(requested_bps, mfn_cap_bps)` and clamping net management-fee rates at zero. |
| Closed-Period `TRUE_UP` & Append-Only Reversals | Immutability policy that reclassifies adjustments in closed periods as `TRUE_UP` and corrects prior ledger entries via offsetting negative `REVERSAL` rows rather than mutations. |

## Retrieval, Grounding & Security Algorithms

| Term / Standard | Description |
| :--- | :--- |
| Sliding-Window Character Chunking | Deterministic page-scoped text splitter (900-character window, 150-character overlap) that preserves covenant context across boundaries and tags slices with `chunk_hash`. |
| SHA-256 Content/Prompt Hashing | Cryptographic digesting (`hashlib.sha256`) used for immutable `chunk_hash` lineage, `prompt_hash` telemetry, and fallback deduplication keys. |
| Synonym-Expanded Lexical Retrieval | Deterministic keyword-scoring retriever (`SYNONYM_MAP`) that expands query terms (e.g., `offset` ↔ `discount`) for zero-dependency offline/CI runs. |
| Regex & Unit-Aware Grounding Verification | Fail-closed citation verifier checking `doc_ref`, `page_num`, `chunk_hash`, whitespace-normalized `quote_span`, and `(value, unit)` token matching (preventing `bps` vs. `%` or section-number collisions). |
| Prompt-Injection Pattern Scanning | Heuristic regex detector screening retrieved chunks, rules, and quote spans for instruction-override phrases prior to compute. |
| RBAC / ABAC Scope Enforcement | Fail-closed authorization checks validating caller role (`ANALYST`, `CONTROLLER`, `AUDITOR`, `ADMIN`) and token-bound `fund_id`/`lp_id` scopes. |
| Maker-Checker Separation of Duties (SoD) | Governance rule requiring `reviewer_id != proposer_id` and restricting approvals/rejections to authorized reviewers. |

## Storage, Concurrency & Resilience Patterns

| Term / Standard | Description |
| :--- | :--- |
| SQLite `BEGIN IMMEDIATE` Transactions | Write-locking transaction mode with `PRAGMA busy_timeout = 5000` and `PRAGMA foreign_keys = ON` to serialize state transitions and prevent write races. |
| Per-Key Mutex Serialization | Fine-grained in-process lock map (`_key_locks`) serializing concurrent `post_entry()` and `reverse_entry()` calls sharing the same idempotency key. |
| Exponential Backoff with Bounded Retries | Retry loop for `TransientAdapterError` (e.g., `429`/`502`/timeouts) using `base_backoff_sec * 2^(attempt - 1)` up to `max_retries`. |
| Dead-Letter Queue (DLQ) Routing | Quarantine pattern persisting permanent schema errors (`PermanentAdapterError`) and retry-exhausted writes to `dead_letter_queue` for triage. |
| Versioned LRU Cache (`VersionedLRUCache`) | Thread-safe (`RLock`) `OrderedDict` cache keyed by `(corpus_version, key)` supporting atomic version-bumping invalidation (`invalidate_all`) to prevent stale reads. |
| PostgreSQL + `pgvector` (IVFFlat Cosine Index) | Planned multi-node relational and vector storage pattern using `NUMERIC` precision and cosine-distance approximate nearest-neighbor indexing. |

## Packaging, Tooling & Evaluation Standards

| Term / Standard | Description |
| :--- | :--- |
| PEP 517/518 `setuptools` & `pyproject.toml` | Declarative Python build and optional-dependency specification (`api`, `llm`, `dev`). |
| CI/CD Pipeline (GitHub Actions) | Automated Ubuntu workflow running `ruff`, `mypy`, `pytest`, golden eval gating (`--gate`), corpus assertions, and offline CLI smoke checks. |
| Precision / Recall / F1 & Guarded Eval Metrics | Classification scoring comparing raw LLM+verifier predictions (`model_*`) against rule-overridden outputs (`guarded_*`) alongside deduplication counts. |

## LPA & Legal Covenants

| Term / Standard | Description |
| :--- | :--- |
| Limited Partnership Agreement (LPA) | The governing contract between the General Partner (GP) and Limited Partners (LPs) establishing fund economics, capital call rules, waterfall tiers, reporting duties, and governance rights. |
| ILPA Model LPA | Institutional Limited Partners Association reference agreement (e.g., whole-of-fund waterfall model) standardizing definitions for commitments, preferred return, and Gross Asset Value. |
| Subscription Agreement | Binding investor agreement setting an LP's committed capital, representations, and admission into the fund. |
| Side Letter | Bilateral agreement alongside the LPA granting specific LPs tailored terms (such as MFN rights, fee discounts, or reporting modifications) that must be tracked per investor rather than fund-wide. |
| Most Favored Nation (MFN) Clause | Covenant allowing eligible LPs to elect more favorable fee or economic terms granted to peers, subject to caps and reconciliation rules. |
| Investment Period & Term Extensions | Defined window for deploying capital into new deals (followed by step-downs and follow-on limits) plus governed fund-life extensions before liquidation. |
| Recycling / Reinvestment Clause | Rule governing whether realized proceeds or returned capital can be re-called or reinvested rather than distributed. |

## LP, GP & Investor Economics

| Term / Standard | Description |
| :--- | :--- |
| Limited Partner (LP) | Passive capital provider with liability generally capped at committed capital and restricted management authority. |
| General Partner (GP) | Managing entity responsible for investment execution, operations, compliance, and fiduciary oversight. |
| Committed, Paid-In & Unfunded Capital | Total pledged capital, drawn/contributed capital to date, and remaining callable balance (adjusted for recallable distributions). |
| Capital Account | Partner-level ledger tracking contributions, allocations, distributions, fees, and tax/book adjustments. |
| Preferred Return (Hurdle Rate) | Minimum annualized return threshold (with explicit compounding and day-count conventions) accrued for LPs prior to GP carry. |
| GP Catch-Up | Tiered allocation accelerating GP distributions (often with gross-up/tier-cap math) until the target carry ratio is reached. |
| Carried Interest (Carry) | Performance-based share of profits allocated to the GP after governing waterfall hurdles. |
| Clawback & Escrow | Protection mechanism requiring GP return of excess carry distributions (backed by escrow, guarantees, or auditor sign-off) if fund outcomes fall short. |

## Waterfall Models & Fund Metrics

| Term / Standard | Description |
| :--- | :--- |
| Whole-of-Fund (European) Waterfall | Aggregate fund capital and hurdle recovery precede GP carry across the portfolio. |
| Deal-by-Deal (American) Waterfall | Carry is tested per exit/investment, increasing interim clawback and escrow sensitivity. |
| Hybrid Waterfall | Combines deal-level mechanics with fund-level hurdles, holdbacks, or reconciliation gates. |
| DPI (Distributions to Paid-In) | Ratio of cumulative distributions returned to LPs over paid-in capital, directly shaped by waterfall timing. |
| NAV (Net Asset Value) | Period-end valuation of fund assets minus liabilities used for reporting and notice schedules. |

## Reporting Standards, Notices & Counterparties

| Term / Standard | Description |
| :--- | :--- |
| ILPA Capital Call & Distribution Templates | Standardized reporting schemas (including v2.0 guidance and implementation timelines) for notices, transaction types, and reconciliation. |
| Capital Call / Drawdown Notice | Formal GP demand specifying due dates, permitted uses, wire instructions, and per-LP pro-rata amounts within unfunded limits. |
| Distribution Notice | Statement detailing cash/in-kind payouts and tier classification (ROC, pref, catch-up, carry). |
| Default & Remedies | LPA-defined cure periods, interest/penalties, or forfeiture mechanics when an LP misses a capital call. |
| LPAC (Limited Partner Advisory Committee) | Investor representative body consulted on conflicts, valuations, waivers, and certain LPA amendments. |
| Fund Administrator & Auditor | Independent service providers validating NAVs, waterfall schedules, clawback tests, and financial statements. |
