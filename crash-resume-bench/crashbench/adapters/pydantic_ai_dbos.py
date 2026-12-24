"""Pydantic AI with its DBOSDurability capability, on DBOS's SQLite system database.

Pydantic AI checkpoints model requests for you. A plain function tool is not a
checkpointed step unless you decorate it with @DBOS.step, so both forms are measured.
"""

from __future__ import annotations

from pathlib import Path

from dbos import DBOS, SetWorkflowID
from pydantic_ai import Agent, RunContext
from pydantic_ai.durable_exec.dbos import DBOSDurability
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from ..agent import ACTIONS, FINAL, Session


def run(session: Session, state_dir: Path, *, tools_as_steps: bool) -> str:
    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen = sum(isinstance(p, ToolReturnPart) for m in messages for p in m.parts)
        call = session.model(seen)
        if call is None:
            return ModelResponse(parts=[TextPart(FINAL)])
        action, call_id = call
        return ModelResponse(parts=[ToolCallPart(action, {}, tool_call_id=call_id)])

    DBOS(
        config={
            "name": "crashbench",
            "system_database_url": f"sqlite:///{state_dir / 'dbos.sqlite'}",
            "run_admin_server": False,
            "log_level": "ERROR",
        }
    )
    agent = Agent(FunctionModel(reply), name="trip", capabilities=[DBOSDurability()])

    def add_tool(action: str) -> None:
        async def effect(call_id: str) -> str:
            return session.tool(action, call_id)

        if tools_as_steps:
            effect = DBOS.step(name=action)(effect)

        async def tool(ctx: RunContext) -> str:
            return await effect(ctx.tool_call_id)

        agent.tool(name=action)(tool)

    for action in ACTIONS:
        add_tool(action)

    @DBOS.workflow(name="trip_workflow")
    async def workflow(request: str) -> str:
        return (await agent.run(request)).output

    DBOS.launch()  # also recovers workflows a dead process left pending
    watch_store(session)
    with SetWorkflowID(session.run_id):  # same id: attaches to the recovered run if there is one
        handle = DBOS.start_workflow(workflow, "Book my trip.")
    return handle.get_result()


def watch_store(session: Session) -> None:
    """Report each committed step. DBOS stores outputs encoded, so decode by step name."""
    from dbos._dbos import _get_dbos_instance

    db = _get_dbos_instance()._sys_db
    original = db.record_operation_result

    def wrapped(result, **kwargs):
        original(result, **kwargs)
        if result["function_name"] in ACTIONS and result["error"] is None:
            session.saved(f"receipt:{result['function_name']}")

    db.record_operation_result = wrapped
