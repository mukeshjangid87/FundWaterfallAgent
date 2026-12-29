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

## Roles and token claims

Tokens are HS256, signed with `WATERFALL_JWT_SECRET`. Claims: `sub`, `role`, `exp`, `iss` (`waterfall-auth`), `aud` (`waterfall-api`), `fund_id`, `lp_id`.

- Ingest and compute: `ANALYST`, `CONTROLLER`, `ADMIN`
- Approve or reject: `CONTROLLER`, `ADMIN`, and not the proposer
- Non-admins need matching fund and LP claims to compute, approve, or read audit events (including fail-closed scope checks on empty/unknown proposal trails)
- Cold-start auto-ingest on `/v1/proposals/compute` uses an internal mode-aware helper (never re-invoking the `Depends` route) and respects `WATERFALL_INGEST_MODE`
- Malformed decimal strings on `ComputeRequest` return HTTP `422`; explicit `configure_runtime(webhook_secret=...)` takes precedence over `LEDGER_WEBHOOK_SECRET`

## Walkthrough

Start the server with `WATERFALL_JWT_SECRET` set. In the client terminal, set the same value, then create two tokens:

```bash
token() { python3 - "$1" "$2" <<'EOF'
import base64, hashlib, hmac, json, os, sys, time
b = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=").decode()
c = {"sub": sys.argv[1], "role": sys.argv[2], "exp": int(time.time()) + 3600,
     "iss": "waterfall-auth", "aud": "waterfall-api",
     "fund_id": "FUND-PE-IV", "lp_id": "LP-001"}
m = b(b'{"alg":"HS256"}') + "." + b(json.dumps(c).encode())
print(m + "." + b(hmac.new(os.environ["WATERFALL_JWT_SECRET"].encode(), m.encode(), hashlib.sha256).digest()))
EOF
}
ANALYST=$(token alice ANALYST)
CONTROLLER=$(token bob CONTROLLER)

curl -s -X POST http://localhost:8000/v1/ingest -H "Authorization: Bearer $ANALYST"
curl -s -X POST http://localhost:8000/v1/proposals/compute \
  -H "Authorization: Bearer $ANALYST" -H "Content-Type: application/json" \
  -d '{"proposal_id": "PROP-001", "period": "2026-Q2"}'
curl -s -X POST http://localhost:8000/v1/hitl/PROP-001/decision \
  -H "Authorization: Bearer $CONTROLLER" -H "Content-Type: application/json" \
  -d '{"decision": "APPROVED", "reason": "Verified citation"}'
curl -s http://localhost:8000/v1/audit/PROP-001 -H "Authorization: Bearer $ANALYST"
```
