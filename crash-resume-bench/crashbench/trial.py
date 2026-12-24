"""One trial: start the agent, kill it, resume it once, read the ledger."""

from __future__ import annotations

import signal
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .agent import ACTIONS, FINAL
from .world import World

TIMEOUT_S = 90


@dataclass
class Result:
    adapter: str
    point: str | None
    keys: str
    delay_ms: float
    crashed: bool  # False: this crash point never came up, so the run was never killed
    completed: bool
    duplicated: int  # extra times an action happened
    lost: int  # actions that never happened although the run reported success
    model_calls: int
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def count(effects: dict[str, int], completed: bool) -> tuple[int, int]:
    duplicated = sum(max(0, effects.get(a, 0) - 1) for a in ACTIONS)
    lost = sum(effects.get(a, 0) == 0 for a in ACTIONS) if completed else 0
    return duplicated, lost


def _worker(adapter: str, state: Path, keys: str, extra: list[str]) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-m", "crashbench.worker", "--adapter", adapter]
    cmd += ["--dir", str(state), "--keys", keys, *extra]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S)


def run_trial(adapter: str, point: str | None, keys: str = "none", delay_ms: float = 0.0) -> Result:
    with tempfile.TemporaryDirectory(prefix="crashbench-") as tmp:
        state = Path(tmp)
        extra = ["--crash-at", point, "--delay-ms", str(delay_ms)] if point else []
        last = _worker(adapter, state, keys, extra)
        crashed = last.returncode == -signal.SIGKILL
        if not crashed and last.returncode != 0:
            raise RuntimeError(f"{adapter} failed before the planned crash:\n{last.stderr[-3000:]}")
        if crashed:
            last = _worker(adapter, state, keys, [])
        answer = state / "answer"
        completed = last.returncode == 0 and answer.exists() and answer.read_text() == FINAL
        world = World(state / "world.sqlite")
        duplicated, lost = count(world.effects(), completed)
        return Result(
            adapter, point, keys, delay_ms, crashed, completed, duplicated, lost,
            world.model_calls(), "" if completed else last.stderr[-1500:],
        )  # fmt: skip
