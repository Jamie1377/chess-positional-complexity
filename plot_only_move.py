"""Plot the only-move comparison from results/only_move/*.json."""

import glob
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

RESULTS = "results/only_move"
ORDER = ["bullet", "blitz", "rapid"]
CATS = [("forcing", "Forcing only move\n(capture/check)"), ("quiet", "Quiet only move")]
COLORS = {"player": "#2a78d6", "gm": "#d6612a"}


def load():
    rows = []
    for path in sorted(glob.glob(os.path.join(RESULTS, "*.json"))):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["kind"] = "gm" if os.path.basename(path).startswith("gm_") else "player"
        rows.append(data)
    return rows


def label(row):
    return f'{row["player"]} ({row["median_rating"]:.0f})'


def main():
    rows = load()
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
    for ax, tc in zip(axes, ORDER):
        group = sorted([r for r in rows if r["time_class"] == tc], key=lambda r: r["kind"] != "player")
        width = 0.8 / max(1, len(group))
        xs = range(len(CATS) + 1)
        for i, row in enumerate(group):
            s = row["summary"]
            values = [s["normal"]["top_move_rate_pct"]] + [
                s["categories"][c]["found_rate_pct"] or 0 for c, _ in CATS
            ]
            ns = [s["normal"]["n"]] + [s["categories"][c]["n"] for c, _ in CATS]
            pos = [x - 0.4 + width * (i + 0.5) for x in xs]
            bars = ax.bar(pos, values, width, color=COLORS[row["kind"]], label=label(row))
            for b, n in zip(bars, ns):
                ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 1, f"n={n}",
                        ha="center", fontsize=7, color="#555")
        ax.set_xticks(list(xs))
        ax.set_xticklabels(["Ordinary\nposition"] + [name for _, name in CATS], fontsize=8)
        ax.set_title(tc.capitalize())
        ax.set_ylim(0, 105)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(fontsize=8, frameon=False, loc="upper left")
    axes[0].set_ylabel("% of positions where the engine's best move was played")
    fig.suptitle("When there is only one good move, who finds it?", fontsize=12)
    fig.tight_layout()
    out = os.path.join(RESULTS, "only_move_find_rate.png")
    fig.savefig(out, dpi=150)
    print("wrote", out)

    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8), sharey=True)
    for ax, tc in zip(axes, ORDER):
        group = sorted([r for r in rows if r["time_class"] == tc], key=lambda r: r["kind"] != "player")
        width = 0.8 / max(1, len(group))
        xs = range(len(CATS))
        for i, row in enumerate(group):
            s = row["summary"]
            values = [s["categories"][c]["time_ratio_vs_normal"] or 0 for c, _ in CATS]
            pos = [x - 0.4 + width * (i + 0.5) for x in xs]
            ax.bar(pos, values, width, color=COLORS[row["kind"]], label=label(row))
        ax.axhline(1, color="#888", lw=0.8, ls="--")
        ax.set_ylim(0, 1.7)
        ax.set_xticks(list(xs))
        ax.set_xticklabels([name for _, name in CATS], fontsize=8)
        ax.set_title(tc.capitalize())
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(fontsize=8, frameon=False, loc="upper left")
    axes[0].set_ylabel("Median think time ÷ ordinary positions")
    fig.suptitle("Do players slow down when the position demands one move?", fontsize=12)
    fig.tight_layout()
    out = os.path.join(RESULTS, "only_move_think_time.png")
    fig.savefig(out, dpi=150)
    print("wrote", out)


if __name__ == "__main__":
    main()
