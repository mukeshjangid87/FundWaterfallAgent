-- Seed data for FundWaterfallAgent v3.0.0 local testing
INSERT OR IGNORE INTO funds (fund_id, name, currency, closed_periods)
VALUES ('FUND-PE-IV', 'Fund PE IV LP', 'USD', '2026-Q1,2026-Q2');

INSERT OR IGNORE INTO lp_commitments (fund_id, lp_id, commitment_amount, fee_discount_bps, has_mfn, mfn_cap_bps)
VALUES ('FUND-PE-IV', 'LP-001', '10000000.00', 25, 1, 50);
