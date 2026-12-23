from datetime import datetime, timezone
from decimal import Decimal
from .models import AllocationProposal, HITLStatus


class LedgerWriter:
    """Idempotent Red-channel writer for eFront/Investran-style staged entries."""

    def __init__(self) -> None:
        self._entries: dict[str, dict[str, object]] = {}

    @staticmethod
    def build_idempotency_key(proposal: AllocationProposal) -> str:
        return f"{proposal.fund_id}:{proposal.lp_id}:{proposal.period}:{proposal.entry_kind.value}"

    def post_entry(self, proposal: AllocationProposal, hitl_approved: bool = False) -> dict[str, object]:
        if not hitl_approved or proposal.status != HITLStatus.APPROVED:
            raise PermissionError("Allocation cannot post without HITL approval.")
        if not proposal.citation_id:
            raise ValueError("Missing source citation_id on ledger entry.")

        key = self.build_idempotency_key(proposal)
        if key in self._entries:
            return self._entries[key]

        record = {
            "idempotency_key": key,
            "fund_id": proposal.fund_id,
            "lp_id": proposal.lp_id,
            "period": proposal.period,
            "entry_kind": proposal.entry_kind.value,
            "amount": Decimal(proposal.amount),
            "before_amount": Decimal(proposal.before_amount),
            "after_amount": Decimal(proposal.after_amount),
            "citation_id": proposal.citation_id,
            "proposal_id": proposal.proposal_id,
            "reviewer_id": proposal.reviewer_id,
            "target_system": "EFRONT_INVESTRAN",
            "posted_at": datetime.now(timezone.utc).isoformat(),
        }
        self._entries[key] = record
        return record

    def count(self) -> int:
        return len(self._entries)
