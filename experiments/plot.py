"""Rebuild the figure with matplotlib, using only shared validation steps."""

import csv
from pathlib import Path
from statistics import mean
import matplotlib.pyplot as plt

root = Path(__file__).resolve().parent
with (root / "hat_validation.csv").open() as f:
    rows = list(csv.DictReader(f))
fig, axes = plt.subplots(1, 2, figsize=(11, 3.7), layout="constrained")
fig.patch.set_facecolor("#0c192a")
for ax, key, title in zip(
    axes, ["lid_to_mat", "mat_to_lid"], ["Lid → mat", "Mat → lid"]
):
    ax.set_facecolor("#0c192a")
    values = [
        {int(x["step"]): float(x[key]) for x in rows if x["language_rank"] == r}
        for r in ("32", "64")
    ]
    steps = sorted(values[0].keys() & values[1].keys())
    for y, label, color in zip(
        values, ["Text r32", "Text r64"], ["#71abff", "#f3b75b"]
    ):
        ax.plot(
            [s / 1000 for s in steps],
            [y[s] for s in steps],
            ".-",
            label=label,
            color=color,
        )
        print(key, label, "last five mean", mean(y[s] for s in steps[-5:]))
    ax.set_title(title, loc="left", color="white", weight="bold")
    ax.set_xlabel("Training steps (thousands)", color="#ccd9e6")
    ax.set_ylabel("Validation loss", color="#ccd9e6")
    ax.tick_params(colors="#ccd9e6")
    ax.set_ylim(0.19, 0.35)
    ax.grid(alpha=0.13)
    ax.spines[:].set_visible(False)
    ax.legend(frameon=False, labelcolor="white")
fig.savefig(root / "hat.png", dpi=155)
