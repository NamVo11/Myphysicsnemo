#!/usr/bin/env python3
"""Reusable structural-mechanics postprocessing entry point.

Example:
  python PostProcessing/run.py \
    --output-dir chassis_frame/run/output_displacement_mean_std \
    --tensorboard-dir chassis_frame/run/tensorboard_displacement_v2 \
    --relative-l2 disp stress strain
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import sys

import numpy as np

# Supports direct execution from any working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PostProcessing.metrics.relative_l2 import relative_l2
from PostProcessing.readers.vtp_reader import (
    SUPPORTED_FIELDS, find_frame_pairs, load_frame_fields
)
from PostProcessing.plotting.plot_error import (
    plot_mean_over_sample, plot_mean_over_step, plot_run_errors
)
from PostProcessing.plotting.plot_training_loss import (
    export_training_loss, find_training_log
)


def _write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _mean(values: list[float]) -> float:
    valid = [value for value in values if np.isfinite(value)]
    return float(np.mean(valid)) if valid else float("nan")


def _json_number(value):
    return None if value is None or not np.isfinite(value) else float(value)


def evaluate_relative_l2(
    output_dir: Path, fields: list[str], result_dir: Path,
    generate_plots: bool
) -> dict:
    pairs = find_frame_pairs(output_dir)
    records: list[dict] = []

    for pair in pairs:
        field_values = load_frame_fields(pair, fields)
        for field in fields:
            pred, exact = field_values[field]
            value = relative_l2(pred, exact)
            records.append({
                "run": pair.run, "step": pair.step, "field": field,
                "relative_l2_percent": value,
                "status": "ok" if np.isfinite(value) else "undefined_reference_norm",
            })
            if not np.isfinite(value):
                print(f"WARNING: undefined relative L2: {pair.run}, "
                      f"load step {pair.step}, field {field} (ground truth norm too small)")

    _write_csv(
        result_dir / "errors_per_run.csv", records,
        ["run", "step", "field", "relative_l2_percent", "status"]
    )

    # Aggregate per-run means first; worst-run uses mean error across its steps.
    group_run: dict[tuple[str, str], list[float]] = defaultdict(list)
    group_field: dict[str, list[float]] = defaultdict(list)
    group_step: dict[tuple[str, int], list[float]] = defaultdict(list)
    for row in records:
        group_run[(row["field"], row["run"])].append(row["relative_l2_percent"])
        group_field[row["field"]].append(row["relative_l2_percent"])
        group_step[(row["field"], row["step"])].append(row["relative_l2_percent"])

    run_rows = []
    for (field, run), values in sorted(group_run.items()):
        valid = [x for x in values if np.isfinite(x)]
        run_rows.append({
            "field": field, "run": run, "mean_percent": _mean(values),
            "max_step_percent": max(valid) if valid else float("nan"),
            "valid_steps": len(valid), "undefined_steps": len(values) - len(valid)
        })
    _write_csv(
        result_dir / "mean_over_step.csv", run_rows,
        ["field", "run", "mean_percent", "max_step_percent", "valid_steps", "undefined_steps"]
    )

    step_rows = []
    for (field, step), values in sorted(group_step.items()):
        valid = [x for x in values if np.isfinite(x)]
        step_rows.append({
            "field": field, "step": step, "mean_percent": _mean(values),
            "valid_runs": len(valid), "undefined_runs": len(values) - len(valid)
        })
    _write_csv(
        result_dir / "mean_over_sample.csv", step_rows,
        ["field", "step", "mean_percent", "valid_runs", "undefined_runs"]
    )

    summaries = []
    for field in fields:
        values = group_field[field]
        valid = [x for x in values if np.isfinite(x)]
        run_errors = [
            r for r in run_rows if r["field"] == field and np.isfinite(r["mean_percent"])
        ]
        worst_run = max(run_errors, key=lambda r: r["mean_percent"]) if run_errors else None
        summaries.append({
            "field": field,
            "mean_percent": _mean(values),
            "max_step_percent": max(valid) if valid else float("nan"),
            "worst_run": worst_run["run"] if worst_run else "",
            "worst_run_mean_percent": worst_run["mean_percent"] if worst_run else float("nan"),
            "total_runs": len({r["run"] for r in run_rows if r["field"] == field}),
            "valid_frames": len(valid),
            "undefined_frames": len(values) - len(valid),
        })
    _write_csv(
        result_dir / "mean_over_sample_over_step.csv", summaries,
        ["field", "mean_percent", "max_step_percent", "worst_run",
         "worst_run_mean_percent", "total_runs", "valid_frames", "undefined_frames"]
    )

    if generate_plots:
        # Plot every evaluated sample at the same level as the CSV files.
        run_plots = plot_run_errors(records, fields, result_dir)
        plot_mean_over_sample(
            records, fields, result_dir / "mean_over_sample.png"
        )
        plot_mean_over_step(
            run_rows, fields, result_dir / "mean_over_step.png"
        )

        # Clean obsolete outputs from the previous three-sample layout.
        # Only remove matching auto-generated PNGs; preserve unexpected files.
        legacy_dir = result_dir / "plots"
        if legacy_dir.is_dir():
            generated_names = {path.name for path in run_plots}
            for old_plot in legacy_dir.iterdir():
                if old_plot.is_file() and old_plot.name in generated_names:
                    old_plot.unlink()
            try:
                legacy_dir.rmdir()
            except OSError:
                print(f"NOTE: {legacy_dir} contains other files; left unchanged.")

    # Remove old auto-generated output names only after the new outputs exist.
    obsolete = ["summary_per_run.csv", "mean_of_all_sample.csv",
                "summary.csv", "mean_by_step.csv"]
    if generate_plots:
        obsolete += ["mean_of_all_sample.png", "mean_by_step.png"]
    for name in obsolete:
        (result_dir / name).unlink(missing_ok=True)

    print(f"Relative L2: {len(pairs)} paired VTP frames, "
          f"{len({p.run for p in pairs})} runs, fields={fields}")
    print(f"Saved evaluation to {result_dir}")
    return {
        "fields": fields,
        "runs": len({p.run for p in pairs}),
        "paired_frames": len(pairs),
        "mean_over_sample_over_step": [
            {key: (_json_number(value) if isinstance(value, (float, np.floating))
                   else value) for key, value in row.items()}
            for row in summaries
        ],
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generic structural-mechanics postprocessing for paired inference outputs."
    )
    parser.add_argument(
        "--output-dir", required=True, type=Path,
        help="Inference output containing predicted_vtps/ and exact_vtps/."
    )
    parser.add_argument(
        "--relative-l2", nargs="+", choices=SUPPORTED_FIELDS, metavar="FIELD",
        help="Response fields: " + ", ".join(SUPPORTED_FIELDS)
    )
    parser.add_argument(
        "--tensorboard-dir", default=None,
        help="Training TensorBoard log directory; auto-discovered when unique."
    )
    parser.add_argument(
        "--no-training", action="store_true",
        help="Disable default training-loss export."
    )
    parser.add_argument(
        "--no-plots", action="store_true",
        help="Calculate CSVs only."
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    output = args.output_dir.expanduser().resolve()
    if not output.is_dir():
        raise SystemExit(f"Inference output directory not found: {output}")
    destination = output / "PostProcessing"
    report: dict = {"inference_output_dir": str(output)}

    if not args.no_training:
        tb_dir = find_training_log(output, args.tensorboard_dir)
        if tb_dir is not None:
            files = export_training_loss(tb_dir, destination / "training")
            report["training"] = {
                "tensorboard_dir": str(tb_dir),
                "files": [str(p.relative_to(output)) for p in files],
            }
            print(f"Exported training evolution from {tb_dir}")
        else:
            print("Training evolution skipped: no unique TensorBoard logs found.")
            report["training"] = {"status": "skipped_no_logs"}

    if args.relative_l2:
        fields = list(dict.fromkeys(args.relative_l2))
        report["relative_l2"] = evaluate_relative_l2(
            output, fields, destination / "relative_l2",
            not args.no_plots
        )

    if "relative_l2" not in report and "training" not in report:
        raise SystemExit("Nothing to do: add --relative-l2 FIELD ... or provide training logs.")

    destination.mkdir(parents=True, exist_ok=True)
    result = destination / "evaluation_summary.json"
    result.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"PostProcessing complete: {result}")


if __name__ == "__main__":
    main()
