"""Plot relative L2 errors by load step using already calculated records."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re

import numpy as np


def _matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)


def plot_run_errors(
    records: list[dict],
    fields: list[str],
    directory: Path,
) -> list[Path]:
    """Create one chart for EVERY evaluated run, directly in directory."""
    plt = _matplotlib()
    all_runs = sorted({row["run"] for row in records})
    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    seen_names: set[str] = set()
    for run in all_runs:
        filename = f"{_safe_name(run)}.png"
        if filename in seen_names:
            raise ValueError(f"Run names collide after filename conversion: {run!r}")
        seen_names.add(filename)
        fig, ax = plt.subplots(figsize=(8.0, 4.8))
        for field in fields:
            rows = sorted(
                [row for row in records if row["run"] == run and row["field"] == field],
                key=lambda row: row["step"]
            )
            if rows:
                ax.plot(
                    [row["step"] for row in rows],
                    [row["relative_l2_percent"] for row in rows],
                    marker="o", markersize=3.6, linewidth=1.7, label=field
                )
        ax.set(title=f"Relative L2 error — {run}",
               xlabel="Load step", ylabel="Relative L2 error (%)")
        ax.grid(alpha=0.3)
        ax.legend(loc="best")
        fig.tight_layout()
        path = directory / filename
        fig.savefig(path, dpi=220)
        plt.close(fig)
        paths.append(path)
    return paths


def plot_mean_over_sample(records: list[dict], fields: list[str], path: Path) -> None:
    """Mean error across all available samples at each load step, per field."""
    plt = _matplotlib()
    fig, ax = plt.subplots(figsize=(8.2, 4.8))
    for field in fields:
        by_step: dict[int, list[float]] = defaultdict(list)
        for row in records:
            value = row["relative_l2_percent"]
            if row["field"] == field and np.isfinite(value):
                by_step[row["step"]].append(float(value))
        if by_step:
            steps = sorted(by_step)
            ax.plot(steps, [np.mean(by_step[step]) for step in steps],
                    marker="o", linewidth=1.7, label=field)
    ax.set(title="Mean relative L2 error across all samples",
           xlabel="Load step", ylabel="Relative L2 error (%)")
    ax.grid(alpha=0.3)
    ax.legend(loc="best")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=220)
    plt.close(fig)


def plot_mean_over_step(
    run_rows: list[dict], fields: list[str], path: Path
) -> None:
    """Compare mean error across all available steps for EACH sample.

    The sample axis is categorical. Grouped bars are used instead of connecting
    unrelated DoE samples with a line. Invalid (NaN) means are not plotted.
    """
    plt = _matplotlib()
    runs = sorted({str(row["run"]) for row in run_rows})
    if not runs:
        raise ValueError("Cannot plot mean-over-step without sample data")
    if not fields:
        raise ValueError("Cannot plot mean-over-step without response fields")

    data = {(str(row["run"]), str(row["field"])): float(row["mean_percent"])
            for row in run_rows}
    n_fields = len(fields)
    centers = np.arange(len(runs), dtype=float)
    width = 0.82 / n_fields

    fig_width = max(9.0, min(26.0, 0.85 * len(runs)))
    fig, ax = plt.subplots(figsize=(fig_width, 5.0))
    for j, field in enumerate(fields):
        positions = centers - 0.41 + (j + 0.5) * width
        values = np.array([data.get((run, field), np.nan) for run in runs])
        mask = np.isfinite(values)
        if mask.any():
            ax.bar(positions[mask], values[mask], width=width * 0.95,
                   label=field)

    ax.set(
        title="Mean relative L2 error over load steps for each sample",
        xlabel="Sample", ylabel="Mean relative L2 error (%)",
    )
    ax.set_xticks(centers)
    ax.set_xticklabels(runs, rotation=45 if len(runs) > 10 else 0,
                       ha="right" if len(runs) > 10 else "center")
    ax.set_xlim(-0.6, len(runs) - 0.4)
    ax.grid(axis="y", alpha=0.3)
    ax.set_axisbelow(True)
    ax.legend(loc="best")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=220)
    plt.close(fig)
