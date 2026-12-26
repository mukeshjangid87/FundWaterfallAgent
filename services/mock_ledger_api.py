"""Mock eFront/Investran idempotent ledger service with fault injection & webhooks.

FDE Integration Testing:
- Supports Idempotency-Key replay (201 on first commit, 200 on duplicate).
- Supports X-Simulate-Failure: 502 (transient) or 400 (permanent schema error).
- Sends signed HMAC-SHA256 webhook callbacks on commit.
"""

import hashlib
import hmac
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from fastapi import FastAPI, Header, HTTPException, Response, status
from pydantic import BaseModel

app = FastAPI(title="Mock eFront/Investran Idempotent Ledger API", version="3.1.0")

logger = logging.getLogger("mock_ledger_api")
WEBHOOK_SECRET = os.getenv("LEDGER_WEBHOOK_SECRET", "dev-webhook-secret")
_ENTRIES: dict[str, dict[str, Any]] = {}


class LedgerEntryRequest(BaseModel):
    proposal_id: str
    fund_id: str
    lp_id: str
    period: str
    entry_kind: str
    amount: str
    citation_id: str
    reviewer_id: str
    webhook_url: Optional[str] = None


def _sign(body_bytes: bytes) -> str:
    return hmac.new(WEBHOOK_SECRET.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "mock-ledger-api"}


@app.post("/v1/ledger/entries")
# [FDE-3: Async Pipeline & FDE-4: Enterprise API Integration] Async FastAPI handler
# supports fault injection (502/400), idempotent replay (200 vs 201), and non-blocking
# HMAC-signed webhook callbacks without rolling back committed ledger state.
async def create_ledger_entry(
    payload: LedgerEntryRequest,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    x_simulate_failure: Optional[str] = Header(None, alias="X-Simulate-Failure"),
) -> dict[str, Any]:
    # Fault injection hooks for testing retries and DLQ routing.
    if x_simulate_failure == "502":
        raise HTTPException(status_code=502, detail="Simulated downstream 502 Bad Gateway")
    if x_simulate_failure == "400":
        raise HTTPException(status_code=400, detail="Simulated schema validation error")

    # Idempotent replay guard.
    if idempotency_key in _ENTRIES:
        response.status_code = status.HTTP_200_OK
        return {**_ENTRIES[idempotency_key], "replayed": True}

    record = {
        "idempotency_key": idempotency_key,
        **payload.model_dump(exclude={"webhook_url"}),
        "posted_at": datetime.now(timezone.utc).isoformat(),
        "replayed": False,
    }
    _ENTRIES[idempotency_key] = record
    response.status_code = status.HTTP_201_CREATED

    # Best-effort signed webhook callback; never rolls back a committed ledger write.
    if payload.webhook_url:
        try:
            raw = json.dumps({"event": "LEDGER_COMMITTED", "entry": record}).encode("utf-8")
            async with httpx.AsyncClient(timeout=3.0) as client:
                await client.post(
                    payload.webhook_url,
                    content=raw,
                    headers={
                        "Content-Type": "application/json",
                        "X-Webhook-Signature": _sign(raw),
                    },
                )
        except Exception as exc:
            logger.warning("Webhook delivery failed for %s: %s", idempotency_key, exc)

    return record


@app.get("/v1/ledger/entries")
def list_entries() -> list[dict[str, Any]]:
    return list(_ENTRIES.values())

