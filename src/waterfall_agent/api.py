"""FastAPI service wrapping FundWaterfallAgent with signed JWT auth, logging, and webhooks.

FDE Infra Notes:
- HS256 JWT Authorization: Bearer <token> binds sub, role, fund_id/funds, and lp_id/lps.
- HTTP middleware attaches X-Request-ID and emits structured JSON access logs.
- HMAC-SHA256 verifies inbound webhook callbacks from the mock eFront/Investran ledger.
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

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

JWT_SECRET = os.getenv("WATERFALL_JWT_SECRET", "dev-jwt-secret-change-in-prod")
JWT_ISSUER = os.getenv("WATERFALL_JWT_ISSUER", "waterfall-auth")
JWT_AUDIENCE = os.getenv("WATERFALL_JWT_AUDIENCE", "waterfall-api")
WEBHOOK_SECRET = os.getenv("LEDGER_WEBHOOK_SECRET", "dev-webhook-secret")
DB_PATH = os.getenv("WATERFALL_DB_PATH", "db/waterfall_audit.db")

app = FastAPI(title="FundWaterfallAgent API", version="3.1.0")

audit_store = AuditStore(DB_PATH)
rag = ClauseExtractorRAG(chunk_size=900, overlap=150)
engine = WaterfallEngine()
queue = HITLQueue(audit_store)
ledger = LedgerWriter(audit_store)
red_post_tool = MCPTool("post_ledger_entry", MCPBadge.RED_WRITE_GATED, ledger.post_entry)


def _log(event: str, **fields: object) -> None:
    """Emit a single-line structured JSON log record."""
    logger.info(json.dumps({"event": event, **fields}, default=str))


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def verify_jwt_token(token: str, secret: str = JWT_SECRET) -> dict[str, Any]:
    """Verify a signed HS256 JWT without external dependencies and return claims."""
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="Malformed JWT token")
    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid JWT encoding") from exc

    if header.get("alg") != "HS256":
        raise HTTPException(status_code=401, detail="Unsupported JWT algorithm")

    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    expected_sig = base64.urlsafe_b64encode(
        hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    ).rstrip(b"=").decode("utf-8")
    if not hmac.compare_digest(expected_sig, sig_b64):
        raise HTTPException(status_code=401, detail="Invalid JWT signature")

    now = int(time.time())
    if "exp" not in payload or int(payload["exp"]) < now:
        raise HTTPException(status_code=401, detail="JWT token expired")
    if JWT_ISSUER and payload.get("iss") != JWT_ISSUER:
        raise HTTPException(status_code=401, detail="Invalid JWT issuer")
    if JWT_AUDIENCE and payload.get("aud") != JWT_AUDIENCE:
        raise HTTPException(status_code=401, detail="Invalid JWT audience")
    if not payload.get("sub") or not payload.get("role"):
        raise HTTPException(status_code=401, detail="JWT missing sub or role claim")
    return payload


def require_jwt(authorization: Optional[str] = Header(None, alias="Authorization")) -> dict[str, Any]:
    """Extract and cryptographically verify Authorization: Bearer <jwt>."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer JWT token")
    token = authorization[len("Bearer ") :].strip()
    return verify_jwt_token(token)


def _assert_scope(claims: dict[str, Any], fund_id: str, lp_id: Optional[str] = None) -> None:
    """Enforce fund_id and lp_id scopes bound inside the signed JWT."""
    role = str(claims.get("role", "")).upper()
    if role == "ADMIN":
        return
    allowed_funds = set(claims.get("funds", []))
    if claims.get("fund_id"):
        allowed_funds.add(claims["fund_id"])
    if allowed_funds and fund_id not in allowed_funds:
        raise HTTPException(status_code=403, detail=f"Token not authorized for fund {fund_id}")

    if lp_id is not None:
        allowed_lps = set(claims.get("lps", []))
        if claims.get("lp_id"):
            allowed_lps.add(claims["lp_id"])
        if allowed_lps and lp_id not in allowed_lps:
            raise HTTPException(status_code=403, detail=f"Token not authorized for LP {lp_id}")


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


class HITLDecisionRequest(BaseModel):
    decision: str  # APPROVED | REJECTED
    reason: str = "Reviewed against source citation"


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness/readiness endpoint for container orchestrators."""
    return {"status": "ok", "service": "waterfall-api"}


@app.post("/v1/ingest")
def ingest_docs(claims: dict[str, Any] = Depends(require_jwt)) -> dict[str, int]:
    """Green-channel endpoint: ingest PDFs, chunk pages, and extract citations."""
    docs_dir = Path(__file__).resolve().parents[2] / "data" / "docs"
    pdfs, chunks = rag.ingest_directory(docs_dir)
    cits = rag.extract_all()
    _log("docs_ingested", actor=claims["sub"], pdfs=pdfs, chunks=chunks, citations=len(cits))
    return {"pdf_count": pdfs, "chunk_count": chunks, "citation_count": len(cits)}


@app.post("/v1/proposals/compute")
def compute_proposal(req: ComputeRequest, claims: dict[str, Any] = Depends(require_jwt)) -> dict:
    """Compute a Decimal waterfall allocation and enqueue it in PENDING_HITL."""
    _assert_scope(claims, req.fund_id, req.lp_id)
    if not rag.citations:
        ingest_docs(claims)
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
        proposer_id=str(claims["sub"]),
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
    claims: dict[str, Any] = Depends(require_jwt),
) -> dict[str, str]:
    """Record a maker-checker approval or rejection with reviewer bound to JWT sub."""
    role = str(claims.get("role", "")).upper()
    if role not in {"CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only CONTROLLER or ADMIN may decide HITL proposals")
    reviewer_id = str(claims["sub"])
    try:
        if req.decision.upper() == "APPROVED":
            queue.approve(proposal_id, reviewer_id=reviewer_id, reason=req.reason)
        elif req.decision.upper() == "REJECTED":
            queue.reject(proposal_id, reviewer_id=reviewer_id, reason=req.reason)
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
def get_audit_trail(proposal_id: str, claims: dict[str, Any] = Depends(require_jwt)) -> list[dict]:
    """Return all append-only audit events for a given proposal_id."""
    events = audit_store.list_events()
    return [e for e in events if e.get("proposal_id") == proposal_id]
