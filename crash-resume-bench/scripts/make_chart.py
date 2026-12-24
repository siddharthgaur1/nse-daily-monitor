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


def panel(ax, file: str, title: str) -> None:
    trials = json.loads((ROOT / "results" / file).read_text())["trials"]
    delays = sorted({t["delay_ms"] for t in trials})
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
    ax.set_title(title, loc="left", fontsize=11, color=MUTED)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.tick_params(length=0, pad=9, colors=MUTED)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#c2c2c2")


def main() -> None:
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 11, "text.color": INK})
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6), dpi=200, sharey=True)
    panel(axes[0], "delay.json", "Local SQLite")
    panel(axes[1], "delay-slow-store.json", "20 ms added to every save")
    fig.suptitle("LangGraph runs that repeated a finished side effect", x=0.012, ha="left", fontsize=14)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper left", bbox_to_anchor=(0.003, 0.94), ncols=3,
               frameon=False, fontsize=10)  # fmt: skip
    fig.supxlabel("Milliseconds between the next model call starting and the crash (uneven steps)",
                  color=MUTED, fontsize=11)  # fmt: skip
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.savefig(ROOT / "docs/save-window.png")


if __name__ == "__main__":
    main()
