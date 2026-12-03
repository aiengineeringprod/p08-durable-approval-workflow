"""Versioned API and domain contracts. Extra fields are rejected everywhere.

Contract version: v1 (paths under /api/v1). Breaking changes add /api/v2.
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TENANT_PATTERN = r"^[A-Za-z0-9._-]+$"
REF_PATTERN = r"^[A-Za-z0-9_-]{3,40}$"
Role = Literal["requester", "approver", "auditor"]
ActionType = Literal["issue_refund"]
Currency = Literal["USD", "EUR", "GBP"]
Simulation = Literal["none", "transient_timeout", "unknown_outcome", "verify_mismatch"]


class WorkflowStatus(StrEnum):
    RUNNING = "running"
    PENDING_APPROVAL = "pending_approval"
    COMPLETED = "completed"
    DENIED = "denied"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    COMPENSATED = "compensated"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    UNKNOWN_OUTCOME = "unknown_outcome"


TERMINAL_STATUSES = frozenset(
    {
        WorkflowStatus.COMPLETED,
        WorkflowStatus.DENIED,
        WorkflowStatus.CANCELLED,
        WorkflowStatus.EXPIRED,
        WorkflowStatus.COMPENSATED,
        WorkflowStatus.FAILED,
        WorkflowStatus.TIMED_OUT,
    }
)


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    caller_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    role: Role


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str


class RequestCreate(BaseModel):
    """A refund proposal that enters the durable approval workflow."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "tenant_id": "learning-lab",
                    "caller_id": "requester-1",
                    "purpose": "Refund a duplicate card charge for a customer",
                    "action_type": "issue_refund",
                    "subject_ref": "acct-1042",
                    "amount_cents": 12500,
                    "currency": "USD",
                    "reason": "Customer was charged twice for invoice 778.",
                    "deadline_seconds": 10,
                    "simulation": "none",
                }
            ]
        },
    )
    tenant_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    caller_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    purpose: str = Field(min_length=5, max_length=200)
    action_type: ActionType
    subject_ref: str = Field(pattern=REF_PATTERN, description="Pseudonymous account reference.")
    amount_cents: int = Field(ge=1, le=100_000_000)
    currency: Currency = "USD"
    reason: str = Field(min_length=5, max_length=300)
    deadline_seconds: float = Field(default=10.0, gt=0, le=30)
    simulation: Simulation = Field(
        default="none",
        description="Fixture-only fault injection for replayable scenarios. Rejected in azure mode.",
    )


class DecisionBody(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"reason": "Duplicate charge confirmed in ledger."}]},
    )
    reason: str = Field(min_length=5, max_length=300)


class ProposedAction(BaseModel):
    """Model output. It is untrusted: it may not carry tenant or caller identity."""

    model_config = ConfigDict(extra="forbid")
    action_type: ActionType
    subject_ref: str = Field(pattern=REF_PATTERN)
    amount_cents: int = Field(ge=1, le=100_000_000)
    currency: Currency
    rationale: str = Field(max_length=600)


class EventView(BaseModel):
    id: int
    step: str
    action: str
    actor: str
    outcome: str
    policy_version: str
    detail: dict
    created_at: datetime


class CheckpointView(BaseModel):
    thread_id: str
    paused: bool
    next_nodes: list[str]
    interrupt: dict | None = None


class RequestView(BaseModel):
    id: str
    tenant_id: str
    caller_id: str
    purpose: str
    action_type: str
    subject_ref: str
    amount_cents: int
    currency: str
    status: WorkflowStatus
    route: str | None
    decision: str | None
    approver_id: str | None
    error_code: str | None
    ledger_entry_id: str | None
    compensated: bool
    flags: list[str]
    deadline_seconds: float
    expires_at: datetime | None
    decided_at: datetime | None
    trace_id: str
    request_id: str | None
    created_at: datetime
    updated_at: datetime
    evidence_reference: str
