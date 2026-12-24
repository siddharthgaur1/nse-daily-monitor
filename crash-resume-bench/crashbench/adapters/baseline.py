"""No checkpoint at all: a crashed run starts again from the beginning."""

from __future__ import annotations

from pathlib import Path

from ..agent import FINAL, Session


def run(session: Session, state_dir: Path) -> str:
    results: list[str] = []
    while (call := session.model(len(results))) is not None:
        results.append(session.tool(*call))
    return FINAL
