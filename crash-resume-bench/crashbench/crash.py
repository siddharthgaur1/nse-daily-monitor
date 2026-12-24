"""Where and when the agent process dies.

SIGKILL, not an exception: no `finally`, no `atexit`, no flush. That is what an OOM
kill, a pod eviction or a pulled plug on the container looks like from the inside.
"""

from __future__ import annotations

import os
import signal
import time
from dataclasses import dataclass

#: In the order they occur around one tool call.
POINTS = ("before_call", "after_call", "after_save", "next_step")

DESCRIPTIONS = {
    "before_call": "the tool has been asked to run, the side effect has not happened",
    "after_call": "the side effect happened, the tool has not returned",
    "after_save": "the framework's store has just committed the tool's result",
    "next_step": "the framework has moved on and is calling the model again",
}


@dataclass
class CrashPlan:
    point: str | None = None
    step: int = 2
    delay_ms: float = 0.0

    def __post_init__(self) -> None:
        if self.point is not None and self.point not in POINTS:
            raise ValueError(f"unknown crash point {self.point!r}; expected one of {POINTS}")

    def reached(self, point: str, step: int) -> None:
        """Die here if this is the planned moment."""
        if self.point == point and self.step == step:
            if self.delay_ms:
                time.sleep(self.delay_ms / 1000)
            os.kill(os.getpid(), signal.SIGKILL)
            time.sleep(60)  # SIGKILL lands asynchronously; never run past this line
