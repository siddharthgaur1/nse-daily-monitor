"""LangGraph StateGraph: model node -> prebuilt ToolNode -> model node, on SqliteSaver."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from ..agent import FINAL, Session


def watch_saver(saver: SqliteSaver, session: Session) -> SqliteSaver:
    """Report to the session after the saver commits, and slow each save if asked to."""
    for name in ("put_writes", "put"):
        original = getattr(saver, name)

        def wrapped(config, payload, *args, _original=original, **kwargs):
            if session.save_latency_ms:
                time.sleep(session.save_latency_ms / 1000)
            out = _original(config, payload, *args, **kwargs)
            session.saved(payload)
            return out

        setattr(saver, name, wrapped)
    return saver


def run(session: Session, state_dir: Path, *, durability: str) -> str:
    @tool
    def send_email(call_id: Annotated[str, InjectedToolCallId]) -> str:
        """Send the confirmation email."""
        return session.tool("send_email", call_id)

    @tool
    def charge_card(call_id: Annotated[str, InjectedToolCallId]) -> str:
        """Charge the customer's card."""
        return session.tool("charge_card", call_id)

    @tool
    def book_ticket(call_id: Annotated[str, InjectedToolCallId]) -> str:
        """Book the ticket."""
        return session.tool("book_ticket", call_id)

    def model(state: MessagesState) -> dict:
        call = session.model(sum(isinstance(m, ToolMessage) for m in state["messages"]))
        if call is None:
            return {"messages": [AIMessage(FINAL)]}
        action, call_id = call
        return {"messages": [AIMessage("", tool_calls=[{"name": action, "args": {}, "id": call_id}])]}

    graph = StateGraph(MessagesState)
    graph.add_node("model", model)
    graph.add_node("tools", ToolNode([send_email, charge_card, book_ticket], handle_tool_errors=False))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", tools_condition, {"tools": "tools", END: END})
    graph.add_edge("tools", "model")

    config = {"configurable": {"thread_id": session.run_id}}
    with SqliteSaver.from_conn_string(str(state_dir / "langgraph.sqlite")) as saver:
        app = graph.compile(checkpointer=watch_saver(saver, session))
        started = saver.get_tuple(config) is not None
        first_input = {"messages": [("user", "Book my trip.")]}
        out = app.invoke(None if started else first_input, config, durability=durability)
    return out["messages"][-1].content
