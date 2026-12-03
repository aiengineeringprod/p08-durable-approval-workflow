"""Amount limits for refunds, in minor units (cents).

Up to AUTO_LIMIT_CENTS the action may execute without a human. Above it, a named approver must
decide. Above APPROVAL_CEILING_CENTS nothing is approvable and the request is denied outright.
"""

from . import Verdict

AUTO_LIMIT_CENTS = 5_000
APPROVAL_CEILING_CENTS = 50_000


def check_limits(amount_cents: int) -> Verdict:
    if amount_cents > APPROVAL_CEILING_CENTS:
        return Verdict(
            "limits", "deny", "AMOUNT_ABOVE_CEILING", {"ceiling": APPROVAL_CEILING_CENTS}
        )
    if amount_cents > AUTO_LIMIT_CENTS:
        return Verdict(
            "limits", "approval", "AMOUNT_REQUIRES_APPROVAL", {"auto_limit": AUTO_LIMIT_CENTS}
        )
    return Verdict("limits", "execute")
