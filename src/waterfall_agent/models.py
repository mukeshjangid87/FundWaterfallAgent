"""Domain contracts and enums for FundWaterfallAgent.

FDE Design Note:
- Explicit enums prevent stringly-typed MCP channel or HITL state bugs.
- Frozen dataclasses for chunks/citations/inputs/breakdowns protect lineage snapshots.
- AllocationProposal.idempotency_key encodes the business scope so retries are safe.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Optional


class MCPBadge(str, Enum):
    """Security classification for Model Context Protocol (MCP) tools."""

    GREEN_READ_ONLY = "GREEN_READ_ONLY"
    RED_WRITE_GATED = "RED_WRITE_GATED"


class HITLStatus(str, Enum):
    """Maker-checker workflow states for allocation proposals."""

    PENDING_HITL = "PENDING_HITL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class EntryKind(str, Enum):
    """Accounting entry classifications; REVERSAL preserves append-only history."""

    DISTRIBUTION = "DISTRIBUTION"
    CAPITAL_CALL = "CAPITAL_CALL"
    TRUE_UP = "TRUE_UP"
    REVERSAL = "REVERSAL"


@dataclass(frozen=True)
class DocumentChunk:
    """Immutable text slice from a PDF page with cryptographic lineage hash."""

    doc_ref: str
    page_num: int
    chunk_index: int
    text: str
    chunk_hash: str


@dataclass(frozen=True)
class ClauseCitation:
    """Grounded covenant or financial rule extracted from a source document."""

    citation_id: str
    fund_id: str
    lp_id: Optional[str]
    doc_type: str
    doc_ref: str
    section_ref: str
    extracted_rule: str
    confidence: Decimal
    page_num: Optional[int] = None
    chunk_hash: Optional[str] = None
    quote_span: Optional[str] = None
    fee_discount_bps: Optional[int] = None
    mfn_cap_bps: Optional[int] = None
    hurdle_rate: Optional[Decimal] = None
    carry_rate: Optional[Decimal] = None
    catch_up_rate: Optional[Decimal] = None
    closed_periods: tuple[str, ...] = ()
    grounding_verified: bool = False
    verification_notes: str = ""


@dataclass(frozen=True)
class LPCommitment:
    """Limited Partner economic terms including pro-rata share, fee discount, and MFN cap."""

    fund_id: str
    lp_id: str
    commitment_amount: Decimal
    total_fund_commitment: Decimal = Decimal("100000000.00")
    paid_in_capital: Decimal = Decimal("0.00")
    fee_discount_bps: int = 0
    has_mfn: bool = False
    mfn_cap_bps: int = 50

    @property
    def pro_rata_share(self) -> Decimal:
        """Exact pro-rata LP commitment share of the fund."""
        if self.total_fund_commitment <= Decimal("0.00"):
            return Decimal("1.00000000")
        return (self.commitment_amount / self.total_fund_commitment).quantize(Decimal("0.00000001"))


@dataclass(frozen=True)
class WaterfallInput:
    """Fund-level waterfall inputs, accrual fraction, catch-up, and closed-period markers."""

    fund_id: str
    period: str
    gross_proceeds: Decimal
    return_of_capital: Decimal
    hurdle_rate: Decimal
    carry_rate: Decimal
    base_mgmt_fee_rate: Decimal
    catch_up_rate: Decimal = Decimal("1.00")
    accrual_fraction: Decimal = Decimal("0.25")
    closed_periods: tuple[str, ...] = ()
    posting_period: Optional[str] = None


@dataclass(frozen=True)
class WaterfallBreakdown:
    """Typed breakdown of pro-rata share, waterfall tiers, catch-up, carry split, and fee offset."""

    fund_id: str
    lp_id: str
    period: str
    pro_rata_share: Decimal
    gross_proceeds_share: Decimal
    tier1_roc: Decimal
    tier2_preferred_return: Decimal
    tier3_gp_catch_up: Decimal
    tier3_lp_catch_up: Decimal
    tier4_lp_split: Decimal
    tier4_gp_carry: Decimal
    quarterly_mgmt_fee: Decimal
    effective_discount_bps: int
    net_lp_allocation: Decimal
    total_gp_carry: Decimal
    pref_basis_used: str = "paid_in_capital"


@dataclass
class AllocationProposal:
    """Mutable workflow record moving from PENDING_HITL -> APPROVED/REJECTED -> LEDGER."""

    proposal_id: str
    fund_id: str
    lp_id: str
    period: str
    entry_kind: EntryKind
    amount: Decimal
    citation_id: str
    proposer_id: str = "AGENT-WF-01"
    reviewer_id: Optional[str] = None
    risk_flags: list[str] = field(default_factory=list)
    status: HITLStatus = HITLStatus.PENDING_HITL
    decision_reason: Optional[str] = None
    reverses_key: Optional[str] = None
    reversal_reason: Optional[str] = None
    breakdown: Optional[WaterfallBreakdown] = None
    override_provenance: Optional[str] = None

    @property
    def idempotency_key(self) -> str:
        """Scoped idempotency key preventing duplicate ledger commits on retry."""
        base = f"{self.fund_id}:{self.lp_id}:{self.period}:{self.entry_kind.value}"
        if self.entry_kind == EntryKind.REVERSAL and self.reverses_key:
            return f"{base}:{self.reverses_key}"
        return base


@dataclass(frozen=True)
class RunTelemetry:
    """Unit-economics and replayability metadata recorded per extraction run."""

    mode: str
    model_id: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    prompt_hash: str
    chunk_hashes: tuple[str, ...]
    retries: int = 0
    estimated_cost_usd: Decimal = Decimal("0.000000")
