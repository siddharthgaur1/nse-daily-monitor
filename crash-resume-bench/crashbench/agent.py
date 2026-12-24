"""The agent every framework runs: a scripted model and three side-effecting tools.

The model is a pure function of how many tool results it has seen, so no API key is
needed and every framework gets identical decisions. One thing is deliberately not
deterministic: each reply carries a fresh tool-call id, as real model APIs do.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from .crash import CrashPlan
from .world import World

ACTIONS = ("send_email", "charge_card", "book_ticket")
FINAL = "done"
KEY_MODES = ("none", "call_id", "business")


@dataclass
class Session:
    run_id: str
    world: World
    crash: CrashPlan
    key_mode: str = "none"
    save_latency_ms: float = 0.0  # stands in for a database across a network

    def __post_init__(self) -> None:
        if self.key_mode not in KEY_MODES:
            raise ValueError(f"unknown key mode {self.key_mode!r}; expected one of {KEY_MODES}")

    def model(self, results_seen: int) -> tuple[str, str] | None:
        """Return (action, tool_call_id), or None when the work is finished."""
        # Crash first: a ledger write here would give a background save time to land.
        self.crash.reached("next_step", results_seen)
        self.world.note_model_call()
        if results_seen >= len(ACTIONS):
            return None
        return ACTIONS[results_seen], f"call_{uuid.uuid4().hex[:12]}"

    def tool(self, action: str, call_id: str) -> str:
        step = ACTIONS.index(action) + 1
        self.crash.reached("before_call", step)
        receipt = self.world.perform(action, self.key(action, call_id))
        self.crash.reached("after_call", step)
        return receipt

    def key(self, action: str, call_id: str) -> str | None:
        if self.key_mode == "none":
            return None
        if self.key_mode == "call_id":
            return call_id
        return f"{self.run_id}:{action}"

    def saved(self, payload: object) -> None:
        """Adapters call this after their store commits `payload`."""
        if self.crash.point != "after_save":
            return  # do no work on the save path of the timing-sensitive points
        action = ACTIONS[self.crash.step - 1]
        if f"receipt:{action}" in repr(payload):
            self.crash.reached("after_save", self.crash.step)
