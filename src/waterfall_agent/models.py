from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum


class MCPBadge(str, Enum):
    GREEN_READ_ONLY = "GREEN_READ_ONLY"
    RED_WRITE_GATED = "RED_WRITE_GATED"


class HITLStatus(str, Enum):
    PENDING_HITL = "PENDING_HITL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class EntryKind(str, Enum):
    DISTRIBUTION = "DISTRIBUTION"
    CAPITAL_CALL = "CAPITAL_CALL"
    TRUE_UP = "TRUE_UP"


@dataclass(frozen=True)
class ClauseCitation:
    citation_id: str
    fund_id: str
    doc_type: str
    doc_ref: str
    section_ref: str
    extracted_rule: str
    confidence: Decimal
    lp_id: str | None = None
    page_num: int | None = None


@dataclass(frozen=True)
class LPCommitment:
    fund_id: str
    lp_id: str
    commitment_amount: Decimal
    fee_discount_bps: int = 0
    has_mfn: bool = False
    mfn_cap_bps: int = 0


@dataclass
class AllocationProposal:
    proposal_id: str
    fund_id: str
    lp_id: str
    period: str
    entry_kind: EntryKind
    amount: Decimal
    before_amount: Decimal
    after_amount: Decimal
    citation_id: str
    risk_flags: list[str] = field(default_factory=list)
    status: HITLStatus = HITLStatus.PENDING_HITL
    reviewer_id: str | None = None
