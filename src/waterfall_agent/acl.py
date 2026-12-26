"""Simulated document-level & fund/LP-scoped access control (ABAC/RBAC)."""

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class AccessPrincipal:
    actor_id: str
    role: str  # controller | analyst | auditor | viewer
    allowed_funds: frozenset[str]
    allowed_lps: frozenset[str]


    # [FDE-5: Document-Level ACL] Fail-closed ABAC/RBAC evaluation enforces fund,
# LP commitment, and role boundaries prior to serving docs or audit records.
def authorize_document_access(
    principal: AccessPrincipal,
    fund_id: str,
    lp_id: str | None = None,
    action: str = "read",
) -> tuple[bool, str]:
    """Fail-closed ABAC/RBAC check for PDFs, citations, and audit trails."""
    if action == "write" and principal.role not in {"controller"}:
        return False, "ROLE_DENIED_WRITE"
    if "*" not in principal.allowed_funds and fund_id not in principal.allowed_funds:
        return False, f"FUND_SCOPE_DENIED:{fund_id}"
    if lp_id and "*" not in principal.allowed_lps and lp_id not in principal.allowed_lps:
        return False, f"LP_SCOPE_DENIED:{lp_id}"
    return True, "ALLOWED"


    # [FDE-5: Document-Level ACL] Pre-retrieval/response filtering prevents cross-LP
# leakage in multi-tenant GCC workspaces.
def filter_authorized_docs(principal: AccessPrincipal, docs: Iterable[dict]) -> list[dict]:
    """Filter document metadata records so unauthorized principals never see restricted rows."""
    out: list[dict] = []
    for d in docs:
        ok, _ = authorize_document_access(
            principal,
            fund_id=str(d.get("fund_id", "")),
            lp_id=d.get("lp_id"),
            action="read",
        )
        if ok:
            out.append(d)
    return out

