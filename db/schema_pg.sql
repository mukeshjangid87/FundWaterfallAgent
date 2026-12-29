-- PostgreSQL + pgvector schema for multi-node FDE production deployments.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS funds (
    fund_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    base_currency TEXT NOT NULL DEFAULT 'USD',
    hurdle_rate NUMERIC(10,6) NOT NULL,
    carry_rate NUMERIC(10,6) NOT NULL,
    base_mgmt_fee_rate NUMERIC(10,6) NOT NULL,
    closed_periods TEXT[] NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id BIGSERIAL PRIMARY KEY,
    doc_ref TEXT NOT NULL,
    page_num INT NOT NULL,
    chunk_index INT NOT NULL,
    chunk_hash TEXT NOT NULL,
    text TEXT NOT NULL,
    embedding vector(1536),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chunks_embedding ON document_chunks USING ivfflat (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS hitl_queue (
    proposal_id TEXT PRIMARY KEY,
    fund_id TEXT NOT NULL,
    lp_id TEXT NOT NULL,
    period TEXT NOT NULL,
    entry_kind TEXT NOT NULL,
    amount NUMERIC(18,2) NOT NULL,
    citation_id TEXT NOT NULL,
    proposer_id TEXT NOT NULL,
    reviewer_id TEXT,
    status TEXT NOT NULL,
    risk_flags JSONB NOT NULL DEFAULT '[]'::jsonb,
    decision_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    idempotency_key TEXT PRIMARY KEY,
    proposal_id TEXT NOT NULL,
    fund_id TEXT NOT NULL,
    lp_id TEXT NOT NULL,
    period TEXT NOT NULL,
    entry_kind TEXT NOT NULL,
    amount NUMERIC(18,2) NOT NULL,
    citation_id TEXT NOT NULL,
    reviewer_id TEXT NOT NULL,
    reverses_key TEXT,
    reversal_reason TEXT,
    posted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS dead_letter_queue (
    dlq_id BIGSERIAL PRIMARY KEY,
    proposal_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    error_type TEXT NOT NULL,
    error_message TEXT NOT NULL,
    attempts INT NOT NULL,
    failed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_events (
    event_id BIGSERIAL PRIMARY KEY,
    event_type TEXT NOT NULL,
    proposal_id TEXT,
    fund_id TEXT,
    lp_id TEXT,
    actor_id TEXT,
    model_id TEXT,
    prompt_hash TEXT,
    chunk_hashes JSONB NOT NULL DEFAULT '[]'::jsonb,
    input_tokens INT,
    output_tokens INT,
    latency_ms INT,
    payload_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


CREATE TABLE IF NOT EXISTS lp_commitments (
    fund_id TEXT NOT NULL REFERENCES funds(fund_id),
    lp_id TEXT NOT NULL,
    commitment_amount NUMERIC(18,2) NOT NULL,
    fee_discount_bps INT NOT NULL DEFAULT 0,
    has_mfn BOOLEAN NOT NULL DEFAULT FALSE,
    mfn_cap_bps INT NOT NULL DEFAULT 50,
    PRIMARY KEY (fund_id, lp_id)
);

CREATE TABLE IF NOT EXISTS closed_periods (
    fund_id TEXT NOT NULL REFERENCES funds(fund_id),
    period TEXT NOT NULL,
    closed_by TEXT NOT NULL,
    reason TEXT,
    closed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (fund_id, period)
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
    page_num INT,
    chunk_hash TEXT,
    grounding_verified BOOLEAN NOT NULL DEFAULT FALSE,
    verification_notes TEXT
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    idempotency_key TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_events_proposal_id ON audit_events(proposal_id);
