"""Tests for v3.2.4 term binding, controller period close, and 30-clause eval corpus."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from waterfall_agent import (
    AuditStore,
    ClauseCitation,
    LPCommitment,
    WaterfallEngine,
    WaterfallInput,
)
from waterfall_agent.pipeline import (
    MissingOverrideProvenanceError,
    resolve_authoritative_waterfall_terms,
)
from waterfall_agent.rag import ClauseExtractorRAG


def test_lpa_term_binding_blocks_99_pct_hurdle_and_carry_without_override() -> None:
    rag = ClauseExtractorRAG()
    rag.citations["CIT-LPA-01"] = ClauseCitation(
        citation_id="CIT-LPA-01",
        fund_id="FUND-PE-IV",
        lp_id=None,
        doc_type="LPA",
        doc_ref="LPA.pdf",
        section_ref="Art. 5",
        extracted_rule="8% preferred hurdle; 20% carry",
        confidence=Decimal("0.99"),
        grounding_verified=True,
    )
    audit = AuditStore(":memory:")
    engine = WaterfallEngine()
    lp = LPCommitment(
        "FUND-PE-IV", "LP-001", Decimal("10000000.00"), Decimal("100000000.00")
    )
    inp = WaterfallInput(
        fund_id="FUND-PE-IV",
        period="2026-Q3",
        gross_proceeds=Decimal("2000000.00"),
        return_of_capital=Decimal("1000000.00"),
        hurdle_rate=Decimal("0.99"),
        carry_rate=Decimal("0.99"),
        base_mgmt_fee_rate=Decimal("0.0150"),
    )
    bound_inp, warnings = resolve_authoritative_waterfall_terms(
        rag=rag, audit=audit, inp=inp
    )
    assert bound_inp.hurdle_rate == Decimal("0.08")
    assert bound_inp.carry_rate == Decimal("0.20")
    assert "HURDLE_BOUND_FROM_VERIFIED_LPA" in warnings
    assert "CARRY_BOUND_FROM_VERIFIED_LPA" in warnings
    with pytest.raises(MissingOverrideProvenanceError):
        engine.compute_lp_allocation(
            lp,
            bound_inp,
            citation_id="CIT-LPA-01",
            proposal_id="P-99",
            provenance_warnings=warnings,
        )


def test_explicit_closed_periods_table_and_no_ledger_inference() -> None:
    audit = AuditStore(":memory:")
    with audit.atomic_write() as conn:
        conn.execute(
            "INSERT INTO funds (fund_id, name, hurdle_rate, carry_rate, base_mgmt_fee_rate, closed_periods) VALUES (?, ?, ?, ?, ?, ?)",
            ("FUND-PE-IV", "PE IV", "0.08", "0.20", "0.0150", ""),
        )
        conn.execute(
            "INSERT INTO ledger_entries (idempotency_key, proposal_id, fund_id, lp_id, period, entry_kind, amount, citation_id, reviewer_id, posted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "k1",
                "P1",
                "FUND-PE-IV",
                "LP-001",
                "2026-Q1",
                "DISTRIBUTION",
                "100.00",
                "C1",
                "CTRL-1",
                "2026-01-01T00:00:00Z",
            ),
        )
    rag = ClauseExtractorRAG()
    rag.citations["CIT-LPA-01"] = ClauseCitation(
        citation_id="CIT-LPA-01",
        fund_id="FUND-PE-IV",
        lp_id=None,
        doc_type="LPA",
        doc_ref="LPA.pdf",
        section_ref="Art. 5",
        extracted_rule="8% preferred hurdle; 20% carry",
        confidence=Decimal("0.99"),
        grounding_verified=True,
    )
    inp = WaterfallInput(
        "FUND-PE-IV",
        "2026-Q2",
        Decimal("1000.00"),
        Decimal("0.00"),
        Decimal("0.08"),
        Decimal("0.20"),
        Decimal("0.015"),
    )
    bound_inp, _ = resolve_authoritative_waterfall_terms(rag=rag, audit=audit, inp=inp)
    assert "2026-Q1" not in bound_inp.closed_periods
    with audit.atomic_write() as conn:
        conn.execute(
            "INSERT INTO closed_periods (fund_id, period, closed_by, reason, closed_at) VALUES (?, ?, ?, ?, ?)",
            (
                "FUND-PE-IV",
                "2026-Q1",
                "CTRL-1",
                "Quarter closed",
                "2026-04-01T00:00:00Z",
            ),
        )
    bound_inp2, _ = resolve_authoritative_waterfall_terms(rag=rag, audit=audit, inp=inp)
    assert "2026-Q1" in bound_inp2.closed_periods


def test_messy_clauses_30_corpus_distinct() -> None:
    corpus_path = (
        Path(__file__).resolve().parent.parent
        / "data"
        / "eval"
        / "messy_clauses_30.json"
    )
    cases = json.loads(corpus_path.read_text(encoding="utf-8"))
    assert len(cases) == 30
    texts = [c["text"] for c in cases]
    assert len(set(texts)) == 30


def test_close_period_endpoint_seeds_fund_and_blocks_missing_lpa_terms() -> None:
    from waterfall_agent.pipeline import resolve_authoritative_waterfall_terms

    audit = AuditStore(":memory:")
    audit.ensure_fund("FUND-PE-IV")
    with audit.atomic_write() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO closed_periods (fund_id, period, closed_by, reason, closed_at) VALUES (?, ?, ?, ?, ?)",
            (
                "FUND-PE-IV",
                "2026-Q1",
                "CTRL-1",
                "Controller period close",
                "2026-04-01T00:00:00Z",
            ),
        )
    row = audit.conn.execute(
        "SELECT period FROM closed_periods WHERE fund_id = ?", ("FUND-PE-IV",)
    ).fetchone()
    assert row is not None and row["period"] == "2026-Q1"

    rag = ClauseExtractorRAG()
    inp = WaterfallInput(
        "FUND-PE-IV",
        "2026-Q2",
        Decimal("1000.00"),
        Decimal("0.00"),
        Decimal("0.99"),
        Decimal("0.99"),
        Decimal("0.015"),
    )
    with pytest.raises(MissingOverrideProvenanceError):
        resolve_authoritative_waterfall_terms(rag=rag, audit=audit, inp=inp)


def test_compute_request_paid_in_capital_suppresses_commitment_fallback() -> None:
    from waterfall_agent.api import ComputeRequest

    req = ComputeRequest(proposal_id="P-PIC-1", paid_in_capital="5000000.00")
    assert req.paid_in_capital == "5000000.00"
    lp = LPCommitment(
        fund_id=req.fund_id,
        lp_id=req.lp_id,
        commitment_amount=Decimal(req.commitment_amount),
        total_fund_commitment=Decimal(req.total_fund_commitment),
        paid_in_capital=Decimal(req.paid_in_capital),
        has_mfn=True,
        mfn_cap_bps=50,
    )
    inp = WaterfallInput(
        fund_id=req.fund_id,
        period=req.period,
        gross_proceeds=Decimal("2000000.00"),
        return_of_capital=Decimal("1000000.00"),
        hurdle_rate=Decimal("0.08"),
        carry_rate=Decimal("0.20"),
        base_mgmt_fee_rate=Decimal("0.0150"),
    )
    prop = WaterfallEngine().compute_lp_allocation(lp, inp, "CIT-LPA-01", "P-PIC-1")
    assert "PREF_BASIS_COMMITMENT_FALLBACK" not in prop.risk_flags
    assert (
        prop.breakdown is not None
        and prop.breakdown.pref_basis_used == "paid_in_capital"
    )
