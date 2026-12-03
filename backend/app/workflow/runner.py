"""Runs and resumes graphs under a deadline, and recovers unfinished runs after a restart.

Deadlines apply only while a run is active. A paused approval has no deadline; its expiry is a
business rule (approval_ttl_seconds). If the deadline fires mid-run, the outcome is classified:
a ledger write was attempted, so the result is unknown_outcome; otherwise it is timed_out.
"""

import asyncio
import logging

from langgraph.types import Command

from ..contracts import WorkflowStatus
from .state import WorkflowState

logger = logging.getLogger("p08.runner")


class WorkflowRunner:
    def __init__(self, graph, store):
        self.graph = graph
        self.store = store

    @staticmethod
    def _config(request_id: str) -> dict:
        return {"configurable": {"thread_id": request_id}}

    async def start(
        self, *, tenant_id: str, request_id: str, initial: WorkflowState, deadline_seconds: float
    ) -> None:
        await self._run(tenant_id, request_id, initial, deadline_seconds)

    async def resume(
        self, *, tenant_id: str, request_id: str, value: dict, deadline_seconds: float = 10.0
    ) -> None:
        await self._run(tenant_id, request_id, Command(resume=value), deadline_seconds)

    async def _run(self, tenant_id, request_id, payload, deadline_seconds) -> None:
        try:
            async with asyncio.timeout(deadline_seconds):
                await self.graph.ainvoke(payload, self._config(request_id))
        except TimeoutError:
            await self._classify_deadline(tenant_id, request_id)

    async def _classify_deadline(self, tenant_id: str, request_id: str) -> None:
        row = await self.store.get(tenant_id, request_id)
        if row is None or row["status"] != WorkflowStatus.RUNNING:
            return
        events = await self.store.events(tenant_id, request_id)
        attempted = any(event["action"] == "ledger.post.attempt" for event in events)
        if attempted:
            await self.store.transition(
                tenant_id,
                request_id,
                "running",
                "unknown_outcome",
                error_code="UNKNOWN_REMOTE_OUTCOME",
            )
        else:
            await self.store.transition(
                tenant_id, request_id, "running", "timed_out", error_code="DEADLINE_EXCEEDED"
            )
        logger.warning("deadline_exceeded request_id=%s", request_id)

    async def checkpoint(self, request_id: str) -> dict:
        snapshot = await self.graph.aget_state(self._config(request_id))
        interrupts = [item for task in snapshot.tasks for item in task.interrupts]
        return {
            "thread_id": request_id,
            "paused": bool(interrupts),
            "next_nodes": list(snapshot.next),
            "interrupt": interrupts[0].value if interrupts else None,
        }

    async def recover(self, decided_rows: list[dict], running_rows: list[dict]) -> int:
        """Resume runs that a crash interrupted. Idempotent: finished graphs are left alone.

        A row already decided (approve) but still paused at approval is resumed with its stored
        decision. Other running rows continue from their last checkpoint; ledger idempotency keys
        stop a re-run from double-posting.
        """
        resumed = 0
        for row in decided_rows:
            try:
                snapshot = await self.graph.aget_state(self._config(row["id"]))
                if "approval" in snapshot.next:
                    await self.graph.ainvoke(
                        Command(
                            resume={
                                "decision": row["decision"],
                                "approver_id": row["approver_id"],
                                "reason": row["decision_reason"] or "",
                            }
                        ),
                        self._config(row["id"]),
                    )
                    resumed += 1
            except Exception:  # one bad run must not block startup; it stays visible as running
                logger.exception("recovery_failed request_id=%s", row["id"])
        for row in running_rows:
            try:
                snapshot = await self.graph.aget_state(self._config(row["id"]))
                if snapshot.next and "approval" not in snapshot.next:
                    await self.graph.ainvoke(None, self._config(row["id"]))
                    resumed += 1
            except Exception:
                logger.exception("recovery_failed request_id=%s", row["id"])
        return resumed
