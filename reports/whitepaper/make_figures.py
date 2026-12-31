"""Regenerate the vector production-age figure from the published audit CSV."""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import StrMethodFormatter

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "production_behavior_age_curve.csv"
DEST = HERE / "figures" / "production_age_curve.pdf"


def main() -> None:
    with SOURCE.open(newline="", encoding="utf-8") as stream:
        rows = [row for row in csv.DictReader(stream) if int(row["age"]) <= 60]
    age = [int(row["age"]) for row in rows]
    p10 = [float(row["p10"]) for row in rows]
    median = [float(row["median"]) for row in rows]
    p90 = [float(row["p90"]) for row in rows]

    plt.rcParams.update(
        {"font.size": 9, "axes.spines.top": False, "axes.spines.right": False}
    )
    fig, ax = plt.subplots(figsize=(7.2, 3.25), layout="constrained")
    fig.patch.set_facecolor("white")
    ax.fill_between(age, p10, p90, color="#a9c7d8", alpha=0.55, label="P10–P90")
    ax.plot(age, median, color="#143f54", lw=2.2, label="Median")
    ax.set(
        xlim=(0, 60),
        ylim=(0, 1500),
        xlabel="Months since first observed positive oil",
        ylabel="Oil (bbl/calendar day)",
    )
    ax.set_xticks(range(0, 61, 12))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.grid(axis="y", color="#e3e8eb", lw=0.7)
    ax.legend(frameon=False, loc="upper right")
    DEST.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        DEST,
        metadata={
            "Creator": "Badlands Analytics; reports/production_behavior_age_curve.csv"
        },
    )
    plt.close(fig)


if __name__ == "__main__":
    main()
