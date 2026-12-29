"""Regression tests for exact GP carry, catch-up tiers, and restored core invariants."""

from decimal import Decimal

import pytest

from waterfall_agent import (
    AccessPrincipal,
    AuditStore,
    EntryKind,
    HITLQueue,
    HITLStatus,
    LedgerWriter,
    LPCommitment,
    MCPBadge,
    MCPTool,
    PermanentAdapterError,
    StreamRecoveryBuffer,
    TransientAdapterError,
    VersionedLRUCache,
    WaterfallEngine,
    WaterfallInput,
    authorize_document_access,
)


def test_gp_carry_not_double_counted_full_catchup() -> None:
    """$1M profit, $80k pref (8% on $1M), 20% carry, 100% catch-up => GP=$200k total."""
    engine = WaterfallEngine()
    inp = WaterfallInput(
        fund_id="FUND-PE-IV",
        period="2026-Q3",
        gross_proceeds=Decimal("1000000.00"),
        return_of_capital=Decimal("0.00"),
        hurdle_rate=Decimal("0.08"),
        carry_rate=Decimal("0.20"),
        catch_up_rate=Decimal("1.00"),
        accrual_fraction=Decimal("1.00"),
        base_mgmt_fee_rate=Decimal("0.0000"),
    )
    lp = LPCommitment(
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        commitment_amount=Decimal("1000000.00"),
        total_fund_commitment=Decimal("1000000.00"),
        fee_discount_bps=0,
    )
    prop = engine.compute_lp_allocation(lp, inp, "CIT-LPA-001", "P-CARRY-FULL")
    bd = prop.breakdown
    assert bd is not None
    assert bd.tier2_preferred_return == Decimal("80000.00")
    assert bd.tier3_gp_catch_up == Decimal("20000.00")
    assert bd.tier4_gp_carry == Decimal("180000.00")
    assert bd.total_gp_carry == Decimal("200000.00")
    assert bd.tier4_lp_split == Decimal("720000.00")
    assert bd.net_lp_allocation == Decimal("800000.00")


def test_partial_catchup_splits_tier3_with_lp() -> None:
    """50% catch-up, 20% carry, $80k pref on $1M profit => catch-up tier=$53,333.33, GP total=$200k."""
    engine = WaterfallEngine()
    inp = WaterfallInput(
        fund_id="FUND-PE-IV",
        period="2026-Q3",
        gross_proceeds=Decimal("1000000.00"),
        return_of_capital=Decimal("0.00"),
        hurdle_rate=Decimal("0.08"),
        carry_rate=Decimal("0.20"),
        catch_up_rate=Decimal("0.50"),
        accrual_fraction=Decimal("1.00"),
        base_mgmt_fee_rate=Decimal("0.0000"),
    )
    lp = LPCommitment(
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        commitment_amount=Decimal("1000000.00"),
        total_fund_commitment=Decimal("1000000.00"),
        fee_discount_bps=0,
    )
    prop = engine.compute_lp_allocation(lp, inp, "CIT-LPA-001", "P-CARRY-PARTIAL")
    bd = prop.breakdown
    assert bd is not None
    assert bd.tier3_gp_catch_up == Decimal("26666.67")
    assert bd.total_gp_carry == Decimal("200000.00")
    assert bd.net_lp_allocation == Decimal("800000.00")


def test_separation_of_duties_and_state_transition() -> None:
    audit = AuditStore(":memory:")
    queue = HITLQueue(audit)
    engine = WaterfallEngine()
    lp = LPCommitment(
        "FUND-PE-IV", "LP-001", Decimal("1000000.00"), Decimal("1000000.00")
    )
    inp = WaterfallInput(
        "FUND-PE-IV",
        "2026-Q3",
        Decimal("100000.00"),
        Decimal("0.00"),
        Decimal("0.08"),
        Decimal("0.20"),
        Decimal("0.015"),
    )
    prop = engine.compute_lp_allocation(lp, inp, "C1", "P-SOD-1", proposer_id="USER-1")
    queue.enqueue(prop)
    with pytest.raises(PermissionError):
        queue.approve("P-SOD-1", reviewer_id="USER-1")
    queue.approve("P-SOD-1", reviewer_id="CTRL-1")
    assert queue.get_status("P-SOD-1") == HITLStatus.APPROVED
    with pytest.raises(ValueError):
        queue.reject("P-SOD-1", reviewer_id="CTRL-2", reason="late")


def test_idempotency_retry_dlq_and_reversal() -> None:
    audit = AuditStore(":memory:")
    ledger = LedgerWriter(audit)
    engine = WaterfallEngine()
    lp = LPCommitment(
        "FUND-PE-IV", "LP-001", Decimal("1000000.00"), Decimal("1000000.00")
    )
    inp = WaterfallInput(
        "FUND-PE-IV",
        "2026-Q3",
        Decimal("100000.00"),
        Decimal("0.00"),
        Decimal("0.08"),
        Decimal("0.20"),
        Decimal("0.015"),
    )
    prop = engine.compute_lp_allocation(lp, inp, "C1", "P-LEDGER-1")
    prop.reviewer_id = "CTRL-1"

    attempts = {"n": 0}

    def flaky_hook(_p):
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise TransientAdapterError("502")

    first = ledger.post_entry(
        prop, adapter_hook=flaky_hook, max_retries=3, base_backoff_sec=0.001
    )
    second = ledger.post_entry(prop)
    assert first["idempotency_key"] == second["idempotency_key"]
    assert ledger.count() == 1

    rev = ledger.reverse_entry(
        first["idempotency_key"], reviewer_id="CTRL-2", reason="Correction"
    )
    assert rev["entry_kind"] == EntryKind.REVERSAL.value
    assert Decimal(rev["amount"]) == -Decimal(first["amount"])
    with pytest.raises(ValueError):
        ledger.reverse_entry(
            first["idempotency_key"], reviewer_id="CTRL-2", reason="Dup"
        )

    prop_bad = engine.compute_lp_allocation(lp, inp, "C1", "P-LEDGER-BAD")
    prop_bad.period = "2026-Q4"

    def perm_fail(_p):
        raise PermanentAdapterError("400")

    with pytest.raises(PermanentAdapterError):
        ledger.post_entry(prop_bad, adapter_hook=perm_fail, max_retries=1)
    assert ledger.dlq_count() == 1


def test_acl_cache_streaming_and_red_mcp_gate() -> None:
    audit = AuditStore(":memory:")
    ledger = LedgerWriter(audit)
    red_tool = MCPTool("post_ledger_entry", MCPBadge.RED_WRITE_GATED, ledger.post_entry)
    with pytest.raises(PermissionError):
        red_tool.invoke(object(), hitl_approved=False)

    principal = AccessPrincipal("U1", "analyst", frozenset({"F1"}), frozenset({"LP1"}))
    assert authorize_document_access(principal, "F1", "LP1")[0] is True
    assert authorize_document_access(principal, "F2", "LP1")[0] is False
    assert authorize_document_access(principal, "F1", "LP1", action="write")[0] is False

    cache = VersionedLRUCache(max_size=2, corpus_version="v1")
    cache.put("a", 1)
    assert cache.get("a") == 1
    cache.invalidate_all("v2")
    assert cache.get("a") is None

    buf = StreamRecoveryBuffer("s1")
    assert buf.ingest_frame(1, "hello ") is True
    assert buf.ingest_frame(1, "hello ") is False
    assert buf.ingest_frame(2, "world", is_final=True) is True
    assert buf.assemble() == "hello world"


def test_hitl_reenqueue_terminal_state_protected() -> None:
    audit = AuditStore(":memory:")
    queue = HITLQueue(audit)
    engine = WaterfallEngine()
    lp = LPCommitment(
        "FUND-PE-IV", "LP-001", Decimal("1000000.00"), Decimal("1000000.00")
    )
    inp = WaterfallInput(
        "FUND-PE-IV",
        "2026-Q3",
        Decimal("100000.00"),
        Decimal("0.00"),
        Decimal("0.08"),
        Decimal("0.20"),
        Decimal("0.015"),
    )
    prop = engine.compute_lp_allocation(
        lp, inp, "C1", "P-TERM-1", proposer_id="MAKER-1"
    )
    queue.enqueue(prop)
    queue.approve("P-TERM-1", reviewer_id="CHECKER-1")
    queue.enqueue(prop)
    assert queue.get_status("P-TERM-1") == HITLStatus.APPROVED
    assert prop.status == HITLStatus.APPROVED

    prop_rej = engine.compute_lp_allocation(
        lp, inp, "C1", "P-TERM-2", proposer_id="MAKER-1"
    )
    queue.enqueue(prop_rej)
    queue.reject("P-TERM-2", reviewer_id="CHECKER-1", reason="Mismatch")
    queue.enqueue(prop_rej)
    assert queue.get_status("P-TERM-2") == HITLStatus.REJECTED
    assert prop_rej.status == HITLStatus.REJECTED


def test_versioned_lru_cache_eviction_and_recency() -> None:
    cache = VersionedLRUCache(max_size=2, corpus_version="v1")
    cache.put("k1", 1)
    cache.put("k2", 2)
    assert cache.get("k1") == 1  # refreshes k1; k2 becomes LRU
    cache.put("k3", 3)  # evicts k2
    assert cache.get("k2") is None
    assert cache.get("k1") == 1
    assert cache.get("k3") == 3
