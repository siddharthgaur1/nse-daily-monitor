"""Turn saved trials into Markdown. Every number in the README comes from here."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from .adapters import NAMES
from .agent import KEY_MODES
from .crash import POINTS


def cell(trials: list[dict]) -> str:
    """'k/n' runs that duplicated an action, with failures called out."""
    if not trials:
        return "-"
    hit = [t for t in trials if t["crashed"]]
    if not hit:
        return "n/a"
    text = f"{sum(t['duplicated'] > 0 for t in hit)}/{len(hit)}"
    worst = max(t["duplicated"] for t in hit)
    if worst > 1:
        text += f" (up to {worst} actions)"
    if lost := sum(t["lost"] > 0 for t in hit):
        text += f", {lost} lost"
    if stuck := sum(not t["completed"] for t in hit):
        text += f", {stuck} did not finish"
    return text


def group(trials: Iterable[dict], *keys: str) -> dict[tuple, list[dict]]:
    out = defaultdict(list)
    for t in trials:
        out[tuple(t[k] for k in keys)].append(t)
    return out


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(r) + " |" for r in lines)


def main_table(trials: list[dict], keys: str = "none") -> str:
    by = group((t for t in trials if t["keys"] == keys and t["delay_ms"] == 0), "adapter", "point")
    rows = [[f"`{a}`", *(cell(by[a, p]) for p in POINTS)] for a in NAMES if any((a, p) in by for p in POINTS)]
    return table(["Setup", *(f"`{p}`" for p in POINTS)], rows)


def keys_table(trials: list[dict]) -> str:
    """All crash points pooled: does a key of this kind stop duplicates?"""
    by = group((t for t in trials if t["delay_ms"] == 0), "adapter", "keys")
    rows = [[f"`{a}`", *(cell(by[a, k]) for k in KEY_MODES)] for a in NAMES if (a, "none") in by]
    return table(["Setup", "no key", "key = tool-call id", "key = business id"], rows)


def delay_table(trials: list[dict]) -> str:
    delays = sorted({t["delay_ms"] for t in trials})
    by = group(trials, "adapter", "point", "delay_ms")
    names = [(a, p) for a in NAMES for p in POINTS if any((a, p, d) in by for d in delays)]
    rows = [[f"`{a}` at `{p}`", *(cell(by[a, p, d]) for d in delays)] for a, p in names]
    return table(["Setup", *(f"{d:g} ms" for d in delays)], rows)


def render(data: dict) -> str:
    trials = data["trials"]
    parts = []
    if len({t["delay_ms"] for t in trials}) > 1:
        parts += ["### Time between reaching the crash point and dying", delay_table(trials)]
    else:
        parts += ["### Runs that repeated a side effect, no idempotency key", main_table(trials)]
        if len({t["keys"] for t in trials}) > 1:
            parts += ["### The same, by idempotency key, all crash points pooled", keys_table(trials)]
    env = data["environment"]
    pk = ", ".join(f"{k} {v}" for k, v in env["packages"].items() if v)
    parts.append(f"{len(trials)} trials. Python {env['python']}, {env['cpus']} CPUs, {pk}.")
    return "\n\n".join(parts)
