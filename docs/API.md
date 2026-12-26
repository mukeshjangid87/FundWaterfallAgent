# FastAPI Reference — FundWaterfallAgent

## Endpoints (`src/waterfall_agent/api.py`)

| Method | Path | Auth | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/healthz` | None | Liveness/readiness probe |
| `POST` | `/v1/ingest` | `Bearer JWT` | Green-channel PDF ingestion & citation extraction |
| `POST` | `/v1/proposals/compute` | `Bearer JWT` | Compute Decimal waterfall & enqueue in `PENDING_HITL` |
| `POST` | `/v1/hitl/{proposal_id}/decision` | `Bearer JWT` | Record `APPROVED` / `REJECTED` decision with SoD check |
| `POST` | `/v1/webhooks/ledger` | HMAC-SHA256 | Receive fail-closed signed commit callbacks from ledger |
| `GET` | `/v1/audit/{proposal_id}` | `Bearer JWT` | Retrieve append-only audit trail for a proposal |

## End-to-End Walkthrough (`curl`)

```bash
export JWT_TOKEN="<signed-hs256-jwt>"
curl -s -X POST http://localhost:8000/v1/ingest -H "Authorization: Bearer $JWT_TOKEN"
curl -s -X POST http://localhost:8000/v1/proposals/compute \
  -H "Authorization: Bearer $JWT_TOKEN" -H "Content-Type: application/json" \
  -d '{"proposal_id": "PROP-001", "period": "2026-Q2"}'
curl -s -X POST http://localhost:8000/v1/hitl/PROP-001/decision \
  -H "Authorization: Bearer $JWT_TOKEN" -H "Content-Type: application/json" \
  -d '{"decision": "APPROVED", "reason": "Verified citation"}'
curl -s http://localhost:8000/v1/audit/PROP-001 -H "Authorization: Bearer $JWT_TOKEN"
```


