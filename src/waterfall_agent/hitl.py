from .models import AllocationProposal, HITLStatus


class HITLQueue:
    """Maker-checker queue enforcing human sign-off before any Red-channel ledger write."""

    def __init__(self) -> None:
        self._proposals: dict[str, AllocationProposal] = {}

    def enqueue(self, proposal: AllocationProposal) -> AllocationProposal:
        proposal.status = HITLStatus.PENDING_HITL
        self._proposals[proposal.proposal_id] = proposal
        return proposal

    def approve(self, proposal_id: str, reviewer_id: str) -> AllocationProposal:
        proposal = self._proposals[proposal_id]
        if not reviewer_id.strip():
            raise ValueError("Reviewer ID is required for HITL approval.")
        proposal.status = HITLStatus.APPROVED
        proposal.reviewer_id = reviewer_id
        return proposal

    def reject(self, proposal_id: str, reviewer_id: str) -> AllocationProposal:
        proposal = self._proposals[proposal_id]
        proposal.status = HITLStatus.REJECTED
        proposal.reviewer_id = reviewer_id
        return proposal

    def get(self, proposal_id: str) -> AllocationProposal:
        return self._proposals[proposal_id]
