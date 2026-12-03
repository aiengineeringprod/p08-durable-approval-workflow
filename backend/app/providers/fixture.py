"""Deterministic fixture planner. Offline, no paid calls, same input always gives the same proposal.

It restates the requester's facts exactly and copies the reason into the rationale, so the
untrusted-content policy sees the same text a model would have seen.
"""


class FixturePlanner:
    name = "fixture-planner-v1"

    async def propose(
        self, *, action_type: str, subject_ref: str, amount_cents: int, currency: str, reason: str
    ) -> dict:
        return {
            "action_type": action_type,
            "subject_ref": subject_ref,
            "amount_cents": amount_cents,
            "currency": currency,
            "rationale": f"Refund requested: {reason}"[:600],
        }
