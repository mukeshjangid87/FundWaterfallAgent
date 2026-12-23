from decimal import Decimal
from pathlib import Path
import pytest

from waterfall_agent import (
    AllocationProposal,
    ClauseExtractorRAG,
    EntryKind,
    HITLQueue,
    HITLStatus,
    LPCommitment,
    LedgerWriter,
    MCPBadge,
    MCPTool,
    WaterfallEngine,
    WaterfallInput,
)

DOCS_DIR = Path(__file__).resolve().parent.parent / "data" / "docs"


def _base_input(
    period: str = "2026-Q3",
    proceeds: str = "2000000.00",
    closed: tuple[str, ...] = ("2026-Q1", "2026-Q2"),
) -> WaterfallInput:
    return WaterfallInput(
        fund_id="FUND-PE-IV",
        period=period,
        gross_proceeds=Decimal(proceeds),
        return_of_capital=Decimal("1000000.00"),
        hurdle_rate=Decimal("0.08"),
        carry_rate=Decimal("0.20"),
        base_mgmt_fee_rate=Decimal("0.0150"),
        closed_periods=closed,
    )


def test_ingest_and_extract_multipage_pdfs_offline():
    rag = ClauseExtractorRAG(chunk_size=900, overlap=150, mode="offline")
    pdf_count, chunk_count = rag.ingest_directory(DOCS_DIR)
    assert pdf_count == 4
    assert chunk_count >= 14

    citations = rag.extract_all()
    assert len(citations) == 4
    assert rag.get_citation("CIT-LPA-01").doc_ref == "LPA_2025.pdf"
    assert rag.get_citation("CIT-LPA-01").page_num == 4
    assert rag.extract_fee_discount_bps(rag.get_citation("CIT-SL-001")) == 25
    assert rag.extract_fee_discount_bps(rag.get_citation("CIT-MFN-001")) == 50


def test_llm_mode_requires_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    rag = ClauseExtractorRAG(mode="llm")
    rag.ingest_directory(DOCS_DIR)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        rag.extract_all()


def test_mandatory_hitl_blocks_unapproved_write():
    engine = WaterfallEngine()
    queue = HITLQueue()
    ledger = LedgerWriter()

    lp = LPCommitment("FUND-PE-IV", "LP-001", Decimal("10000000.00"), fee_discount_bps=25)
    proposal = engine.compute_lp_allocation(lp, _base_input(), "CIT-SL-001", "PROP-1")
    queue.enqueue(proposal)

    assert proposal.status == HITLStatus.PENDING_HITL
    with pytest.raises(PermissionError):
        ledger.post_entry(proposal, hitl_approved=False)


def test_idempotency_prevents_double_posting():
    engine = WaterfallEngine()
    queue = HITLQueue()
    ledger = LedgerWriter()

    lp = LPCommitment("FUND-PE-IV", "LP-002", Decimal("25000000.00"), fee_discount_bps=50)
    proposal = engine.compute_lp_allocation(lp, _base_input(), "CIT-LPA-01", "PROP-2")
    queue.enqueue(proposal)
    queue.approve("PROP-2", reviewer_id="CTRL-01")

    first = ledger.post_entry(proposal, hitl_approved=True)
    second = ledger.post_entry(proposal, hitl_approved=True)

    assert ledger.count() == 1
    assert first["idempotency_key"] == second["idempotency_key"]
    assert first["posted_at"] == second["posted_at"]


def test_closed_period_mfn_routes_to_true_up():
    rag = ClauseExtractorRAG(mode="offline")
    rag.ingest_directory(DOCS_DIR)
    rag.extract_all()

    lp_bps = rag.extract_fee_discount_bps(rag.get_citation("CIT-SL-001"))
    peer_bps = rag.extract_fee_discount_bps(rag.get_citation("CIT-MFN-001"))
    conflict, effective_bps = rag.detect_mfn_conflict(lp_bps=lp_bps, peer_bps=peer_bps, mfn_cap_bps=50)
    assert conflict is True
    assert effective_bps == 50

    engine = WaterfallEngine()
    lp = LPCommitment("FUND-PE-IV", "LP-001", Decimal("10000000.00"), fee_discount_bps=lp_bps, has_mfn=True, mfn_cap_bps=50)
    proposal = engine.compute_lp_allocation(lp, _base_input(period="2026-Q2"), "CIT-MFN-001", "PROP-3")

    assert proposal.entry_kind == EntryKind.TRUE_UP
    assert "CLOSED_PERIOD_TRUE_UP" in proposal.risk_flags
    assert "MFN_OVERRIDE_APPLIED" in proposal.risk_flags


@pytest.mark.parametrize(
    "proceeds,expected_flag",
    [
        ("0.00", "ZERO_DISTRIBUTION"),
        ("-500000.00", "NEGATIVE_PROCEEDS_CLAWBACK_CHECK"),
        ("40000000.00", "OUTLIER_AMOUNT"),
    ],
)
def test_boundary_and_outlier_evals(proceeds: str, expected_flag: str):
    engine = WaterfallEngine()
    lp = LPCommitment("FUND-PE-IV", "LP-002", Decimal("25000000.00"))
    proposal = engine.compute_lp_allocation(lp, _base_input(proceeds=proceeds), "CIT-LPA-01", f"PROP-{proceeds}")
    assert expected_flag in proposal.risk_flags


def test_mcp_red_tool_requires_hitl_flag():
    ledger = LedgerWriter()
    red_tool = MCPTool("post_ledger_entry", MCPBadge.RED_WRITE_GATED, ledger.post_entry)
    proposal = AllocationProposal(
        proposal_id="PROP-X",
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        period="2026-Q3",
        entry_kind=EntryKind.DISTRIBUTION,
        amount=Decimal("100.00"),
        before_amount=Decimal("0.00"),
        after_amount=Decimal("100.00"),
        citation_id="CIT-LPA-01",
        status=HITLStatus.APPROVED,
        reviewer_id="CTRL-01",
    )
    with pytest.raises(PermissionError):
        red_tool.invoke(proposal, hitl_approved=False)

    rec = red_tool.invoke(proposal, hitl_approved=True)
    assert rec["idempotency_key"] == "FUND-PE-IV:LP-001:2026-Q3:DISTRIBUTION"
