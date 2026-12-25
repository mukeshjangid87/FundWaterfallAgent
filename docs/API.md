# FastAPI Reference — FundWaterfallAgent v3.0.0

## Endpoints (`src/waterfall_agent/api.py`)

| Method | Path | Auth | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/healthz` | None | Liveness/readiness probe |
| `POST` | `/v1/ingest` | `X-API-Key` | Green-channel PDF ingestion & citation extraction |
| `POST` | `/v1/proposals/compute` | `X-API-Key` | Compute Decimal waterfall & enqueue in `PENDING_HITL` |
| `POST` | `/v1/hitl/{proposal_id}/decision` | `X-API-Key` | Record `APPROVED` / `REJECTED` decision with SoD check |
| `POST` | `/v1/webhooks/ledger` | HMAC-SHA256 | Receive fail-closed signed commit callbacks from ledger |
| `GET` | `/v1/audit/{proposal_id}` | `X-API-Key` | Retrieve append-only audit trail for a proposal |

## End-to-End Walkthrough (`curl`)

```bash
export API_KEY=dev-api-key
curl -s -X POST http://localhost:8000/v1/ingest -H "X-API-Key: $API_KEY"
curl -s -X POST http://localhost:8000/v1/proposals/compute \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"proposal_id": "PROP-001", "period": "2026-Q2"}'
curl -s -X POST http://localhost:8000/v1/hitl/PROP-001/decision \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"decision": "APPROVED", "reviewer_id": "CTRL-01", "reason": "Verified citation"}'
curl -s http://localhost:8000/v1/audit/PROP-001 -H "X-API-Key: $API_KEY"
```
