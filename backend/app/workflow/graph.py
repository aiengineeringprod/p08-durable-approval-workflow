"""LangGraph topology. Nodes are the step modules; the approval node is a checkpointed interrupt.

intake -> propose -> policy_gate -> execute -> verify -> finalize
                          |  \\--> approval (interrupt) -> execute
                          \\----> finalize (deny)
verify mismatch -> compensate -> finalize
"""

from langgraph.graph import END, START, StateGraph

from ..steps import approval, compensate, execute, finalize, intake, policy_gate, propose, verify
from .deps import Deps
from .state import WorkflowState


def build_graph(deps: Deps, checkpointer):
    # Closures bind dependencies; LangGraph sees ordinary coroutine functions.
    async def n_intake(state):
        return await intake.run(state, deps)

    async def n_propose(state):
        return await propose.run(state, deps)

    async def n_policy_gate(state):
        return await policy_gate.run(state, deps)

    async def n_approval(state):
        return await approval.run(state, deps)

    async def n_execute(state):
        return await execute.run(state, deps)

    async def n_verify(state):
        return await verify.run(state, deps)

    async def n_compensate(state):
        return await compensate.run(state, deps)

    async def n_finalize(state):
        return await finalize.run(state, deps)

    builder = StateGraph(WorkflowState)
    for name, node in [
        ("intake", n_intake),
        ("propose", n_propose),
        ("policy_gate", n_policy_gate),
        ("approval", n_approval),
        ("execute", n_execute),
        ("verify", n_verify),
        ("compensate", n_compensate),
        ("finalize", n_finalize),
    ]:
        builder.add_node(name, node)

    builder.add_edge(START, "intake")
    builder.add_edge("intake", "propose")
    builder.add_conditional_edges(
        "propose",
        lambda s: "finalize" if s.get("final_status") else "policy_gate",
        ["finalize", "policy_gate"],
    )
    builder.add_conditional_edges(
        "policy_gate",
        lambda s: {"deny": "finalize", "approval": "approval"}.get(s["route"], "execute"),
        ["finalize", "approval", "execute"],
    )
    builder.add_conditional_edges(
        "approval",
        lambda s: "finalize" if s.get("final_status") else "execute",
        ["finalize", "execute"],
    )
    builder.add_conditional_edges(
        "execute",
        lambda s: "finalize" if s.get("final_status") else "verify",
        ["finalize", "verify"],
    )
    builder.add_conditional_edges(
        "verify",
        lambda s: "finalize" if s.get("final_status") or s.get("verified") else "compensate",
        ["finalize", "compensate"],
    )
    builder.add_edge("compensate", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)
