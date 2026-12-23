from dataclasses import dataclass
from typing import Any, Callable
from .models import MCPBadge


@dataclass(frozen=True)
class MCPTool:
    name: str
    badge: MCPBadge
    handler: Callable[..., Any]

    def invoke(self, *args: Any, **kwargs: Any) -> Any:
        if self.badge == MCPBadge.RED_WRITE_GATED and not kwargs.get("hitl_approved", False):
            raise PermissionError(f"Red tool '{self.name}' requires explicit HITL approval.")
        return self.handler(*args, **kwargs)
