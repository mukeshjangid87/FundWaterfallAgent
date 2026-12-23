from typing import Any, Callable

from .models import MCPBadge


class MCPTool:
    """Policy wrapper enforcing GREEN_READ_ONLY vs RED_WRITE_GATED boundaries."""

    def __init__(self, name: str, badge: MCPBadge, handler: Callable[..., Any]) -> None:
        self.name = name
        self.badge = badge
        self._handler = handler

    def invoke(self, *args: Any, hitl_approved: bool = False, **kwargs: Any) -> Any:
        if self.badge == MCPBadge.RED_WRITE_GATED and not hitl_approved:
            raise PermissionError(
                f"Red tool '{self.name}' requires explicit HITL approval."
            )
        return self._handler(*args, **kwargs)
