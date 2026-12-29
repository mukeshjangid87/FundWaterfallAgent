"""Public package exports for FundWaterfallAgent."""

from .acl import AccessPrincipal, authorize_document_access, filter_authorized_docs
from .audit import AuditStore
from .cache import VersionedLRUCache
from .engine import (
    MissingOverrideProvenanceError,
    UngroundedCitationError,
    WaterfallEngine,
)
from .hitl import HITLQueue
from .ledger import LedgerWriter, PermanentAdapterError, TransientAdapterError
from .mcp_tools import MCPTool
from .models import (
    AllocationProposal,
    ClauseCitation,
    DocumentChunk,
    EntryKind,
    HITLStatus,
    LPCommitment,
    MCPBadge,
    RunTelemetry,
    WaterfallBreakdown,
    WaterfallInput,
)
from .pipeline import (
    compute_and_stage_proposal,
    parse_and_verify_citations,
    run_extraction_pipeline,
)
from .rag import (
    ClauseExtractorRAG,
    detect_prompt_injection,
    sha256_text,
    verify_citation_grounding,
)
from .streaming import StreamRecoveryBuffer

__all__ = [
    "AccessPrincipal",
    "AllocationProposal",
    "AuditStore",
    "ClauseCitation",
    "ClauseExtractorRAG",
    "DocumentChunk",
    "EntryKind",
    "HITLQueue",
    "HITLStatus",
    "LPCommitment",
    "LedgerWriter",
    "MCPBadge",
    "MCPTool",
    "MissingOverrideProvenanceError",
    "PermanentAdapterError",
    "RunTelemetry",
    "StreamRecoveryBuffer",
    "TransientAdapterError",
    "UngroundedCitationError",
    "VersionedLRUCache",
    "WaterfallBreakdown",
    "WaterfallEngine",
    "WaterfallInput",
    "authorize_document_access",
    "compute_and_stage_proposal",
    "detect_prompt_injection",
    "filter_authorized_docs",
    "parse_and_verify_citations",
    "run_extraction_pipeline",
    "sha256_text",
    "verify_citation_grounding",
]
