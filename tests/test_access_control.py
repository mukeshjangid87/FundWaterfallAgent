import base64
import hashlib
import hmac
import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from waterfall_agent.api import app

SECRET = "test-secret-" + "x" * 32
client = TestClient(app)


@pytest.fixture(autouse=True)
def _jwt_secret(monkeypatch):
    monkeypatch.setenv("WATERFALL_JWT_SECRET", SECRET)


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _auth(role, **scope):
    claims = {
        "sub": f"user-{uuid.uuid4().hex[:8]}",
        "role": role,
        "iss": "waterfall-auth",
        "aud": "waterfall-api",
        "exp": int(time.time()) + 600,
        **scope,
    }
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    signing_input = f"{header}.{_b64(json.dumps(claims).encode())}"
    signature = _b64(hmac.new(SECRET.encode(), signing_input.encode(), hashlib.sha256).digest())
    return {"Authorization": f"Bearer {signing_input}.{signature}"}


def _propose(headers):
    body = {"proposal_id": f"P-{uuid.uuid4().hex[:8]}", "period": f"T-{uuid.uuid4().hex[:8]}"}
    res = client.post("/v1/proposals/compute", json=body, headers=headers)
    return body["proposal_id"], res


def test_viewer_cannot_propose():
    _, res = _propose(_auth("VIEWER", fund_id="FUND-PE-IV", lp_id="LP-001"))
    assert res.status_code == 403


def test_controller_of_another_fund_cannot_approve():
    pid, res = _propose(_auth("ANALYST", fund_id="FUND-PE-IV", lp_id="LP-001"))
    assert res.status_code == 200

    res = client.post(
        f"/v1/hitl/{pid}/decision",
        json={"decision": "APPROVED"},
        headers=_auth("CONTROLLER", fund_id="OTHER-FUND", lp_id="LP-999"),
    )
    assert res.status_code == 403
