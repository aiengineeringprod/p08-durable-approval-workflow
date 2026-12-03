"""Provider-neutral planner interface. Its output is untrusted until validated by the propose step."""

from typing import Protocol


class Planner(Protocol):
    name: str

    async def propose(
        self, *, action_type: str, subject_ref: str, amount_cents: int, currency: str, reason: str
    ) -> dict:
        """Return a raw proposal dict. It must still pass ProposedAction validation."""
        ...
