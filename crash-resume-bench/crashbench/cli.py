"""`crashbench run` collects trials, `crashbench report` turns them into tables."""

from __future__ import annotations

import argparse
import itertools
import json
import os
import platform
import random
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import report
from .adapters import NAMES
from .agent import KEY_MODES
from .crash import POINTS
from .trial import run_trial

PACKAGES = ("langgraph", "langgraph-checkpoint-sqlite", "pydantic-ai-slim", "dbos", "burr")


def environment() -> dict:
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = version(name)
        except PackageNotFoundError:
            versions[name] = None
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpus": os.cpu_count(),
        "packages": versions,
    }


def collect(args: argparse.Namespace) -> int:
    cells = itertools.product(args.adapters, args.points, args.keys, args.delays_ms, range(args.trials))
    jobs = [(a, p, k, d, args.save_latency_ms) for a, p, k, d, _ in cells]
    random.Random(0).shuffle(jobs)  # so a noisy minute does not land on one cell
    results = []
    with ThreadPoolExecutor(args.jobs) as pool:
        for i, f in enumerate(as_completed([pool.submit(run_trial, *j) for j in jobs]), 1):
            results.append(f.result().to_dict())
            if i % 25 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)}", file=sys.stderr, flush=True)
    results.sort(key=lambda r: (r["adapter"], r["point"], r["keys"], r["delay_ms"]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    data = {"environment": environment() | {"jobs": args.jobs}, "trials": results}
    rows = ",\n".join(json.dumps(r) for r in results)
    args.out.write_text(f'{{"environment": {json.dumps(data["environment"])},\n"trials": [\n{rows}\n]}}\n')
    print(report.render(data))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="crashbench", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="kill and resume agents, then save every trial")
    r.add_argument("--adapters", nargs="+", choices=NAMES, default=list(NAMES))
    r.add_argument("--points", nargs="+", choices=POINTS, default=list(POINTS))
    r.add_argument("--keys", nargs="+", choices=KEY_MODES, default=["none"])
    r.add_argument("--delays-ms", nargs="+", type=float, default=[0.0])
    r.add_argument("--save-latency-ms", type=float, default=0.0, help="LangGraph adapters only")
    r.add_argument("--trials", type=int, default=5)
    r.add_argument("--jobs", type=int, default=1)
    r.add_argument("--out", type=Path, default=Path("results/local.json"))
    r.set_defaults(fn=collect)
    t = sub.add_parser("report", help="print Markdown tables from saved results")
    t.add_argument("results", type=Path)
    t.set_defaults(fn=lambda a: print(report.render(json.loads(a.results.read_text()))) or 0)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
