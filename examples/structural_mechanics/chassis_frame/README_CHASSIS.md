# Chassis frame — standalone PhysicsNeMo GeoFLARE experiment

Copied from `../crash` at branch `Crash2026` (original stays unchanged).
The copy intentionally retains original training/models/datapipes/readers/tests,
so changes can be made independently. Start with **one Run001 sample**.

## Layout (create local data folders)

```text
chassis_frame/
  data_vtp/
    train/Run001.vtp
    validation/
    test/
  raw_data/                        # original LS-DYNA .k, d3plotXX
  global_features.json             # tracked one-run baseline, replace for full DoE
  conf/chassis_geoflare_oneshot.yaml
  check_data.py
  train.py
  readers/ datapipes/ models/ metrics/ utils/ ...
```

The `data_vtp`, `raw_data`, `stats`, and output directories are ignored
by Git. Use `mkdir -p data_vtp/{train,validation,test} raw_data` locally.

## First smoke test

```bash
cd examples/structural_mechanics/chassis_frame
mkdir -p data_vtp/{train,validation,test} raw_data
# Place the validated 11-state Run001.vtp into data_vtp/train/
python check_data.py
python train.py --config-name=chassis_geoflare_oneshot
```

Use your current PhysicsNeMo virtual environment and standard launch mechanism
(`torchrun --nproc_per_node=1 train.py --config-name=chassis_geoflare_oneshot`
if required by your setup).

The config uses 11 output states (t000..t010), one training sample, no validation,
1000 epochs, no AMP for debugging, constant 1e-4 learning rate, AdamW.
The 4 global features correspond to shell PIDs 2/3/4/5 in mm: 4/4/4/5.
The nodal `thickness` field is also included as static node input.

### Training targets

The reader builds absolute deformed positions from initial `poly.points`
plus per-state **displacement** fields. The network predicts 10 future states
with 6 channels per state: XYZ position, nodal stress_vm, strain_vm, and
effective_plastic_strain, with `out_dim=60`.

The VTP stores stress/plastic-strain in cell arrays prefixed with `cell_`;
the copied reader converts them to nodal values. This copy also supports
`strain_vm_tNNN` as a cell array (or `cell_strain_vm_tNNN`).

**Important:** NVIDIA's current loss normalizes XYZ positions, but extra
stress/strain targets are used in their native magnitude; high stress values
may dominate the loss. This initial experiment is for pipeline/debug only,
not a trustworthy multi-field accuracy benchmark. We should add dedicated
target normalization/weights before the full 225-case DoE.

The 225-run plan will require a `global_features.json` record for *each*
Run ID, and changing `num_training_samples` / `num_validation_samples`
to match actual split counts. Do not repeat Run001 thickness values for the
other 224 design points.

The code includes legacy Crash/Yaris paths copied for future adaptation;
only `chassis_geoflare_oneshot.yaml` is supported as the chassis first test.

## Multi-physics target normalization

The chassis config enables `datapipe.normalize_dynamic_targets: true`.
Training computes mean/std of stress_vm and strain_vm independently over
all training runs, nodes, and 11 states, writing `stats/target_stats.json`.
Validation/test use the saved training statistics and never recompute them.
Both channels are Z-scored when building node_target; coordinate normalization
and the original 5-channel MSE (no per-group weighting) remain unchanged.
Inference reverses Z-scoring for predicted AND exact VTP scalar fields.
Do not resume old checkpoints trained with unnormalized stress/strain.
For a new training split, remove stale stats and use a fresh checkpoint directory.

## Displacement-normalized targets (chassis run v1)

The chassis config now enables `datapipe.normalize_displacements: true` and
`model.predict_displacement: true`. Input XYZ remain normalized by geometry
`node_stats.pos_mean/pos_std`. For each training run, displacement is computed
**in physical coordinates** as `XYZ[t]-XYZ[0]` for t=1..10. Across all
training runs, these future frames and nodes determine `node_stats.disp_mean`
and `node_stats.disp_std` (3 channels); data from test runs are excluded.
Output XYZ target is `(displacement-disp_mean)/disp_std`, NOT normalized XYZ.
The GeoTransolverOneShot wrapper no longer adds coords in this mode.
At inference, positions are reconstructed using
`XYZ0 + disp_mean + disp_std * normalized_displacement`.
Stress/strain continue to use their separate target_stats.json Z-scores.
The unweighted MSE over all 5 channels is unchanged.

This change is incompatible with older checkpoints. The config now uses
`./checkpoints_displacement_v1`, `./tensorboard_displacement_v1`, and
`stats_displacement_v1` to avoid accidental reuse. Run training from the
chassis_frame directory; change training.num_training_samples if your train
split is not 215 samples. Never resume a checkpoint trained with position-
normalized XYZ outputs.
