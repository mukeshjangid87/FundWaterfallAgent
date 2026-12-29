"""Scoped pytest checks for waterfall contracts, reconciliation, and fail-closed grounding."""

from decimal import Decimal

import pytest

from waterfall_agent import (
    AuditStore,
    ClauseCitation,
    DocumentChunk,
    HITLQueue,
    LPCommitment,
    MissingOverrideProvenanceError,
    UngroundedCitationError,
    WaterfallEngine,
    WaterfallInput,
    compute_and_stage_proposal,
    verify_citation_grounding,
)
from waterfall_agent.rag import ClauseExtractorRAG


def test_waterfall_breakdown_and_10m_vs_100m_reconciliation() -> None:
    engine = WaterfallEngine()
    inp = WaterfallInput(
        fund_id="FUND-PE-IV",
        period="2026-Q3",
        gross_proceeds=Decimal("2000000.00"),
        return_of_capital=Decimal("1000000.00"),
        hurdle_rate=Decimal("0.08"),
        carry_rate=Decimal("0.20"),
        catch_up_rate=Decimal("1.00"),
        accrual_fraction=Decimal("0.25"),
        base_mgmt_fee_rate=Decimal("0.0150"),
        closed_periods=("2026-Q1", "2026-Q2"),
    )
    lp_10m = LPCommitment(
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        commitment_amount=Decimal("10000000.00"),
        total_fund_commitment=Decimal("100000000.00"),
        fee_discount_bps=25,
        has_mfn=True,
        mfn_cap_bps=50,
    )
    lp_100m = LPCommitment(
        fund_id="FUND-PE-IV",
        lp_id="LP-100M",
        commitment_amount=Decimal("100000000.00"),
        total_fund_commitment=Decimal("100000000.00"),
        fee_discount_bps=25,
        has_mfn=True,
        mfn_cap_bps=50,
    )

    prop_10m = engine.compute_lp_allocation(
        lp_10m, inp, "CIT-MFN-001", "P-10M", effective_discount_bps=120
    )
    prop_100m = engine.compute_lp_allocation(
        lp_100m, inp, "CIT-MFN-001", "P-100M", effective_discount_bps=120
    )

    assert prop_10m.breakdown is not None
    assert prop_10m.breakdown.pro_rata_share == Decimal("0.10000000")
    assert prop_10m.breakdown.gross_proceeds_share == Decimal("200000.00")
    assert prop_10m.breakdown.tier1_roc == Decimal("100000.00")
    assert prop_10m.breakdown.tier2_preferred_return == Decimal("100000.00")
    assert prop_10m.breakdown.effective_discount_bps == 50

    assert prop_100m.breakdown is not None
    assert prop_100m.breakdown.pro_rata_share == Decimal("1.00000000")
    assert prop_100m.amount > prop_10m.amount


def test_quote_span_chunk_hash_and_unit_aware_grounding() -> None:
    chunk = DocumentChunk(
        doc_ref="SL_LP001.pdf",
        page_num=2,
        chunk_index=0,
        text="Section 3. 25 bps management fee discount on committed capital.",
        chunk_hash="hash-2-0",
    )
    bad_unit = ClauseCitation(
        citation_id="CIT-UNIT",
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        doc_type="SIDE_LETTER",
        doc_ref="SL_LP001.pdf",
        section_ref="Sec. 3",
        extracted_rule="25% management fee discount",
        confidence=Decimal("0.90"),
        page_num=2,
        chunk_hash="hash-2-0",
        quote_span="25 bps management fee discount",
    )
    ok_unit, reason_unit = verify_citation_grounding(bad_unit, [chunk])
    assert not ok_unit and "UNGROUNDED_NUMBERS" in reason_unit

    bad_span = ClauseCitation(
        citation_id="CIT-SPAN",
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        doc_type="SIDE_LETTER",
        doc_ref="SL_LP001.pdf",
        section_ref="Sec. 3",
        extracted_rule="25 bps management fee discount",
        confidence=Decimal("0.90"),
        page_num=2,
        chunk_hash="hash-2-0",
        quote_span="non-existent quote",
    )
    ok_span, reason_span = verify_citation_grounding(bad_span, [chunk])
    assert not ok_span and "QUOTE_SPAN_MISMATCH" in reason_span


def test_fail_closed_staging_and_provenance_override() -> None:
    audit = AuditStore(":memory:")
    queue = HITLQueue(audit)
    engine = WaterfallEngine()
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
        verification_notes="VERIFIED",
    )
    rag.citations["CIT-SL-001"] = ClauseCitation(
        citation_id="CIT-SL-001",
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        doc_type="SIDE_LETTER",
        doc_ref="SL_LP001.pdf",
        section_ref="Sec. 3",
        extracted_rule="25 bps discount",
        confidence=Decimal("0.95"),
        grounding_verified=False,
        verification_notes="QUOTE_SPAN_MISMATCH",
    )
    rag.citations["CIT-MFN-001"] = ClauseCitation(
        citation_id="CIT-MFN-001",
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        doc_type="MFN",
        doc_ref="MFN_ELECTION_Q3.pdf",
        section_ref="Sec. 1",
        extracted_rule="50 bps discount",
        confidence=Decimal("0.95"),
        grounding_verified=True,
        verification_notes="VERIFIED",
    )
    lp = LPCommitment(
        "FUND-PE-IV",
        "LP-001",
        Decimal("10000000.00"),
        fee_discount_bps=25,
        has_mfn=True,
    )
    inp = WaterfallInput(
        fund_id="FUND-PE-IV",
        period="2026-Q3",
        gross_proceeds=Decimal("2000000.00"),
        return_of_capital=Decimal("1000000.00"),
        hurdle_rate=Decimal("0.08"),
        carry_rate=Decimal("0.20"),
        base_mgmt_fee_rate=Decimal("0.0150"),
    )

    with pytest.raises(UngroundedCitationError):
        compute_and_stage_proposal(
            rag=rag,
            engine=engine,
            queue=queue,
            audit=audit,
            lp=lp,
            inp=inp,
            proposal_id="P-BLOCKED",
            proposer_id="AGENT-WF-01",
            mfn_cap_bps=50,
        )

    with pytest.raises(MissingOverrideProvenanceError):
        compute_and_stage_proposal(
            rag=rag,
            engine=engine,
            queue=queue,
            audit=audit,
            lp=lp,
            inp=inp,
            proposal_id="P-NO-PROV",
            proposer_id="AGENT-WF-01",
            mfn_cap_bps=50,
            allow_ungrounded_override=True,
            override_provenance="",
        )

    prop = compute_and_stage_proposal(
        rag=rag,
        engine=engine,
        queue=queue,
        audit=audit,
        lp=lp,
        inp=inp,
        proposal_id="P-OVERRIDE-OK",
        proposer_id="AGENT-WF-01",
        mfn_cap_bps=50,
        allow_ungrounded_override=True,
        override_provenance="CFO-TICKET-402",
        structured_covenant_override={"fee_discount_bps": 35},
    )
    assert prop.override_provenance == "CFO-TICKET-402"
    assert "COVENANT_OVERRIDE_WARNING" in prop.risk_flags
    assert "UNGROUNDED_CITATION_OVERRIDE" in prop.risk_flags


def test_compute_and_stage_proposal_happy_path_verified_citations() -> None:
    audit = AuditStore(":memory:")
    queue = HITLQueue(audit)
    engine = WaterfallEngine()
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
        verification_notes="VERIFIED",
    )
    rag.citations["CIT-SL-001"] = ClauseCitation(
        citation_id="CIT-SL-001",
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        doc_type="SIDE_LETTER",
        doc_ref="SL_LP001.pdf",
        section_ref="Sec. 3",
        extracted_rule="25 bps discount",
        confidence=Decimal("0.95"),
        grounding_verified=True,
        verification_notes="VERIFIED",
    )
    rag.citations["CIT-MFN-001"] = ClauseCitation(
        citation_id="CIT-MFN-001",
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        doc_type="MFN",
        doc_ref="MFN_ELECTION_Q3.pdf",
        section_ref="Sec. 1",
        extracted_rule="50 bps discount",
        confidence=Decimal("0.95"),
        grounding_verified=True,
        verification_notes="VERIFIED",
    )
    lp = LPCommitment(
        "FUND-PE-IV",
        "LP-001",
        Decimal("10000000.00"),
        fee_discount_bps=25,
        has_mfn=True,
    )
    inp = WaterfallInput(
        fund_id="FUND-PE-IV",
        period="2026-Q3",
        gross_proceeds=Decimal("2000000.00"),
        return_of_capital=Decimal("1000000.00"),
        hurdle_rate=Decimal("0.08"),
        carry_rate=Decimal("0.20"),
        base_mgmt_fee_rate=Decimal("0.0150"),
    )
    proposal = compute_and_stage_proposal(
        rag=rag,
        engine=engine,
        queue=queue,
        audit=audit,
        lp=lp,
        inp=inp,
        proposal_id="P-HAPPY-01",
        proposer_id="AGENT-WF-01",
        mfn_cap_bps=50,
    )
    assert proposal.proposal_id == "P-HAPPY-01"
    assert proposal.citation_id == "CIT-MFN-001"
