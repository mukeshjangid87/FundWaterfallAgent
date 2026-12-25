"""FastAPI service wrapping FundWaterfallAgent with auth, logging, and webhooks.

FDE Infra Notes:
- X-API-Key header protects ingestion, compute, HITL decision, and audit endpoints.
- HTTP middleware attaches X-Request-ID and emits structured JSON access logs.
- HMAC-SHA256 verifies inbound webhook callbacks from the mock eFront/Investran ledger.
"""

import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

from .audit import AuditStore
from .engine import WaterfallEngine
from .hitl import HITLQueue
from .ledger import LedgerWriter
from .mcp_tools import MCPTool
from .models import LPCommitment, MCPBadge, WaterfallInput
from .rag import ClauseExtractorRAG

logger = logging.getLogger("waterfall_api")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

API_KEY = os.getenv("WATERFALL_API_KEY", "dev-api-key")
WEBHOOK_SECRET = os.getenv("LEDGER_WEBHOOK_SECRET", "dev-webhook-secret")
DB_PATH = os.getenv("WATERFALL_DB_PATH", "db/waterfall_audit.db")

app = FastAPI(title="FundWaterfallAgent API", version="3.0.0")

audit_store = AuditStore(DB_PATH)
rag = ClauseExtractorRAG(chunk_size=900, overlap=150)
engine = WaterfallEngine()
queue = HITLQueue(audit_store)
ledger = LedgerWriter(audit_store)
red_post_tool = MCPTool("post_ledger_entry", MCPBadge.RED_WRITE_GATED, ledger.post_entry)


def _log(event: str, **fields: object) -> None:
    """Emit a single-line structured JSON log record."""
    logger.info(json.dumps({"event": event, **fields}, default=str))


def require_api_key(x_api_key: str = Header(..., alias="X-API-Key")) -> str:
    """Enforce static/env API-key auth on protected routes (swap for OIDC/JWT in GA)."""
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid X-API-Key")
    return x_api_key


@app.middleware("http")
    # [FDE-10: Latency Regression] Emits per-request correlation IDs and latency_ms
# to detect p95/p99 regressions across ingestion, compute, and HITL routes.
async def add_request_logging(request: Request, call_next):
    """Correlate every HTTP request with X-Request-ID and latency_ms."""
    req_id = str(uuid.uuid4())
    t0 = time.perf_counter()
    response = await call_next(request)
    latency_ms = int((time.perf_counter() - t0) * 1000)
    response.headers["X-Request-ID"] = req_id
    _log(
        "http_request",
        request_id=req_id,
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        latency_ms=latency_ms,
    )
    return response


class ComputeRequest(BaseModel):
    proposal_id: str
    fund_id: str = "FUND-PE-IV"
    lp_id: str = "LP-001"
    period: str = "2026-Q2"
    gross_proceeds: str = "2000000.00"
    return_of_capital: str = "1000000.00"
    hurdle_rate: str = "0.08"
    carry_rate: str = "0.20"
    base_mgmt_fee_rate: str = "0.0150"
    commitment_amount: str = "10000000.00"
    closed_periods: list[str] = ["2026-Q1", "2026-Q2"]
    proposer_id: str = "AGENT-WF-01"


class HITLDecisionRequest(BaseModel):
    decision: str  # APPROVED | REJECTED
    reviewer_id: str
    reason: str = "Reviewed against source citation"


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness/readiness endpoint for container orchestrators."""
    return {"status": "ok", "service": "waterfall-api"}


@app.post("/v1/ingest")
def ingest_docs(_key: str = Depends(require_api_key)) -> dict[str, int]:
    """Green-channel endpoint: ingest PDFs, chunk pages, and extract citations."""
    docs_dir = Path(__file__).resolve().parents[2] / "data" / "docs"
    pdfs, chunks = rag.ingest_directory(docs_dir)
    cits = rag.extract_all()
    _log("docs_ingested", pdfs=pdfs, chunks=chunks, citations=len(cits))
    return {"pdf_count": pdfs, "chunk_count": chunks, "citation_count": len(cits)}


@app.post("/v1/proposals/compute")
def compute_proposal(req: ComputeRequest, _key: str = Depends(require_api_key)) -> dict:
    """Compute a Decimal waterfall allocation and enqueue it in PENDING_HITL."""
    if not rag.citations:
        ingest_docs(_key)
    sl_cit = rag.get_citation("CIT-SL-001")
    mfn_cit = rag.get_citation("CIT-MFN-001")
    lp_bps = rag.extract_fee_discount_bps(sl_cit)
    peer_bps = rag.extract_fee_discount_bps(mfn_cit)
    _, eff_bps = rag.detect_mfn_conflict(lp_bps, peer_bps, mfn_cap_bps=50)

    inp = WaterfallInput(
        fund_id=req.fund_id,
        period=req.period,
        gross_proceeds=Decimal(req.gross_proceeds),
        return_of_capital=Decimal(req.return_of_capital),
        hurdle_rate=Decimal(req.hurdle_rate),
        carry_rate=Decimal(req.carry_rate),
        base_mgmt_fee_rate=Decimal(req.base_mgmt_fee_rate),
        closed_periods=tuple(req.closed_periods),
    )
    lp = LPCommitment(
        fund_id=req.fund_id,
        lp_id=req.lp_id,
        commitment_amount=Decimal(req.commitment_amount),
        fee_discount_bps=lp_bps,
        has_mfn=True,
        mfn_cap_bps=50,
    )
    prop = engine.compute_lp_allocation(
        lp=lp,
        inp=inp,
        citation_id=mfn_cit.citation_id,
        proposal_id=req.proposal_id,
        effective_discount_bps=eff_bps,
        grounding_verified=mfn_cit.grounding_verified,
        proposer_id=req.proposer_id,
    )
    queue.enqueue(prop)
    return {
        "proposal_id": prop.proposal_id,
        "amount": str(prop.amount),
        "entry_kind": prop.entry_kind.value,
        "risk_flags": prop.risk_flags,
        "status": prop.status.value,
        "idempotency_key": prop.idempotency_key,
    }


@app.post("/v1/hitl/{proposal_id}/decision")
def hitl_decision(
    proposal_id: str,
    req: HITLDecisionRequest,
    _key: str = Depends(require_api_key),
) -> dict[str, str]:
    """Record a maker-checker approval or rejection with SoD enforcement."""
    try:
        if req.decision.upper() == "APPROVED":
            queue.approve(proposal_id, reviewer_id=req.reviewer_id, reason=req.reason)
        elif req.decision.upper() == "REJECTED":
            queue.reject(proposal_id, reviewer_id=req.reviewer_id, reason=req.reason)
        else:
            raise HTTPException(status_code=400, detail="decision must be APPROVED or REJECTED")
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"proposal_id": proposal_id, "status": queue.get_status(proposal_id).value}


@app.post("/v1/webhooks/ledger")
async def ledger_webhook(
    request: Request,
    x_webhook_signature: Optional[str] = Header(None, alias="X-Webhook-Signature"),
) -> dict[str, str]:
    """Receive HMAC-SHA256 signed commit callbacks from the downstream ledger."""
    raw = await request.body()
    expected = hmac.new(WEBHOOK_SECRET.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    if not x_webhook_signature or not hmac.compare_digest(expected, x_webhook_signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    payload = json.loads(raw.decode("utf-8"))
    entry = payload.get("entry", {})
    audit_store.log_event(
        event_type="WEBHOOK_RECEIVED",
        proposal_id=entry.get("proposal_id"),
        payload=payload,
    )
    return {"status": "acknowledged"}


@app.get("/v1/audit/{proposal_id}")
def get_audit_trail(proposal_id: str, _key: str = Depends(require_api_key)) -> list[dict]:
    """Return all append-only audit events for a given proposal_id."""
    events = audit_store.list_events()
    return [e for e in events if e.get("proposal_id") == proposal_id]
