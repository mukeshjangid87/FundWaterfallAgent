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

    GREEN_READ_ONLY = "GREEN_READ_ONLY"     # Ingestion, chunking, retrieval, citation extraction; no ledger mutations.
    RED_WRITE_GATED = "RED_WRITE_GATED"     # Ledger writes; strictly requires explicit HITL approval before execution.


class HITLStatus(str, Enum):
    """Maker-checker workflow states for allocation proposals."""

    PENDING_HITL = "PENDING_HITL"           # Staged and awaiting human reviewer sign-off before ledger commit.
    APPROVED = "APPROVED"                   # Signed off by a human reviewer (distinct from proposer); eligible to post.
    REJECTED = "REJECTED"                   # Declined by a human reviewer; blocked from posting to the ledger.


class EntryKind(str, Enum):
    """Accounting entry classifications; REVERSAL preserves append-only history."""

    DISTRIBUTION = "DISTRIBUTION"           # Outflow: Proceeds, return of capital, or profit paid out to LPs.
    CAPITAL_CALL = "CAPITAL_CALL"           # Inflow: LP capital drawn into the fund, reducing remaining commitment.
    TRUE_UP = "TRUE_UP"                     # Adjustment: Catch-up posting for a closed period without mutating prior entries.
    REVERSAL = "REVERSAL"                   # Offset: Append-only compensating entry linked via reverses_key to cancel a posting.


@dataclass(frozen=True)
class DocumentChunk:
    """Immutable text slice from a PDF page with cryptographic lineage hash."""

    doc_ref: str                            # File or document reference where the chunk was extracted (e.g., SL_LP001.pdf).
    page_num: int                           # 1-based page number within the source PDF.
    chunk_index: int                        # Zero-based sequential index of this slice within the document or page.
    text: str                               # Extracted text content of the chunk used for retrieval and grounding checks.
    chunk_hash: str                         # Cryptographic digest (e.g., SHA-256) of the chunk for provenance and deduplication.


@dataclass(frozen=True)
class ClauseCitation:
    """Grounded covenant or financial rule extracted from a source document."""

    citation_id: str                        # Unique identifier linking the extracted clause to HITL proposals and audit records.
    fund_id: str                            # Identifier for the fund this rule belongs to (e.g., FUND-PE-IV).
    lp_id: Optional[str]                    # Optional investor ID for LP-specific clauses (e.g., LP-001), or None if fund-wide.
    doc_type: str                           # Category of source document (e.g., LPA, SIDE_LETTER, MFN, QUARTERLY_FIN).
    doc_ref: str                            # File or document reference where the clause came from (e.g., SL_LP001.pdf).
    section_ref: str                        # Clause, article, schedule, or section label within the document.
    extracted_rule: str                     # Normalized rule text or numeric terms pulled from the source.
    confidence: Decimal                     # Extractor certainty score as a Decimal (telemetry only, not proof of accuracy).
    page_num: Optional[int] = None          # Optional 1-based source page number used for provenance and page-match checks.
    chunk_hash: Optional[str] = None        # Optional content digest of the retrieved chunk for exact provenance and deduplication.
    grounding_verified: bool = False        # Set by deterministic grounding verifier indicating whether provenance checks passed.
    verification_notes: str = ""            # Diagnostic pass/fail reason or mismatch codes recorded by the grounding verifier.


@dataclass(frozen=True)
class LPCommitment:
    """Limited Partner economic terms including fee discount and MFN cap."""

    fund_id: str                            # Identifier for the fund this commitment belongs to (e.g., FUND-PE-IV).
    lp_id: str                              # Unique identifier for the Limited Partner (e.g., LP-001).
    commitment_amount: Decimal              # Total capital committed by the LP as an exact Decimal.
    fee_discount_bps: int = 0               # Base management fee discount in basis points (100 bps = 1%).
    has_mfn: bool = False                   # Whether the LP holds a Most Favored Nation (MFN) election clause.
    mfn_cap_bps: int = 50                   # Hard upper cap (in bps) on any MFN-matched discount to prevent over-application.


@dataclass(frozen=True)
class WaterfallInput:
    """Fund-level quarterly waterfall inputs and closed-period immutability markers."""

    fund_id: str                            # Identifier for the fund being calculated (e.g., FUND-PE-IV).
    period: str                             # Target accounting period label (e.g., 2026-Q2).
    gross_proceeds: Decimal                 # Total gross proceeds available for distribution in the period.
    return_of_capital: Decimal              # Portion of proceeds allocated to returning LP contributed capital first.
    hurdle_rate: Decimal                    # Preferred return rate (as a Decimal) before GP carry applies.
    carry_rate: Decimal                     # General Partner carried interest share (as a Decimal) above the hurdle.
    base_mgmt_fee_rate: Decimal             # Standard fund-level management fee rate before LP-specific discounts.
    closed_periods: tuple[str, ...] = ()    # Immutable tuple of closed period labels; forces TRUE_UP instead of mutation.


@dataclass
class AllocationProposal:
    """Mutable workflow record moving from PENDING_HITL -> APPROVED/REJECTED -> LEDGER."""

    proposal_id: str                        # Unique identifier for this staged allocation proposal.
    fund_id: str                            # Identifier for the fund this allocation belongs to (e.g., FUND-PE-IV).
    lp_id: str                              # Target Limited Partner identifier (e.g., LP-001).
    period: str                             # Accounting period for the entry (e.g., 2026-Q2).
    entry_kind: EntryKind                   # Accounting intent (DISTRIBUTION, CAPITAL_CALL, TRUE_UP, or REVERSAL).
    amount: Decimal                         # Exact Decimal monetary amount to be posted to the ledger.
    citation_id: str                        # Foreign-key link to the grounded ClauseCitation justifying this proposal.
    proposer_id: str = "AGENT-WF-01"        # Actor/agent ID that staged the proposal (used for maker-checker checks).
    reviewer_id: Optional[str] = None       # Human reviewer ID who approved/rejected; must differ from proposer_id.
    risk_flags: list[str] = field(default_factory=list)  # Control/audit flags (e.g., MFN_OVERRIDE_APPLIED, CLOSED_PERIOD_TRUE_UP).
    status: HITLStatus = HITLStatus.PENDING_HITL         # Current maker-checker workflow state.
    decision_reason: Optional[str] = None   # Reviewer's justification recorded on approval or rejection.
    reverses_key: Optional[str] = None      # Original idempotency_key being offset when entry_kind is REVERSAL.
    reversal_reason: Optional[str] = None   # Explanation for why the prior ledger entry is being reversed.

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

    mode: str                               # Execution mode (e.g., deterministic/mock vs. live LLM).
    model_id: str                           # Model identifier used for the extraction run.
    input_tokens: int                       # Prompt/context token count consumed (for cost tracking).
    output_tokens: int                      # Completion token count generated (for cost tracking).
    latency_ms: int                         # End-to-end execution latency in milliseconds.
    prompt_hash: str                        # Digest of the prompt template/input for reproducibility.
    chunk_hashes: tuple[str, ...]           # Tuple of DocumentChunk hashes retrieved during this run.
    retries: int = 0                        # Number of transient retries attempted during execution.

