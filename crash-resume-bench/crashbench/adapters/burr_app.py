"""Burr: model action <-> tool action, saved by its SQLite persister after every action."""

from __future__ import annotations

from pathlib import Path

from burr.core import ApplicationBuilder, State, action, default, when
from burr.core.persistence import SQLitePersister

from ..agent import FINAL, Session


def run(session: Session, state_dir: Path) -> str:
    @action(reads=["results"], writes=["call"])
    def model(state: State) -> State:
        call = session.model(len(state["results"]))
        return state.update(call=list(call) if call else None)

    @action(reads=["call", "results"], writes=["results"])
    def tool(state: State) -> State:
        return state.append(results=session.tool(*state["call"]))

    @action(reads=[], writes=["answer"])
    def finish(state: State) -> State:
        return state.update(answer=FINAL)

    persister = SQLitePersister(db_path=str(state_dir / "burr.sqlite"), table_name="state")
    persister.initialize()
    original = persister.save

    def save(partition_key, app_id, sequence_id, position, state, status, **kwargs):
        original(partition_key, app_id, sequence_id, position, state, status, **kwargs)
        session.saved(state.get_all())

    persister.save = save

    app = (
        ApplicationBuilder()
        .with_actions(model=model, tool=tool, finish=finish)
        .with_transitions(("model", "finish", when(call=None)), ("model", "tool", default), ("tool", "model"))
        .initialize_from(
            persister,
            resume_at_next_action=True,
            default_state={"results": []},
            default_entrypoint="model",
        )
        .with_state_persister(persister)
        .with_identifiers(app_id=session.run_id, partition_key="crashbench")
        .build()
    )
    _, _, state = app.run(halt_after=["finish"])
    return state["answer"]
