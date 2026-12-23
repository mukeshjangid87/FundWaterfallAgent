INSERT OR IGNORE INTO funds (fund_id, name, hurdle_rate, carry_rate, base_mgmt_fee_rate, closed_periods)
VALUES ('FUND-PE-IV', 'Blackstone-Style Growth IV', '0.08', '0.20', '0.0150', '["2026-Q1","2026-Q2"]');

INSERT OR IGNORE INTO lp_commitments (fund_id, lp_id, commitment_amount, fee_discount_bps, has_mfn, mfn_cap_bps)
VALUES
    ('FUND-PE-IV', 'LP-001', '10000000.00', 25, 1, 50),
    ('FUND-PE-IV', 'LP-002', '25000000.00', 50, 0, 0),
    ('FUND-PE-IV', 'LP-003', '5000000.00', 0, 1, 50);

INSERT OR IGNORE INTO clause_citations (citation_id, fund_id, lp_id, doc_type, doc_ref, section_ref, extracted_rule, confidence)
VALUES
    ('CIT-LPA-01', 'FUND-PE-IV', NULL, 'LPA', 'LPA_2025.pdf', 'Art. 6.2(a)', '8% preferred hurdle; 20% carry after ROC; 150 bps base mgmt fee', '0.98'),
    ('CIT-SL-001', 'FUND-PE-IV', 'LP-001', 'SIDE_LETTER', 'SL_LP001.pdf', 'Sec. 3', '25 bps management fee discount', '0.95'),
    ('CIT-MFN-001', 'FUND-PE-IV', 'LP-001', 'MFN', 'MFN_ELECTION_Q3.pdf', 'Sec. 1', 'Elects LP-002 50 bps fee discount (capped at 50 bps)', '0.92'),
    ('CIT-FIN-Q2', 'FUND-PE-IV', NULL, 'QUARTERLY_FIN', 'Q2_2026_FINANCIALS.pdf', 'Schedule B', 'Q2 2026 gross proceeds 2000000.00; ROC 1000000.00', '0.99');
