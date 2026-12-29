"""Maker-checker Human-in-the-Loop (HITL) queue backed by atomic SQLite transactions.

FDE Governance Controls:
1. Every proposal starts in PENDING_HITL.
2. Separation of duties (SoD): proposer_id != reviewer_id is strictly enforced inside BEGIN IMMEDIATE.
3. State machine: atomic conditional UPDATE guarantees only one concurrent transition succeeds.
"""

import json
from datetime import UTC, datetime

from .audit import AuditStore
from .models import AllocationProposal, HITLStatus


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class HITLQueue:
    """SQLite-backed maker-checker queue enforcing separation of duties and valid state transitions."""

    def __init__(self, audit_store: AuditStore | None = None) -> None:
        self.audit = audit_store or AuditStore(":memory:")

    def enqueue(self, proposal: AllocationProposal) -> None:
        """Persist a proposal in PENDING_HITL and record an audit event."""
        now = _utc_now()
        inserted = False
        existing_status = HITLStatus.PENDING_HITL
        with self.audit.atomic_write() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO hitl_queue (
                    proposal_id, fund_id, lp_id, period, entry_kind, amount,
                    citation_id, proposer_id, reviewer_id, status, risk_flags,
                    decision_reason, created_at, decided_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal.proposal_id,
                    proposal.fund_id,
                    proposal.lp_id,
                    proposal.period,
                    proposal.entry_kind.value,
                    str(proposal.amount),
                    proposal.citation_id,
                    proposal.proposer_id,
                    proposal.reviewer_id,
                    HITLStatus.PENDING_HITL.value,
                    json.dumps(proposal.risk_flags),
                    proposal.decision_reason,
                    now,
                    None,
                ),
            )
            inserted = cur.rowcount == 1
            if not inserted:
                row = conn.execute(
                    "SELECT status FROM hitl_queue WHERE proposal_id = ?",
                    (proposal.proposal_id,),
                ).fetchone()
                if row:
                    existing_status = HITLStatus(row["status"])
        proposal.status = existing_status
        if inserted:
            self.audit.log_event(
                event_type="HITL_ENQUEUED",
                proposal_id=proposal.proposal_id,
                fund_id=proposal.fund_id,
                lp_id=proposal.lp_id,
                actor_id=proposal.proposer_id,
                payload={
                    "amount": str(proposal.amount),
                    "risk_flags": proposal.risk_flags,
                },
            )

    def _get_row(self, proposal_id: str) -> dict:
        row = self.audit.conn.execute(
            "SELECT * FROM hitl_queue WHERE proposal_id = ?", (proposal_id,)
        ).fetchone()
        if not row:
            raise KeyError(f"Proposal not found in HITL queue: {proposal_id}")
        return dict(row)

    def _transition(
        self,
        proposal_id: str,
        target_status: HITLStatus,
        reviewer_id: str,
        reason: str,
        event_type: str,
    ) -> None:
        reviewer_clean = reviewer_id.strip()
        now = _utc_now()
        with self.audit.atomic_write() as conn:
            cur = conn.execute(
                """
                UPDATE hitl_queue
                SET status = ?, reviewer_id = ?, decision_reason = ?, decided_at = ?
                WHERE proposal_id = ?
                  AND status = ?
                  AND TRIM(proposer_id) != ?
                """,
                (
                    target_status.value,
                    reviewer_clean,
                    reason,
                    now,
                    proposal_id,
                    HITLStatus.PENDING_HITL.value,
                    reviewer_clean,
                ),
            )
            if cur.rowcount == 1:
                pass
            else:
                row = conn.execute(
                    "SELECT fund_id, lp_id, status, proposer_id FROM hitl_queue WHERE proposal_id = ?",
                    (proposal_id,),
                ).fetchone()
                if not row:
                    raise KeyError(f"Proposal not found in HITL queue: {proposal_id}")
                if row["status"] != HITLStatus.PENDING_HITL.value:
                    raise ValueError(
                        f"Invalid state transition: {proposal_id} is already {row['status']}."
                    )
                if reviewer_clean == row["proposer_id"].strip():
                    verb = (
                        "approve" if target_status == HITLStatus.APPROVED else "reject"
                    )
                    raise PermissionError(
                        f"Separation of duties violation: reviewer '{reviewer_id}' cannot {verb} own proposal."
                    )
                raise ValueError(
                    f"Concurrent update prevented transition for {proposal_id}"
                )

        row_after = self.audit.conn.execute(
            "SELECT fund_id, lp_id FROM hitl_queue WHERE proposal_id = ?",
            (proposal_id,),
        ).fetchone()
        self.audit.log_event(
            event_type=event_type,
            proposal_id=proposal_id,
            fund_id=row_after["fund_id"] if row_after else None,
            lp_id=row_after["lp_id"] if row_after else None,
            actor_id=reviewer_clean,
            payload={"reason": reason},
        )

    # transition and strict maker-checker SoD atomically.
    def approve(
        self,
        proposal_id: str,
        reviewer_id: str,
        reason: str = "Verified against citation",
    ) -> None:
        """Approve a PENDING_HITL proposal atomically after enforcing SoD."""
        self._transition(
            proposal_id, HITLStatus.APPROVED, reviewer_id, reason, "HITL_APPROVED"
        )

    def reject(self, proposal_id: str, reviewer_id: str, reason: str) -> None:
        """Reject a PENDING_HITL proposal atomically after enforcing SoD."""
        self._transition(
            proposal_id, HITLStatus.REJECTED, reviewer_id, reason, "HITL_REJECTED"
        )

    def get_status(self, proposal_id: str) -> HITLStatus:
        return HITLStatus(self._get_row(proposal_id)["status"])

    def get_reviewer(self, proposal_id: str) -> str | None:
        return self._get_row(proposal_id)["reviewer_id"]
