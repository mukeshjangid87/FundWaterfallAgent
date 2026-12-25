"""Domain contracts and enums for FundWaterfallAgent.

FDE Design Note:
- Explicit enums prevent stringly-typed MCP channel or HITL state bugs.
- Frozen dataclasses for chunks/citations/inputs protect lineage snapshots.
- AllocationProposal.idempotency_key encodes the business scope so retries are safe.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Optional


class MCPBadge(str, Enum):
    """Security classification for Model Context Protocol (MCP) tools."""

    GREEN_READ_ONLY = "GREEN_READ_ONLY"    # Ingestion, chunking, retrieval, citation extraction
    RED_WRITE_GATED = "RED_WRITE_GATED"    # Ledger writes; requires explicit HITL approval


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
    grounding_verified: bool = False        # Set by deterministic grounding verifier
    verification_notes: str = ""


@dataclass(frozen=True)
class LPCommitment:
    """Limited Partner economic terms including fee discount and MFN cap."""

    fund_id: str
    lp_id: str
    commitment_amount: Decimal
    fee_discount_bps: int = 0
    has_mfn: bool = False
    mfn_cap_bps: int = 50


@dataclass(frozen=True)
class WaterfallInput:
    """Fund-level quarterly waterfall inputs and closed-period immutability markers."""

    fund_id: str
    period: str
    gross_proceeds: Decimal
    return_of_capital: Decimal
    hurdle_rate: Decimal
    carry_rate: Decimal
    base_mgmt_fee_rate: Decimal
    closed_periods: tuple[str, ...] = ()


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
