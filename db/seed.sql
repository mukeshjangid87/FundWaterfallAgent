INSERT OR IGNORE INTO funds (fund_id, name, base_currency, hurdle_rate, carry_rate, base_mgmt_fee_rate, closed_periods)
VALUES ('FUND-PE-IV', 'Apex Growth Fund IV', 'USD', '0.08', '0.20', '0.0150', '2026-Q1,2026-Q2');

INSERT OR IGNORE INTO lp_commitments (fund_id, lp_id, commitment_amount, fee_discount_bps, has_mfn, mfn_cap_bps)
VALUES
    ('FUND-PE-IV', 'LP-001', '10000000.00', 25, 1, 50),
    ('FUND-PE-IV', 'LP-002', '25000000.00', 50, 0, 50);
