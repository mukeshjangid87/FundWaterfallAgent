"""FastAPI service wrapping FundWaterfallAgent with signed JWT auth, logging, and webhooks."""

import base64
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

from .audit import AuditStore
from .engine import (
    MissingOverrideProvenanceError,
    UngroundedCitationError,
    WaterfallEngine,
)
from .hitl import HITLQueue
from .ledger import LedgerWriter
from .mcp_tools import MCPTool
from .models import LPCommitment, MCPBadge, WaterfallInput
from .pipeline import compute_and_stage_proposal, run_extraction_pipeline
from .rag import ClauseExtractorRAG

logger = logging.getLogger("waterfall_api")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


@dataclass
class RuntimeState:
    jwt_secret: str
    jwt_issuer: str
    jwt_audience: str
    webhook_secret: str
    max_webhook_skew_seconds: int
    mfn_cap_bps: int
    db_path: str
    docs_dir: Path
    audit_store: AuditStore
    rag: ClauseExtractorRAG
    engine: WaterfallEngine
    queue: HITLQueue
    ledger: LedgerWriter
    red_post_tool: MCPTool
    _jwt_secret_explicit: bool = False
    _jwt_issuer_explicit: bool = False
    _jwt_audience_explicit: bool = False
    _webhook_secret_explicit: bool = False


def _resolve_docs_dir(explicit_docs_dir: str | Path | None = None) -> Path:
    if explicit_docs_dir is not None:
        return Path(explicit_docs_dir).expanduser().resolve()
    env_docs_dir = (os.getenv("WATERFALL_DOCS_DIR") or "").strip()
    if env_docs_dir:
        return Path(env_docs_dir).expanduser().resolve()
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        candidate = ancestor / "data" / "docs"
        if candidate.is_dir():
            return candidate
    cwd_candidate = Path.cwd() / "data" / "docs"
    if cwd_candidate.is_dir():
        return cwd_candidate.resolve()
    return here.parents[2] / "data" / "docs" if len(here.parents) > 2 else cwd_candidate


def _build_runtime_state(
    db_path: str | None = None,
    docs_dir: str | Path | None = None,
) -> RuntimeState:
    resolved_db = db_path or os.getenv("WATERFALL_DB_PATH", "db/waterfall_audit.db")
    store = AuditStore(resolved_db)
    extractor = ClauseExtractorRAG(chunk_size=900, overlap=150)
    wf_engine = WaterfallEngine()
    hitl_queue = HITLQueue(store)
    ledger_writer = LedgerWriter(store)
    red_tool = MCPTool(
        "post_ledger_entry", MCPBadge.RED_WRITE_GATED, ledger_writer.post_entry
    )
    return RuntimeState(
        jwt_secret=os.getenv("WATERFALL_JWT_SECRET", "dev-jwt-secret-change-in-prod"),
        jwt_issuer=os.getenv("WATERFALL_JWT_ISSUER", "waterfall-auth"),
        jwt_audience=os.getenv("WATERFALL_JWT_AUDIENCE", "waterfall-api"),
        webhook_secret=os.getenv("LEDGER_WEBHOOK_SECRET", "dev-webhook-secret"),
        max_webhook_skew_seconds=int(os.getenv("MAX_WEBHOOK_SKEW_SECONDS", "300")),
        mfn_cap_bps=int(os.getenv("WATERFALL_MFN_CAP_BPS", "50")),
        db_path=resolved_db,
        docs_dir=_resolve_docs_dir(docs_dir),
        audit_store=store,
        rag=extractor,
        engine=wf_engine,
        queue=hitl_queue,
        ledger=ledger_writer,
        red_post_tool=red_tool,
    )


_runtime_state: RuntimeState | None = None


def get_runtime_state() -> RuntimeState:
    global _runtime_state
    if _runtime_state is None:
        _runtime_state = _build_runtime_state()
    return _runtime_state


def configure_runtime(
    *,
    db_path: str | None = None,
    docs_dir: str | Path | None = None,
    jwt_secret: str | None = None,
    jwt_issuer: str | None = None,
    jwt_audience: str | None = None,
    webhook_secret: str | None = None,
    mfn_cap_bps: int | None = None,
    audit_store: AuditStore | None = None,
) -> RuntimeState:
    global _runtime_state
    prev = _runtime_state
    state = _build_runtime_state(db_path=db_path, docs_dir=docs_dir)
    if audit_store is not None:
        state.audit_store = audit_store
        state.queue = HITLQueue(audit_store)
        state.ledger = LedgerWriter(audit_store)
        state.red_post_tool = MCPTool(
            "post_ledger_entry", MCPBadge.RED_WRITE_GATED, state.ledger.post_entry
        )
    if jwt_secret is not None:
        state.jwt_secret = jwt_secret
        state._jwt_secret_explicit = True
    if jwt_issuer is not None:
        state.jwt_issuer = jwt_issuer
        state._jwt_issuer_explicit = True
    if jwt_audience is not None:
        state.jwt_audience = jwt_audience
        state._jwt_audience_explicit = True
    if webhook_secret is not None:
        state.webhook_secret = webhook_secret
        state._webhook_secret_explicit = True
    if mfn_cap_bps is not None:
        state.mfn_cap_bps = mfn_cap_bps
    _runtime_state = state
    if prev is not None and prev.audit_store is not state.audit_store:
        try:
            prev.audit_store.close()
        except (OSError, RuntimeError) as exc:
            logger.warning("Failed closing previous audit store: %s", exc)
    return state


def reset_runtime_state() -> None:
    global _runtime_state
    if _runtime_state is not None:
        try:
            _runtime_state.audit_store.close()
        except (OSError, RuntimeError) as exc:
            logger.warning("Failed closing runtime audit store: %s", exc)
    _runtime_state = None


def __getattr__(name: str) -> Any:
    state = get_runtime_state()
    mapping = {
        "JWT_SECRET": state.jwt_secret,
        "JWT_ISSUER": state.jwt_issuer,
        "JWT_AUDIENCE": state.jwt_audience,
        "WEBHOOK_SECRET": state.webhook_secret,
        "MAX_WEBHOOK_SKEW_SECONDS": state.max_webhook_skew_seconds,
        "MFN_CAP_BPS": state.mfn_cap_bps,
        "DB_PATH": state.db_path,
        "DOCS_DIR": state.docs_dir,
        "audit_store": state.audit_store,
        "rag": state.rag,
        "engine": state.engine,
        "queue": state.queue,
        "ledger": state.ledger,
        "red_post_tool": state.red_post_tool,
    }
    if name in mapping:
        return mapping[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


app = FastAPI(title="FundWaterfallAgent API", version="3.2.4")


def _log(event: str, **fields: object) -> None:
    logger.info(json.dumps({"event": event, **fields}, default=str))


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def verify_jwt_token(token: str, secret: str | None = None) -> dict[str, Any]:
    state = get_runtime_state()
    env_secret = os.getenv("WATERFALL_JWT_SECRET")
    env_issuer = os.getenv("WATERFALL_JWT_ISSUER")
    env_audience = os.getenv("WATERFALL_JWT_AUDIENCE")
    if secret is not None:
        effective_secret = secret
    elif state._jwt_secret_explicit:
        effective_secret = state.jwt_secret
    else:
        effective_secret = env_secret if env_secret is not None else state.jwt_secret

    effective_issuer = (
        state.jwt_issuer
        if state._jwt_issuer_explicit
        else (env_issuer if env_issuer is not None else state.jwt_issuer)
    )
    effective_audience = (
        state.jwt_audience
        if state._jwt_audience_explicit
        else (env_audience if env_audience is not None else state.jwt_audience)
    )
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
    signing_input = f"{header_b64}.{payload_b64}".encode()
    expected_sig = (
        base64.urlsafe_b64encode(
            hmac.new(
                effective_secret.encode("utf-8"), signing_input, hashlib.sha256
            ).digest()
        )
        .rstrip(b"=")
        .decode("utf-8")
    )
    if not hmac.compare_digest(expected_sig, sig_b64):
        raise HTTPException(status_code=401, detail="Invalid JWT signature")
    now = int(time.time())
    if "exp" not in payload:
        raise HTTPException(status_code=401, detail="JWT token expired")
    try:
        exp_ts = int(payload["exp"])
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid JWT exp claim") from exc
    if exp_ts <= now:
        raise HTTPException(status_code=401, detail="JWT token expired")
    if "nbf" in payload and payload["nbf"] is not None:
        try:
            nbf_ts = int(payload["nbf"])
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=401, detail="Invalid JWT nbf claim"
            ) from exc
        if nbf_ts > now:
            raise HTTPException(status_code=401, detail="JWT token not yet valid")
    if effective_issuer and payload.get("iss") != effective_issuer:
        raise HTTPException(status_code=401, detail="Invalid JWT issuer")
    if effective_audience and payload.get("aud") != effective_audience:
        raise HTTPException(status_code=401, detail="Invalid JWT audience")
    if not payload.get("sub") or not payload.get("role"):
        raise HTTPException(status_code=401, detail="JWT missing sub or role claim")
    return payload


def require_jwt(
    authorization: str | None = Header(None, alias="Authorization"),
) -> dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer JWT token")
    token = authorization[len("Bearer ") :].strip()
    return verify_jwt_token(token)


def _assert_role(claims: dict[str, Any], *allowed: str) -> None:
    if str(claims.get("role", "")).upper() not in allowed:
        raise HTTPException(
            status_code=403, detail="Role not permitted for this action"
        )


def _assert_scope(
    claims: dict[str, Any], fund_id: str, lp_id: str | None = None
) -> None:
    if str(claims.get("role", "")).upper() == "ADMIN":
        return
    allowed_funds = set(claims.get("funds", []))
    if claims.get("fund_id"):
        allowed_funds.add(claims["fund_id"])
    if fund_id not in allowed_funds:
        raise HTTPException(
            status_code=403, detail=f"Token not authorized for fund {fund_id}"
        )
    if lp_id is not None:
        allowed_lps = set(claims.get("lps", []))
        if claims.get("lp_id"):
            allowed_lps.add(claims["lp_id"])
        if lp_id not in allowed_lps:
            raise HTTPException(
                status_code=403, detail=f"Token not authorized for LP {lp_id}"
            )


@app.middleware("http")
async def add_request_logging(request: Request, call_next):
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
    catch_up_rate: str = "1.00"
    accrual_fraction: str = "0.25"
    base_mgmt_fee_rate: str = "0.0150"
    commitment_amount: str = "10000000.00"
    total_fund_commitment: str = "100000000.00"
    paid_in_capital: str | None = None
    closed_periods: list[str] = []
    allow_ungrounded_override: bool = False
    override_provenance: str | None = None
    structured_covenant_override: dict[str, Any] | None = None


class HITLDecisionRequest(BaseModel):
    decision: str
    reason: str = "Reviewed against source citation"


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "waterfall-api"}


def _ingest_docs_internal(
    state: RuntimeState,
    actor: str,
    mode: str | None = None,
) -> dict[str, int]:
    docs_dir = _resolve_docs_dir(state.docs_dir)
    if not docs_dir.is_dir():
        raise HTTPException(
            status_code=500, detail=f"Docs directory not found: {docs_dir}"
        )
    effective_mode = (
        (
            mode
            or os.getenv("WATERFALL_INGEST_MODE")
            or getattr(state.rag, "mode", "offline")
            or "offline"
        )
        .strip()
        .lower()
    )
    if effective_mode not in {"offline", "llm"}:
        effective_mode = "offline"
    pdfs, chunks = state.rag.ingest_directory(docs_dir)
    cits, telemetry = run_extraction_pipeline(state.rag, mode=effective_mode)
    _log(
        "docs_ingested",
        actor=actor,
        mode=effective_mode,
        model_id=telemetry.model_id,
        pdfs=pdfs,
        chunks=chunks,
        citations=len(cits),
    )
    return {"pdf_count": pdfs, "chunk_count": chunks, "citation_count": len(cits)}


@app.post("/v1/ingest")
def ingest_docs(claims: dict[str, Any] = Depends(require_jwt)) -> dict[str, int]:
    _assert_role(claims, "ANALYST", "CONTROLLER", "ADMIN")
    state = get_runtime_state()
    return _ingest_docs_internal(state, actor=str(claims["sub"]))


@app.post("/v1/proposals/compute")
def compute_proposal(
    req: ComputeRequest, claims: dict[str, Any] = Depends(require_jwt)
) -> dict:
    _assert_role(claims, "ANALYST", "CONTROLLER", "ADMIN")
    state = get_runtime_state()
    _assert_scope(claims, req.fund_id, req.lp_id)
    if not state.rag.chunks and not state.rag.citations:
        _ingest_docs_internal(state, actor=str(claims["sub"]))

    def _parse_decimal(raw_val: str, field_name: str) -> Decimal:
        try:
            return Decimal(raw_val)
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid decimal value for '{field_name}': {raw_val!r}",
            ) from exc

    inp = WaterfallInput(
        fund_id=req.fund_id,
        period=req.period,
        gross_proceeds=_parse_decimal(req.gross_proceeds, "gross_proceeds"),
        return_of_capital=_parse_decimal(req.return_of_capital, "return_of_capital"),
        hurdle_rate=_parse_decimal(req.hurdle_rate, "hurdle_rate"),
        carry_rate=_parse_decimal(req.carry_rate, "carry_rate"),
        catch_up_rate=_parse_decimal(req.catch_up_rate, "catch_up_rate"),
        accrual_fraction=_parse_decimal(req.accrual_fraction, "accrual_fraction"),
        base_mgmt_fee_rate=_parse_decimal(req.base_mgmt_fee_rate, "base_mgmt_fee_rate"),
        closed_periods=tuple(req.closed_periods),
    )
    paid_in = (
        _parse_decimal(req.paid_in_capital, "paid_in_capital")
        if req.paid_in_capital is not None
        else Decimal("0.00")
    )
    lp = LPCommitment(
        fund_id=req.fund_id,
        lp_id=req.lp_id,
        commitment_amount=_parse_decimal(req.commitment_amount, "commitment_amount"),
        total_fund_commitment=_parse_decimal(
            req.total_fund_commitment, "total_fund_commitment"
        ),
        paid_in_capital=paid_in,
        has_mfn=True,
        mfn_cap_bps=state.mfn_cap_bps,
    )
    if req.allow_ungrounded_override or req.structured_covenant_override:
        role = str(claims.get("role", "")).upper()
        if role not in {"CONTROLLER", "ADMIN"}:
            raise HTTPException(
                status_code=403,
                detail="Only CONTROLLER or ADMIN may use ungrounded or covenant overrides.",
            )
    try:
        prop = compute_and_stage_proposal(
            rag=state.rag,
            engine=state.engine,
            queue=state.queue,
            audit=state.audit_store,
            lp=lp,
            inp=inp,
            proposal_id=req.proposal_id,
            proposer_id=str(claims["sub"]),
            mfn_cap_bps=state.mfn_cap_bps,
            allow_ungrounded_override=req.allow_ungrounded_override,
            override_provenance=req.override_provenance,
            structured_covenant_override=req.structured_covenant_override,
        )
    except (UngroundedCitationError, MissingOverrideProvenanceError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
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
    state = get_runtime_state()
    role = str(claims.get("role", "")).upper()
    if role not in {"CONTROLLER", "ADMIN"}:
        raise HTTPException(
            status_code=403, detail="Only CONTROLLER or ADMIN may decide HITL proposals"
        )
    reviewer_id = str(claims["sub"])
    try:
        row = state.queue._get_row(proposal_id)
        _assert_scope(claims, row["fund_id"], row["lp_id"])
        if req.decision.upper() == "APPROVED":
            state.queue.approve(proposal_id, reviewer_id=reviewer_id, reason=req.reason)
        elif req.decision.upper() == "REJECTED":
            state.queue.reject(proposal_id, reviewer_id=reviewer_id, reason=req.reason)
        else:
            raise HTTPException(
                status_code=400, detail="decision must be APPROVED or REJECTED"
            )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "proposal_id": proposal_id,
        "status": state.queue.get_status(proposal_id).value,
    }


@app.post("/v1/webhooks/ledger")
async def ledger_webhook(
    request: Request,
    x_webhook_signature: str | None = Header(None, alias="X-Webhook-Signature"),
) -> dict[str, str]:
    state = get_runtime_state()
    env_webhook_secret = os.getenv("LEDGER_WEBHOOK_SECRET")
    webhook_secret = (
        state.webhook_secret
        if state._webhook_secret_explicit
        else (
            env_webhook_secret
            if env_webhook_secret is not None
            else state.webhook_secret
        )
    )
    raw = await request.body()
    expected = hmac.new(webhook_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    if not x_webhook_signature or not hmac.compare_digest(
        expected, x_webhook_signature
    ):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    ts_hdr = request.headers.get("X-Webhook-Timestamp")
    if ts_hdr is not None:
        try:
            ts = float(ts_hdr)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail="Invalid webhook timestamp"
            ) from exc
        if abs(time.time() - ts) > state.max_webhook_skew_seconds:
            raise HTTPException(
                status_code=401, detail="Webhook timestamp outside replay window"
            )
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail="Malformed JSON webhook payload"
        ) from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400, detail="Webhook payload must be a JSON object"
        )
    raw_entry = payload.get("entry", {})
    if not isinstance(raw_entry, dict):
        raise HTTPException(
            status_code=400, detail="Webhook entry must be a JSON object"
        )
    entry = raw_entry
    event_id = (
        request.headers.get("X-Webhook-Event-Id")
        or str(payload.get("event_id") or "")
        or hashlib.sha256(raw).hexdigest()
    )
    delivery_key = (
        request.headers.get("Idempotency-Key")
        or str(entry.get("idempotency_key") or "")
        or hashlib.sha256(
            f"{event_id}:{raw.decode('utf-8', errors='replace')}".encode()
        ).hexdigest()
    )
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with state.audit_store.atomic_write() as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO webhook_deliveries (idempotency_key, event_id, received_at)
            VALUES (?, ?, ?)
            """,
            (delivery_key, event_id, now_iso),
        )
        if cur.rowcount == 0:
            return {"status": "duplicate_ignored", "idempotency_key": delivery_key}
    state.audit_store.log_event(
        event_type="WEBHOOK_RECEIVED",
        proposal_id=entry.get("proposal_id"),
        fund_id=entry.get("fund_id"),
        lp_id=entry.get("lp_id"),
        payload={**payload, "delivery_key": delivery_key, "event_id": event_id},
    )
    return {"status": "acknowledged", "idempotency_key": delivery_key}


class ClosePeriodRequest(BaseModel):
    fund_id: str = "FUND-PE-IV"
    period: str
    reason: str = "Controller period close"


@app.post("/v1/funds/{fund_id}/periods/{period}/close")
def close_period(
    fund_id: str,
    period: str,
    req: ClosePeriodRequest | None = None,
    claims: dict[str, Any] = Depends(require_jwt),
) -> dict[str, str]:
    state = get_runtime_state()
    role = str(claims.get("role", "")).upper()
    if role not in {"CONTROLLER", "ADMIN"}:
        raise HTTPException(
            status_code=403, detail="Only CONTROLLER or ADMIN may close a period"
        )
    _assert_scope(claims, fund_id)
    actor = str(claims["sub"])
    reason = (req.reason if req and req.reason else "Controller period close").strip()
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    state.audit_store.ensure_fund(fund_id)
    with state.audit_store.atomic_write() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO closed_periods (fund_id, period, closed_by, reason, closed_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (fund_id, period, actor, reason, now_iso),
        )
    state.audit_store.log_event(
        event_type="PERIOD_CLOSED",
        fund_id=fund_id,
        actor_id=actor,
        payload={"period": period, "reason": reason},
    )
    return {
        "fund_id": fund_id,
        "period": period,
        "status": "CLOSED",
        "closed_by": actor,
    }


@app.get("/v1/audit/{proposal_id}")
def get_audit_trail(
    proposal_id: str, claims: dict[str, Any] = Depends(require_jwt)
) -> list[dict]:
    _assert_role(claims, "ANALYST", "CONTROLLER", "AUDITOR", "ADMIN")
    state = get_runtime_state()
    events = (
        state.audit_store.list_events_for_proposal(proposal_id)
        if hasattr(state.audit_store, "list_events_for_proposal")
        else [
            e
            for e in state.audit_store.list_events()
            if e.get("proposal_id") == proposal_id
        ]
    )
    if not events:
        role = str(claims.get("role", "")).upper()
        if role != "ADMIN":
            row = state.audit_store.conn.execute(
                "SELECT fund_id, lp_id FROM hitl_queue WHERE proposal_id = ?",
                (proposal_id,),
            ).fetchone()
            if row:
                _assert_scope(claims, row["fund_id"], row["lp_id"])
            else:
                ledger_row = state.audit_store.conn.execute(
                    "SELECT fund_id, lp_id FROM ledger_entries WHERE proposal_id = ? LIMIT 1",
                    (proposal_id,),
                ).fetchone()
                if ledger_row:
                    _assert_scope(claims, ledger_row["fund_id"], ledger_row["lp_id"])
                else:
                    allowed_funds = set(claims.get("funds", []))
                    if claims.get("fund_id"):
                        allowed_funds.add(claims["fund_id"])
                    if not allowed_funds:
                        raise HTTPException(
                            status_code=403,
                            detail="Token lacks fund scope for audit lookup",
                        )
        return []
    for ev in events:
        if ev.get("fund_id"):
            _assert_scope(claims, ev["fund_id"], ev.get("lp_id"))
    return events
