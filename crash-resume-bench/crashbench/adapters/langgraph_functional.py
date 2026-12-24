"""LangGraph functional API: every model call and every tool call is a @task."""

from __future__ import annotations

from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.func import entrypoint, task

from ..agent import FINAL, Session
from .langgraph_graph import watch_saver


def run(session: Session, state_dir: Path, *, durability: str) -> str:
    @task
    def call_model(results_seen: int):
        return session.model(results_seen)

    @task
    def call_tool(action: str, call_id: str) -> str:
        return session.tool(action, call_id)

    config = {"configurable": {"thread_id": session.run_id}}
    with SqliteSaver.from_conn_string(str(state_dir / "langgraph.sqlite")) as saver:

        @entrypoint(checkpointer=watch_saver(saver, session))
        def agent(request: str) -> str:
            results: list[str] = []
            while (call := call_model(len(results)).result()) is not None:
                results.append(call_tool(*call).result())
            return FINAL

        started = saver.get_tuple(config) is not None
        return agent.invoke(None if started else "Book my trip.", config, durability=durability)
