"""Scope policy: tenant and action allowlist. Deny by default."""

from . import Verdict

ALLOWED_ACTIONS = frozenset({"issue_refund"})


def check_scope(credential_tenant: str, request_tenant: str, action_type: str) -> Verdict:
    """credential_tenant comes from the authenticated key, never from model output."""
    if request_tenant != credential_tenant:
        return Verdict("scope", "deny", "TENANT_SCOPE_VIOLATION", {"reason": "tenant mismatch"})
    if action_type not in ALLOWED_ACTIONS:
        return Verdict("scope", "deny", "ACTION_NOT_ALLOWED", {"action_type": action_type})
    return Verdict("scope", "execute")
