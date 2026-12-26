"""Public package exports for FundWaterfallAgent."""

from .audit import AuditStore
from .acl import AccessPrincipal, authorize_document_access, filter_authorized_docs
from .cache import VersionedLRUCache
from .streaming import StreamRecoveryBuffer
from .engine import WaterfallEngine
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
    WaterfallInput,
)
from .rag import (
    ClauseExtractorRAG,
    detect_prompt_injection,
    sha256_text,
    verify_citation_grounding,
)

__all__ = [
    "StreamRecoveryBuffer",
    "VersionedLRUCache",
    "filter_authorized_docs",
    "authorize_document_access",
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
    "PermanentAdapterError",
    "RunTelemetry",
    "TransientAdapterError",
    "WaterfallEngine",
    "WaterfallInput",
    "detect_prompt_injection",
    "sha256_text",
    "verify_citation_grounding",
]

