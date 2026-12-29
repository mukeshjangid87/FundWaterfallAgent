"""Idempotent Red-channel ledger writer with atomic transactions, retries, DLQ, and reversals.

FDE Reliability Guarantees:
- Idempotency: scoped key (fund_id:lp_id:period:entry_kind) checked and inserted atomically.
- Retries: TransientAdapterError (429/502/timeout) uses bounded exponential backoff.
- DLQ: PermanentAdapterError (400 schema) and exhausted retries route to dead_letter_queue.
- Immutability: reverse_entry() posts an offsetting negative REVERSAL instead of deleting.
"""

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from .audit import AuditStore
from .models import AllocationProposal, EntryKind


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class TransientAdapterError(RuntimeError):
    """Raised for retryable downstream errors (e.g. HTTP 429/502/timeout)."""


class PermanentAdapterError(ValueError):
    """Raised for non-retryable downstream errors (e.g. HTTP 400 schema failure)."""


class LedgerWriter:
    """SQLite-backed idempotent ledger writer with bounded retry, DLQ, and reversal semantics."""

    def __init__(self, audit_store: AuditStore | None = None) -> None:
        self.audit = audit_store or AuditStore(":memory:")
        self._key_locks_guard = threading.Lock()
        self._key_locks: dict[str, threading.Lock] = {}

    def _get_key_lock(self, key: str) -> threading.Lock:
        with self._key_locks_guard:
            if key not in self._key_locks:
                self._key_locks[key] = threading.Lock()
            return self._key_locks[key]

    def count(self) -> int:
        row = self.audit.conn.execute(
            "SELECT COUNT(*) AS cnt FROM ledger_entries"
        ).fetchone()
        return int(row["cnt"])

    def dlq_count(self) -> int:
        row = self.audit.conn.execute(
            "SELECT COUNT(*) AS cnt FROM dead_letter_queue"
        ).fetchone()
        return int(row["cnt"])

    def post_entry(
        self,
        proposal: AllocationProposal,
        adapter_hook: Callable[[AllocationProposal], None] | None = None,
        max_retries: int = 3,
        base_backoff_sec: float = 0.01,
    ) -> dict[str, Any]:
        """Post an allocation idempotently; serialize concurrent callers on the same key."""
        if max_retries < 1:
            raise ValueError("max_retries must be >= 1")
        key = proposal.idempotency_key
        key_lock = self._get_key_lock(key)

        with key_lock:
            existing = self.audit.conn.execute(
                "SELECT * FROM ledger_entries WHERE idempotency_key = ?", (key,)
            ).fetchone()
            if existing:
                return dict(existing)

            attempts = 0
            while True:
                attempts += 1
                try:
                    if adapter_hook is not None:
                        adapter_hook(proposal)
                    break
                except TransientAdapterError as exc:
                    if attempts >= max_retries:
                        self._send_to_dlq(
                            proposal, key, "TRANSIENT_EXHAUSTED", str(exc), attempts
                        )
                        raise
                    time.sleep(base_backoff_sec * (2 ** (attempts - 1)))
                except PermanentAdapterError as exc:
                    self._send_to_dlq(
                        proposal, key, "PERMANENT_SCHEMA_ERROR", str(exc), attempts
                    )
                    raise

            now = _utc_now()
            reviewer_id = proposal.reviewer_id or "UNKNOWN_REVIEWER"
            inserted = False
            with self.audit.atomic_write() as conn:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO ledger_entries (
                        idempotency_key, proposal_id, fund_id, lp_id, period,
                        entry_kind, amount, citation_id, reviewer_id,
                        reverses_key, reversal_reason, posted_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        key,
                        proposal.proposal_id,
                        proposal.fund_id,
                        proposal.lp_id,
                        proposal.period,
                        proposal.entry_kind.value,
                        str(proposal.amount),
                        proposal.citation_id,
                        reviewer_id,
                        proposal.reverses_key,
                        proposal.reversal_reason,
                        now,
                    ),
                )
                inserted = cur.rowcount == 1
                row = conn.execute(
                    "SELECT * FROM ledger_entries WHERE idempotency_key = ?", (key,)
                ).fetchone()

            result = dict(row)
            if inserted:
                self.audit.log_event(
                    event_type="LEDGER_POSTED",
                    proposal_id=proposal.proposal_id,
                    fund_id=proposal.fund_id,
                    lp_id=proposal.lp_id,
                    actor_id=reviewer_id,
                    payload={
                        "idempotency_key": key,
                        "amount": str(proposal.amount),
                        "attempts": attempts,
                    },
                )
            return result

    def reverse_entry(
        self,
        original_key: str,
        reviewer_id: str,
        reason: str,
        proposer_id: str | None = None,
    ) -> dict[str, Any]:
        """Post an offsetting negative REVERSAL entry referencing original_key atomically."""
        rev_proposal_preview = AllocationProposal(
            proposal_id=f"REV-{original_key}",
            fund_id="",
            lp_id="",
            period="",
            entry_kind=EntryKind.REVERSAL,
            amount=Decimal("0.00"),
            citation_id="",
            proposer_id=proposer_id or f"REVERSAL_AGENT:{original_key}",
            reviewer_id=reviewer_id,
            reverses_key=original_key,
            reversal_reason=reason,
        )
        key = rev_proposal_preview.idempotency_key
        key_lock = self._get_key_lock(key)
        now = _utc_now()

        with key_lock:
            with self.audit.atomic_write() as conn:
                orig = conn.execute(
                    "SELECT * FROM ledger_entries WHERE idempotency_key = ?",
                    (original_key,),
                ).fetchone()
                if not orig:
                    raise KeyError(f"Original ledger entry not found: {original_key}")

                already_reversed = conn.execute(
                    """
                    SELECT 1 FROM ledger_entries
                    WHERE reverses_key = ? AND entry_kind = ?
                    LIMIT 1
                    """,
                    (original_key, EntryKind.REVERSAL.value),
                ).fetchone()
                if already_reversed:
                    raise ValueError(f"Ledger entry already reversed: {original_key}")

                orig_d = dict(orig)
                rev_amount = -Decimal(orig_d["amount"])
                rev_proposal_id = f"REV-{orig_d['proposal_id']}"
                rev_proposer_id = (
                    proposer_id or f"REVERSAL_AGENT:{orig_d['proposal_id']}"
                )

                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO ledger_entries (
                        idempotency_key, proposal_id, fund_id, lp_id, period,
                        entry_kind, amount, citation_id, reviewer_id,
                        reverses_key, reversal_reason, posted_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        key,
                        rev_proposal_id,
                        orig_d["fund_id"],
                        orig_d["lp_id"],
                        orig_d["period"],
                        EntryKind.REVERSAL.value,
                        str(rev_amount),
                        orig_d["citation_id"],
                        reviewer_id,
                        original_key,
                        reason,
                        now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM ledger_entries WHERE idempotency_key = ?", (key,)
                ).fetchone()
                inserted = cur.rowcount == 1

            result = dict(row)
            if inserted:
                self.audit.log_event(
                    event_type="LEDGER_REVERSAL_POSTED",
                    proposal_id=rev_proposal_id,
                    fund_id=orig_d["fund_id"],
                    lp_id=orig_d["lp_id"],
                    actor_id=reviewer_id,
                    payload={
                        "idempotency_key": key,
                        "reverses_key": original_key,
                        "proposer_id": rev_proposer_id,
                        "amount": str(rev_amount),
                    },
                )
            return result

    def _send_to_dlq(
        self,
        proposal: AllocationProposal,
        key: str,
        error_type: str,
        message: str,
        attempts: int,
    ) -> None:
        """Record failed writes in dead_letter_queue for controller triage."""
        with self.audit.atomic_write() as conn:
            conn.execute(
                """
                INSERT INTO dead_letter_queue (
                    proposal_id, idempotency_key, error_type, error_message, attempts, failed_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (proposal.proposal_id, key, error_type, message, attempts, _utc_now()),
            )
        self.audit.log_event(
            event_type="LEDGER_DLQ",
            proposal_id=proposal.proposal_id,
            fund_id=proposal.fund_id,
            lp_id=proposal.lp_id,
            payload={
                "error_type": error_type,
                "message": message,
                "attempts": attempts,
            },
        )
