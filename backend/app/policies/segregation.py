"""Segregation of duties: the requester may never approve or deny their own request."""

from ..contracts import DomainError


def check_segregation(requester_caller_id: str, approver_caller_id: str) -> None:
    if requester_caller_id == approver_caller_id:
        raise DomainError(
            403, "SEGREGATION_OF_DUTIES", "The requester cannot decide their own request"
        )
