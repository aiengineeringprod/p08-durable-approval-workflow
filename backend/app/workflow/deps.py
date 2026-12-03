"""Dependencies injected into every step. Steps never construct their own clients."""

from dataclasses import dataclass

from ..config import Settings
from ..ledger.refund_ledger import RefundLedger
from ..store import WorkflowStore


@dataclass(frozen=True)
class Deps:
    store: WorkflowStore
    ledger: RefundLedger
    planner: object
    settings: Settings
