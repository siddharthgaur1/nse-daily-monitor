"""One module per framework. Each exposes `run(session, state_dir) -> str`.

`run` is called in a fresh process, both the first time and to resume. It must look at
its own store to decide which, the way a real worker picking up a job would.
Imports are lazy so one framework can be used without installing the others.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from importlib import import_module
from pathlib import Path

from ..agent import Session

Runner = Callable[[Session, Path], str]

_ADAPTERS: dict[str, tuple[str, dict]] = {
    "restart": ("baseline", {}),
    "langgraph-exit": ("langgraph_graph", {"durability": "exit"}),
    "langgraph-async": ("langgraph_graph", {"durability": "async"}),
    "langgraph-sync": ("langgraph_graph", {"durability": "sync"}),
    "langgraph-functional-sync": ("langgraph_functional", {"durability": "sync"}),
    "pydantic-ai-dbos-plain-tools": ("pydantic_ai_dbos", {"tools_as_steps": False}),
    "pydantic-ai-dbos-step-tools": ("pydantic_ai_dbos", {"tools_as_steps": True}),
    "burr": ("burr_app", {}),
}

NAMES = tuple(_ADAPTERS)


def load(name: str) -> Runner:
    if name not in _ADAPTERS:
        raise ValueError(f"unknown adapter {name!r}; expected one of {NAMES}")
    module, kwargs = _ADAPTERS[name]
    return partial(import_module(f".{module}", __package__).run, **kwargs)
