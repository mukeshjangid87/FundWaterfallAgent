"""MCP boundary enforcement wrapper.

FDE Security Invariant:
LLMs and ingestion pipelines operate on GREEN_READ_ONLY tools. Any RED_WRITE_GATED
handler must explicitly receive hitl_approved=True, otherwise PermissionError is raised.
"""

from collections.abc import Callable
from typing import Any

from .hitl import HITLQueue
from .models import AllocationProposal, HITLStatus, MCPBadge


class MCPTool:
    """Policy wrapper enforcing GREEN_READ_ONLY vs RED_WRITE_GATED boundaries."""

    def __init__(self, name: str, badge: MCPBadge, handler: Callable[..., Any]) -> None:
        self.name = name
        self.badge = badge
        self._handler = handler

    # RED_WRITE_GATED tools never run on retries without explicit HITL approval.
    def invoke(self, *args: Any, hitl_approved: bool = False, **kwargs: Any) -> Any:
        # Hard fail-closed gate: never allow Red writes without explicit controller sign-off.
        if self.badge == MCPBadge.RED_WRITE_GATED and not hitl_approved:
            raise PermissionError(
                f"Red tool '{self.name}' requires explicit HITL approval."
            )
        if self.badge == MCPBadge.RED_WRITE_GATED:
            queue: HITLQueue | None = kwargs.pop("hitl_queue", None)
            proposal = (
                args[0]
                if args and isinstance(args[0], AllocationProposal)
                else kwargs.get("proposal")
            )
            if queue is not None and proposal is not None:
                status = queue.get_status(proposal.proposal_id)
                if status != HITLStatus.APPROVED:
                    raise PermissionError(
                        f"Red tool '{self.name}' blocked: {proposal.proposal_id} status is {status.value}."
                    )
        return self._handler(*args, **kwargs)
