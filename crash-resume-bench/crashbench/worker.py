"""One agent process. The runner starts this, lets it die, then starts it again."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .adapters import NAMES, load
from .agent import KEY_MODES, Session
from .crash import POINTS, CrashPlan
from .world import World


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--adapter", choices=NAMES, required=True)
    p.add_argument("--dir", type=Path, required=True)
    p.add_argument("--keys", choices=KEY_MODES, default="none")
    p.add_argument("--crash-at", choices=POINTS)
    p.add_argument("--delay-ms", type=float, default=0.0)
    p.add_argument("--save-latency-ms", type=float, default=0.0)
    a = p.parse_args()
    session = Session(
        run_id="trip-1",
        world=World(a.dir / "world.sqlite"),
        crash=CrashPlan(a.crash_at, delay_ms=a.delay_ms),
        key_mode=a.keys,
        save_latency_ms=a.save_latency_ms,
    )
    answer = load(a.adapter)(session, a.dir)
    (a.dir / "answer").write_text(answer)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)  # some frameworks leave background threads running


if __name__ == "__main__":
    main()
