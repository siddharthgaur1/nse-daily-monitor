"""Draw docs/save-window.png from results/delay.json."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).parent.parent
SERIES = [  # fixed colour order
    ("langgraph-async", "Graph API, async", "#257de0", "o"),
    ("langgraph-sync", "Graph API, sync", "#f47230", "s"),
    ("langgraph-functional-sync", "Functional API, sync", "#00b894", "^"),
]
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"


def main() -> None:
    trials = json.loads((ROOT / "results/delay.json").read_text())["trials"]
    delays = sorted({t["delay_ms"] for t in trials})
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 11, "text.color": INK})
    fig, ax = plt.subplots(figsize=(8.4, 4.4), dpi=200)
    for name, label, colour, marker in SERIES:
        share = []
        for d in delays:
            hit = [t for t in trials if t["adapter"] == name and t["delay_ms"] == d and t["crashed"]]
            share.append(100 * sum(t["duplicated"] > 0 for t in hit) / len(hit))
        ax.plot(range(len(delays)), share, color=colour, marker=marker, lw=2, ms=8, mec="white", mew=1.5,
                label=label, clip_on=False, zorder=3)  # fmt: skip
    ax.set_xticks(range(len(delays)), [f"{d:g}" for d in delays])
    ax.set_ylim(0, 100)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    ax.set_xlabel("Milliseconds between the next model call starting and the crash (uneven steps)", color=MUTED)
    ax.set_title("LangGraph runs that repeated a finished side effect", loc="left", fontsize=13, pad=34)
    ax.legend(loc="lower left", bbox_to_anchor=(-0.01, 1.0), ncols=3, frameon=False, fontsize=10)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.tick_params(length=0, colors=MUTED)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#c2c2c2")
    fig.tight_layout()
    fig.savefig(ROOT / "docs/save-window.png")


if __name__ == "__main__":
    main()
