import base64
import hashlib
import hmac
import json
import sqlite3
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
    signature = _b64(
        hmac.new(SECRET.encode(), signing_input.encode(), hashlib.sha256).digest()
    )
    return {"Authorization": f"Bearer {signing_input}.{signature}"}


def _propose(headers):
    body = {
        "proposal_id": f"P-{uuid.uuid4().hex[:8]}",
        "period": f"T-{uuid.uuid4().hex[:8]}",
    }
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


def test_jwt_exp_exact_boundary_and_nbf_enforced():
    now = int(time.time())
    exp_now_claims = {
        "sub": "user-exp",
        "role": "ANALYST",
        "iss": "waterfall-auth",
        "aud": "waterfall-api",
        "exp": now,
        "fund_id": "FUND-PE-IV",
        "lp_id": "LP-001",
    }
    h = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    p = _b64(json.dumps(exp_now_claims).encode())
    s = _b64(hmac.new(SECRET.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest())
    res = client.get(
        "/v1/audit/PROP-001", headers={"Authorization": f"Bearer {h}.{p}.{s}"}
    )
    assert res.status_code == 401

    nbf_future_claims = {**exp_now_claims, "exp": now + 600, "nbf": now + 120}
    p2 = _b64(json.dumps(nbf_future_claims).encode())
    s2 = _b64(hmac.new(SECRET.encode(), f"{h}.{p2}".encode(), hashlib.sha256).digest())
    res2 = client.get(
        "/v1/audit/PROP-001", headers={"Authorization": f"Bearer {h}.{p2}.{s2}"}
    )
    assert res2.status_code == 401


def test_audit_empty_unknown_proposal_requires_scope():
    res = client.get(
        "/v1/audit/UNKNOWN-PROP-999",
        headers=_auth("ANALYST"),
    )
    assert res.status_code == 403


def test_closed_periods_db_error_propagates():
    from decimal import Decimal

    from waterfall_agent import AuditStore, ClauseCitation, WaterfallInput
    from waterfall_agent.pipeline import resolve_authoritative_waterfall_terms
    from waterfall_agent.rag import ClauseExtractorRAG

    audit = AuditStore(":memory:")
    rag = ClauseExtractorRAG()
    rag.citations["CIT-LPA-01"] = ClauseCitation(
        citation_id="CIT-LPA-01",
        fund_id="FUND-PE-IV",
        lp_id=None,
        doc_type="LPA",
        doc_ref="LPA.pdf",
        section_ref="Art. 5",
        extracted_rule="8% preferred hurdle; 20% carry",
        confidence=Decimal("0.99"),
        grounding_verified=True,
    )
    audit.conn.execute("DROP TABLE closed_periods")
    inp = WaterfallInput(
        fund_id="FUND-PE-IV",
        period="2026-Q2",
        gross_proceeds=Decimal("1000.00"),
        return_of_capital=Decimal("0.00"),
        hurdle_rate=Decimal("0.08"),
        carry_rate=Decimal("0.20"),
        base_mgmt_fee_rate=Decimal("0.015"),
    )
    import pytest

    with pytest.raises(sqlite3.OperationalError):
        resolve_authoritative_waterfall_terms(rag=rag, audit=audit, inp=inp)


def test_compute_request_invalid_decimal_returns_422():
    res = client.post(
        "/v1/proposals/compute",
        json={
            "proposal_id": f"P-BADDEC-{uuid.uuid4().hex[:6]}",
            "gross_proceeds": "not-a-decimal",
        },
        headers=_auth("ANALYST", fund_id="FUND-PE-IV", lp_id="LP-001"),
    )
    assert res.status_code == 422
    assert "gross_proceeds" in res.json()["detail"]


def test_configure_runtime_webhook_secret_precedence(monkeypatch):
    from waterfall_agent.api import configure_runtime, reset_runtime_state

    monkeypatch.setenv("LEDGER_WEBHOOK_SECRET", "env-secret-should-not-win")
    configure_runtime(webhook_secret="runtime-explicit-secret", db_path=":memory:")
    body = json.dumps(
        {
            "event": "LEDGER_COMMITTED",
            "entry": {
                "proposal_id": "P-WH-1",
                "fund_id": "FUND-PE-IV",
                "lp_id": "LP-001",
                "idempotency_key": "k-wh-1",
            },
        }
    ).encode("utf-8")
    good_sig = hmac.new(b"runtime-explicit-secret", body, hashlib.sha256).hexdigest()
    bad_sig = hmac.new(b"env-secret-should-not-win", body, hashlib.sha256).hexdigest()
    try:
        assert (
            client.post(
                "/v1/webhooks/ledger",
                content=body,
                headers={"X-Webhook-Signature": bad_sig},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/v1/webhooks/ledger",
                content=body,
                headers={"X-Webhook-Signature": good_sig},
            ).status_code
            == 200
        )
    finally:
        reset_runtime_state()


def test_strict_grounding_direct_import():
    import importlib

    mod = importlib.import_module("waterfall_agent.strict_grounding")
    assert mod._pct_to_bps_set("0.25% discount") == {
        __import__("decimal").Decimal("25.00")
    }


def test_webhook_non_dict_payload_returns_400():
    from waterfall_agent.api import configure_runtime, reset_runtime_state

    secret = "wh-non-dict-secret"
    configure_runtime(webhook_secret=secret, db_path=":memory:")
    body = b"[]"
    sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    try:
        res = client.post(
            "/v1/webhooks/ledger",
            content=body,
            headers={"Content-Type": "application/json", "X-Webhook-Signature": sig},
        )
        assert res.status_code == 400
    finally:
        reset_runtime_state()


def test_webhook_replay_deduplication():
    from waterfall_agent.api import (
        configure_runtime,
        get_runtime_state,
        reset_runtime_state,
    )

    secret = "wh-dedup-secret"
    configure_runtime(webhook_secret=secret, db_path=":memory:")
    payload = {
        "event": "LEDGER_COMMITTED",
        "event_id": "EVT-1",
        "entry": {
            "proposal_id": "P-DEDUP-1",
            "fund_id": "FUND-PE-IV",
            "lp_id": "LP-001",
            "idempotency_key": "FUND-PE-IV:LP-001:2026-Q2:DISTRIBUTION",
        },
    }
    body = json.dumps(payload).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-Webhook-Signature": sig,
        "Idempotency-Key": "FUND-PE-IV:LP-001:2026-Q2:DISTRIBUTION",
    }
    try:
        first = client.post("/v1/webhooks/ledger", content=body, headers=headers)
        second = client.post("/v1/webhooks/ledger", content=body, headers=headers)
        assert first.status_code == 200 and first.json()["status"] == "acknowledged"
        assert (
            second.status_code == 200 and second.json()["status"] == "duplicate_ignored"
        )
        events = get_runtime_state().audit_store.list_events(
            event_type="WEBHOOK_RECEIVED"
        )
        assert len(events) == 1
    finally:
        reset_runtime_state()


def test_audit_cross_lp_denial_with_existing_events():
    from waterfall_agent.api import (
        configure_runtime,
        get_runtime_state,
        reset_runtime_state,
    )

    configure_runtime(db_path=":memory:")
    try:
        get_runtime_state().audit_store.log_event(
            event_type="PROPOSAL_STAGED",
            proposal_id="P-SCOPE-LP1",
            fund_id="FUND-PE-IV",
            lp_id="LP-001",
            actor_id="analyst-1",
            payload={"amount": "100.00"},
        )
        res = client.get(
            "/v1/audit/P-SCOPE-LP1",
            headers=_auth("ANALYST", fund_id="FUND-PE-IV", lp_id="LP-002"),
        )
        assert res.status_code == 403
    finally:
        reset_runtime_state()
