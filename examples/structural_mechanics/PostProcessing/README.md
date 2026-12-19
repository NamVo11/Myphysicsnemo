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

--plot-runs Run001 Run009 Run010 selects exact cases for plots. Without it,
three representative runs are selected (best, median, worst) based on the first
field's mean percent error. Training evolution is enabled by default when
TensorBoard logs exist, including a unique tensorboard* folder next to inference
output. Use --no-training to disable it and --no-plots for CSV-only output.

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
      relative_l2/summary_per_run.csv
      relative_l2/mean_by_step.csv
      relative_l2/summary.csv
      relative_l2/plots/*.png
      relative_l2/mean_by_step.png
      evaluation_summary.json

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
