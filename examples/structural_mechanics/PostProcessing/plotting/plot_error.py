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


def choose_representative_runs(
    records: list[dict], field: str, count: int = 3
) -> list[str]:
    """Choose best, median, worst run based on mean field error."""
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in records:
        if row["field"] == field and np.isfinite(row["relative_l2_percent"]):
            grouped[row["run"]].append(float(row["relative_l2_percent"]))
    ranked = sorted(
        ((float(np.mean(vals)), run) for run, vals in grouped.items()),
        key=lambda x: (x[0], x[1])
    )
    if not ranked:
        return []
    if len(ranked) <= count:
        return [r for _, r in ranked]
    # For three plots: best, median and worst. General count uses spread.
    indices = np.linspace(0, len(ranked) - 1, num=count)
    result = []
    for idx in indices:
        run = ranked[int(round(idx))][1]
        if run not in result:
            result.append(run)
    return result


def plot_run_errors(
    records: list[dict],
    fields: list[str],
    directory: Path,
    selected_runs: list[str] | None = None,
) -> list[Path]:
    """One graph per run, with all requested fields against load step."""
    plt = _matplotlib()
    all_runs = sorted({row["run"] for row in records})
    if selected_runs is None:
        selected_runs = choose_representative_runs(records, fields[0])
    unknown = sorted(set(selected_runs) - set(all_runs))
    if unknown:
        raise ValueError(f"Requested plot runs not present in evaluation: {unknown}")
    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for run in selected_runs:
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
        path = directory / f"{_safe_name(run)}.png"
        fig.savefig(path, dpi=220)
        plt.close(fig)
        paths.append(path)
    return paths


def plot_mean_by_step(records: list[dict], fields: list[str], path: Path) -> None:
    """Average over available test runs at each load step, separately per field."""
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
    ax.set(title="Mean relative L2 error across test runs",
           xlabel="Load step", ylabel="Relative L2 error (%)")
    ax.grid(alpha=0.3)
    ax.legend(loc="best")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=220)
    plt.close(fig)
