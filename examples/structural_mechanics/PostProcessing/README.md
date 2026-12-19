# Structural Mechanics — shared PostProcessing

Reusable postprocessing for simulation-based ML models. The numerical metrics
operate on arrays only; the VTP reader extracts physical fields, while run.py
selects metrics and produces CSV/plots. The original crash/chassis post_processing
scripts are retained unchanged in their original example directories.

## Chassis example

Run from examples/structural_mechanics:

    python PostProcessing/run.py \
      --output-dir chassis_frame/run/output_displacement_mean_std \
      --tensorboard-dir chassis_frame/run/tensorboard_displacement_v2 \
      --relative-l2 disp stress strain

Add components when needed:

    --relative-l2 disp disp_x disp_y disp_z disp_mag stress strain

All evaluated runs are plotted automatically (one PNG per run) directly in
relative_l2/, without a plots/ subfolder. Training evolution is enabled by
default when TensorBoard logs exist, including a unique tensorboard* folder
next to the inference output. Use --no-training to disable it and --no-plots
for CSV-only output.

## Inference directory contract

    <inference-output>/
      predicted_vtps/rank0/Run009/frame_001_pred.vtp
      exact_vtps/rank0/Run009/frame_001_exact.vtp

Any rankN folders are accepted, and frames are matched by run path and frame
index regardless of GPU rank. Duplicate or unmatched cases raise errors.
Results are written directly under:

    <inference-output>/PostProcessing/
      training/training_loss.csv, training_loss.png
      relative_l2/errors_per_run.csv
      relative_l2/mean_over_step.csv
      relative_l2/mean_over_sample.csv
      relative_l2/mean_over_sample_over_step.csv
      relative_l2/RunXXX.png (one per sample)
      relative_l2/mean_over_sample.png
      relative_l2/mean_over_step.png
      evaluation_summary.json


## CSV columns

- `errors_per_run.csv`: `run` (sample ID), `step` (load-step index),
  `field` (requested response), `relative_l2_percent` (percentage for
  that run/step/field), `status` (`ok` or `undefined_reference_norm`).
- `mean_over_step.csv`: `field`, `run`, `mean_percent` (mean of
  valid load-step errors for this run), `max_step_percent` (largest valid
  load-step error), `valid_steps`, `undefined_steps`.
  `mean_over_step.png` groups these per-run means by categorical sample ID;
  each response has its own bars. Lines are intentionally not used, since
  adjacent Run IDs are not a continuous parameter axis.
- `mean_over_sample.csv`: `field`, `step`, `mean_percent` (arithmetic
  mean of valid errors over all runs at that load step), `valid_runs`,
  `undefined_runs`. This is not a pooled node-wise L2 norm.
- `mean_over_sample_over_step.csv`: `field`, `mean_percent` (mean of all valid run-step
  errors), `max_step_percent` (largest single run-step error),
  `worst_run` (run with the highest mean step error),
  `worst_run_mean_percent` (that run's mean error), `total_runs`,
  `valid_frames`, `undefined_frames` (run-step observations). It contains
  one overall mean `mean_percent` value per response field.
- `training/training_loss.csv`: `epoch` (1-based training epoch),
  `training_loss` (training MSE on normalized targets).

The overall mean is computed over all valid run-step observations.
If all runs have the same number of valid steps, the overall mean in
`mean_over_sample_over_step.csv` is also the mean of per-run means. Undefined relative errors
are flagged, omitted from means, and included in the respective counts.

## Metric

Relative L2 error (%) per frame:

    100 * ||prediction - ground_truth||_2 / ||ground_truth||_2

The response array is flattened; both scalar and vector fields work without
changing the metric. Fields supported by the current VTP reader:

- disp: full displacement vector (sensitive to direction).
- disp_x, disp_y, disp_z: one Cartesian displacement component.
- disp_mag: displacement magnitude (not direction-sensitive).
- stress: von Mises stress.
- strain: equivalent strain.

For the existing PhysicsNeMo inference exporter, deformed node positions are
stored in mesh.points. Ground truth displacement is stored in the exact VTP
point_data['displacement']. The reader reconstructs predicted displacement by
adding the coordinate difference (pred.points - exact.points) to ground truth
displacement. The predicted VTP's own 'displacement' array is inherited ground
truth and must not be interpreted as prediction.

If the reference norm is <= 1e-12, the percentage is undefined (NaN). Such
cases are kept in errors_per_run.csv with an explicit status, counted in the
summaries and excluded only from numerical mean computations. Mismatched frames,
mesh connectivity, or missing required fields cause errors rather than silently
dropping results.

Training loss uses tensorboard's scalar 'loss' (or 'train/loss'), with its
existing epoch index converted from zero-based to one-based for display.
Training-loss export requires tensorboard; evaluation requires numpy and
pyvista; plotting requires matplotlib.

Unit tests (from examples/structural_mechanics):

    python -m unittest discover -s PostProcessing/tests -v
