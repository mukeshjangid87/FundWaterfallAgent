PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS funds (
    fund_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    hurdle_rate NUMERIC NOT NULL,
    carry_rate NUMERIC NOT NULL,
    base_mgmt_fee_rate NUMERIC NOT NULL,
    closed_periods TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS lp_commitments (
    fund_id TEXT NOT NULL,
    lp_id TEXT NOT NULL,
    commitment_amount NUMERIC NOT NULL,
    fee_discount_bps INTEGER NOT NULL DEFAULT 0,
    has_mfn BOOLEAN NOT NULL DEFAULT 0,
    mfn_cap_bps INTEGER NOT NULL DEFAULT 0,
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
    confidence NUMERIC NOT NULL
);

CREATE TABLE IF NOT EXISTS hitl_queue (
    proposal_id TEXT PRIMARY KEY,
    fund_id TEXT NOT NULL,
    lp_id TEXT NOT NULL,
    period TEXT NOT NULL,
    entry_kind TEXT NOT NULL,
    amount NUMERIC NOT NULL,
    before_amount NUMERIC NOT NULL,
    after_amount NUMERIC NOT NULL,
    citation_id TEXT NOT NULL,
    risk_flags TEXT NOT NULL,
    status TEXT NOT NULL,
    reviewer_id TEXT,
    reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    idempotency_key TEXT PRIMARY KEY,
    fund_id TEXT NOT NULL,
    lp_id TEXT NOT NULL,
    period TEXT NOT NULL,
    entry_kind TEXT NOT NULL,
    amount NUMERIC NOT NULL,
    citation_id TEXT NOT NULL,
    proposal_id TEXT NOT NULL,
    target_system TEXT NOT NULL DEFAULT 'EFRONT_INVESTRAN',
    posted_at TEXT NOT NULL
);
