"""Maker-checker Human-in-the-Loop (HITL) queue backed by SQLite.

FDE Governance Controls:
1. Every proposal starts in PENDING_HITL.
2. Separation of duties (SoD): proposer_id != reviewer_id is strictly enforced.
3. State machine: only PENDING_HITL items can transition to APPROVED or REJECTED.
"""

import json
from datetime import datetime, timezone
from typing import Optional

from .audit import AuditStore
from .models import AllocationProposal, HITLStatus


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class HITLQueue:
    # REVIEW: Fast path — verify SoD (reviewer_id != proposer_id) and single-directional state transitions.
    """SQLite-backed maker-checker queue enforcing separation of duties and valid state transitions."""

    def __init__(self, audit_store: Optional[AuditStore] = None) -> None:
        self.audit = audit_store or AuditStore(":memory:")

    def enqueue(self, proposal: AllocationProposal) -> None:
        """Persist a proposal in PENDING_HITL and record an audit event."""
        now = _utc_now()
        self.audit.conn.execute(
            """
            INSERT OR REPLACE INTO hitl_queue (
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
        self.audit.conn.commit()
        proposal.status = HITLStatus.PENDING_HITL
        self.audit.log_event(
            event_type="HITL_ENQUEUED",
            proposal_id=proposal.proposal_id,
            actor_id=proposal.proposer_id,
            payload={"amount": str(proposal.amount), "risk_flags": proposal.risk_flags},
        )

    def _get_row(self, proposal_id: str) -> dict:
        row = self.audit.conn.execute(
            "SELECT * FROM hitl_queue WHERE proposal_id = ?", (proposal_id,)
        ).fetchone()
        if not row:
            raise KeyError(f"Proposal not found in HITL queue: {proposal_id}")
        return dict(row)

    # [FDE-9: Workflow State] Enforces single-directional PENDING_HITL -> APPROVED
    # transition and strict maker-checker SoD so crashed/replayed runs cannot self-sign.
    def approve(self, proposal_id: str, reviewer_id: str, reason: str = "Verified against citation") -> None:
        """Approve a PENDING_HITL proposal after enforcing SoD."""
        row = self._get_row(proposal_id)
        if row["status"] != HITLStatus.PENDING_HITL.value:
            raise ValueError(
                f"Invalid state transition: {proposal_id} is already {row['status']}."
            )
        if reviewer_id.strip() == row["proposer_id"].strip():
            raise PermissionError(
                f"Separation of duties violation: reviewer '{reviewer_id}' cannot approve own proposal."
            )
        now = _utc_now()
        self.audit.conn.execute(
            """
            UPDATE hitl_queue
            SET status = ?, reviewer_id = ?, decision_reason = ?, decided_at = ?
            WHERE proposal_id = ?
            """,
            (HITLStatus.APPROVED.value, reviewer_id, reason, now, proposal_id),
        )
        self.audit.conn.commit()
        self.audit.log_event(
            event_type="HITL_APPROVED",
            proposal_id=proposal_id,
            actor_id=reviewer_id,
            payload={"reason": reason},
        )

    def reject(self, proposal_id: str, reviewer_id: str, reason: str) -> None:
        """Reject a PENDING_HITL proposal after enforcing SoD."""
        row = self._get_row(proposal_id)
        if row["status"] != HITLStatus.PENDING_HITL.value:
            raise ValueError(
                f"Invalid state transition: {proposal_id} is already {row['status']}."
            )
        if reviewer_id.strip() == row["proposer_id"].strip():
            raise PermissionError(
                f"Separation of duties violation: reviewer '{reviewer_id}' cannot reject own proposal."
            )
        now = _utc_now()
        self.audit.conn.execute(
            """
            UPDATE hitl_queue
            SET status = ?, reviewer_id = ?, decision_reason = ?, decided_at = ?
            WHERE proposal_id = ?
            """,
            (HITLStatus.REJECTED.value, reviewer_id, reason, now, proposal_id),
        )
        self.audit.conn.commit()
        self.audit.log_event(
            event_type="HITL_REJECTED",
            proposal_id=proposal_id,
            actor_id=reviewer_id,
            payload={"reason": reason},
        )

    def get_status(self, proposal_id: str) -> HITLStatus:
        return HITLStatus(self._get_row(proposal_id)["status"])

    def get_reviewer(self, proposal_id: str) -> Optional[str]:
        return self._get_row(proposal_id)["reviewer_id"]
