-- SQLite audit & state schema for FundWaterfallAgent.
-- FDE Note: Enforces foreign keys, scoped idempotency via PRIMARY KEY, and append-only auditability.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS funds (
    fund_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    base_currency TEXT NOT NULL DEFAULT 'USD',
    hurdle_rate TEXT NOT NULL,
    carry_rate TEXT NOT NULL,
    base_mgmt_fee_rate TEXT NOT NULL,
    closed_periods TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lp_commitments (
    fund_id TEXT NOT NULL,
    lp_id TEXT NOT NULL,
    commitment_amount TEXT NOT NULL,
    fee_discount_bps INTEGER NOT NULL DEFAULT 0,
    has_mfn INTEGER NOT NULL DEFAULT 0,
    mfn_cap_bps INTEGER NOT NULL DEFAULT 50,
    PRIMARY KEY (fund_id, lp_id),
    FOREIGN KEY (fund_id) REFERENCES funds(fund_id)
);

CREATE TABLE IF NOT EXISTS clause_citations (
    citation_id TEXT PRIMARY KEY,
    fund_id TEXT NOT NULL,
    lp_id TEXT,
    doc_type TEXT NOT NULL,
    doc_ref TEXT NOT NULL,
    section_ref TEXT NOT NULL,
    extracted_rule TEXT NOT NULL,
    confidence TEXT NOT NULL,
    page_num INTEGER,
    chunk_hash TEXT,
    grounding_verified INTEGER NOT NULL DEFAULT 0,
    verification_notes TEXT
);

CREATE TABLE IF NOT EXISTS hitl_queue (
    proposal_id TEXT PRIMARY KEY,
    fund_id TEXT NOT NULL,
    lp_id TEXT NOT NULL,
    period TEXT NOT NULL,
    entry_kind TEXT NOT NULL,
    amount TEXT NOT NULL,
    citation_id TEXT NOT NULL,
    proposer_id TEXT NOT NULL,
    reviewer_id TEXT,
    status TEXT NOT NULL,
    risk_flags TEXT NOT NULL,
    decision_reason TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    idempotency_key TEXT PRIMARY KEY, -- Scoped: fund_id:lp_id:period:entry_kind
    proposal_id TEXT NOT NULL,
    fund_id TEXT NOT NULL,
    lp_id TEXT NOT NULL,
    period TEXT NOT NULL,
    entry_kind TEXT NOT NULL,
    amount TEXT NOT NULL,
    citation_id TEXT NOT NULL,
    reviewer_id TEXT NOT NULL,
    reverses_key TEXT,               -- Links REVERSAL entries back to original ledger entry
    reversal_reason TEXT,
    posted_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dead_letter_queue (
    dlq_id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    error_type TEXT NOT NULL,
    error_message TEXT NOT NULL,
    attempts INTEGER NOT NULL,
    failed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    proposal_id TEXT,
    fund_id TEXT,
    lp_id TEXT,
    actor_id TEXT,
    model_id TEXT,
    prompt_hash TEXT,
    chunk_hashes TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    latency_ms INTEGER,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);


CREATE TABLE IF NOT EXISTS webhook_deliveries (
    idempotency_key TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    received_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS closed_periods (
    fund_id TEXT NOT NULL,
    period TEXT NOT NULL,
    closed_by TEXT NOT NULL,
    reason TEXT,
    closed_at TEXT NOT NULL,
    PRIMARY KEY (fund_id, period),
    FOREIGN KEY (fund_id) REFERENCES funds(fund_id)
);

CREATE INDEX IF NOT EXISTS idx_audit_events_proposal_id ON audit_events(proposal_id);
