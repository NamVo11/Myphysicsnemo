<!-- Modified: 2026-12-20
Changes: Replace the inherited crash example overview with the chassis-specific model, DoE, preprocessing, training, inference and recorded evaluation. -->
<!-- Modified: 2026-12-20
Changes: Add the chassis boundary-condition figure. -->

# Machine Learning Surrogate for Chassis Frame Structural Analysis

A geometry-aware neural surrogate for nonlinear static finite element analysis
of an automotive chassis frame. The objective is to predict the displacement,
stress and strain fields under changes in longitudinal-member thickness and
applied loads, without running a new FE simulation for every design query.

This example adapts the [NVIDIA PhysicsNeMo](https://github.com/NVIDIA/physicsnemo)
structural-mechanics framework to a chassis model and a dedicated 225-case
LS-DYNA design of experiments. The learned operator uses a GeoTransolver one-shot
model with FLARE-based attention (the GeoFLARE recipe). The FE generation and
data-conversion stages use reusable components rather than chassis-specific
copies of the solver utilities.

## 1. Problem definition and dataset

The shell chassis is subjected to two opposing vertical point loads. The
analysis is nonlinear implicit static, so the eleven stored states represent
the initial configuration and ten load increments, not a transient crash event.
The reference mesh, materials, boundary conditions and load curve are defined
in the supplied [LS-DYNA model](dataset_gen/template/chassis_frame.k).

<p align="center">
  <img src="images/chassis_BC.svg" alt="Chassis frame model, boundary conditions and applied loads" width="40%" />
</p>
<p align="center"><em>Chassis frame geometry, boundary conditions and applied loads.</em></p>

| Design variable | Range | Levels |
| --- | --- | ---: |
| Longitudinal-member thickness | 4–7 mm | 9 |
| Negative Z load | −8000 to −4000 N | 5 |
| Positive Z load | 4000 to 8000 N | 5 |

Only the longitudinal-member thickness (section ID 2) varies; the other shell
sections retain their reference thicknesses. Full factorial sampling yields
**225 FE cases**. The [DoE](dataset_gen/doe.json) and
[global features](global_features.json) provide the input values for each Run ID.

### Input and output of the surrogate

| | Data |
| --- | --- |
| Geometry input | Initial nodal coordinates (3 channels) |
| Local input | Nodal thickness (1 channel) |
| Global input | Longitudinal-member thickness and the two load magnitudes (3 scalars per case) |
| Output | Nodal displacement (3 components), von Mises stress and equivalent total strain |
| Predicted states | Ten load increments (initial state is the reference) |

The network predicts all ten states in one forward pass, with five output
channels per state and an output dimension of 50 per node. Equivalent total
strain is computed from the deviatoric strain tensor; it is distinct from
accumulated effective plastic strain.

## 2. Generate and simulate the FE dataset

Use the supplied model and DoE in [dataset_gen/](dataset_gen/README.md).
The detailed guide covers setup, single-case checking, generation of all
225 input decks, LS-DYNA execution and generated metadata. The common scripts
are in [../dataset_gen](../dataset_gen/README.md), shared with other solvers.

From the repository root, use a compatible Python/PyTorch environment and
install this fork according to the [PhysicsNeMo installation guide](../../../README.md#installation-options).
For example, with a suitable CUDA-enabled PyTorch environment already prepared:

```bash
python -m pip install -e .
cd examples/structural_mechanics/chassis_frame
python -m pip install -r requirements.txt
```

Run the following commands from this directory:

```bash
python ../dataset_gen/generate_dataset.py --solver lsdyna \
    --workdir dataset_gen --doe doe.json

export LSDYNA_EXECUTABLE=/path/to/ls-dyna
python ../dataset_gen/run_simulations.py --solver lsdyna \
    --dataset dataset_gen/dataset --cpus 8 --parallel-jobs 1
```

LS-DYNA is a separate licensed dependency. Validate Run001 before launching the
entire DoE (see the [dataset guide](dataset_gen/README.md)).

## 3. VTP conversion

Native D3PLOT results are processed by
[MyCurator](https://github.com/NamVo11/MyCurator/tree/Mycurator), a fork of
[NVIDIA PhysicsNeMo-Curator](https://github.com/NVIDIA/physicsnemo-curator).
It follows the reusable Source → Filter → Sink architecture:

```text
D3PLOT + keyword deck
    -> D3PlotSource (geometry, displacement, element results)
    -> CellDataToPointDataFilter (element-to-node mapping)
    -> MeshVTKSink (one VTP per case)
```

The original element-wise thickness, strain and stress fields are mapped to the
nodes. The VTP retains both element and nodal fields. Shell integration layers
are reduced by averaging tensor components before calculating equivalent
scalars, consistent with the Source's current convention. Reference geometry,
true displacement and deformed positions are retained separately, with
`x(t) = X + u(t)`. The NN reader uses the reference geometry and displacement,
and prioritizes the nodal results already computed during curation.

Install the **Mycurator** branch into the same environment as this checkout;
see the [Curator repository](https://github.com/NamVo11/MyCurator/tree/Mycurator)
for build dependencies (including Rust for an editable installation). Example
from the chassis directory, replacing the clone destination if necessary:

```bash
git clone --branch Mycurator https://github.com/NamVo11/MyCurator.git /path/to/MyCurator
python -m pip install -e "$(git rev-parse --show-toplevel)" -e "/path/to/MyCurator[mesh]"
```

Verify that imports resolve to the intended local forks before continuing.

```bash
python ../dataset_gen/convert_results.py --solver lsdyna \
    --dataset dataset_gen/dataset --output data_vtp/all --workers 1
python check_data.py data_vtp/all/Run001.vtp \
    --global-features data_vtp/all/global_features.json
```

The common conversion code is [convert_results.py](../dataset_gen/convert_results.py).
Validate eleven states, finite nodal thickness, stress and strain, and a zero
initial displacement before training. The newer shared conversion path is
provided for regenerating data; the recorded evaluation below predates its
introduction and is not a new end-to-end validation of that path.

## 4. Prepare the training and test datasets

The Reader expects flat directories of VTP files, named by Run ID. The
generated `global_features.json` associates each Run ID with its design
variables. Do not split individual load steps of the same run between train
and test; split complete FE cases.

```text
data_vtp/
  all/                          # converted cases and global_features.json
  train/                        # training cases
  validation/                   # optional validation cases
  test/                         # held-out cases
```

The checked-in [experiment configuration](conf/chassis_geoflare_oneshot.yaml)
sets 215 training cases, zero validation cases and a nominal 10-case holdout.
The archived evaluation contains nine test cases. The exact historical
train/holdout manifest is not tracked; the missing tenth case cannot be
identified from the evaluation CSV alone.

For a reproducible **new** example split, use the nine evaluated Run IDs as the
test set and the other 216 as training cases. This example is not a claim that
the original training split was identical. Run from the chassis directory
after all 225 VTP files have been generated:

```bash
python - <<'PY'
from pathlib import Path

root = Path("data_vtp")
test_ids = {"Run009", "Run012", "Run030", "Run062", "Run092",
            "Run123", "Run146", "Run176", "Run219"}
files = sorted((root / "all").glob("Run*.vtp"))
expected = {f"Run{i:03d}" for i in range(1, 226)}
assert {p.stem for p in files} == expected, "Expected all 225 runs"
for split in ("train", "validation", "test"):
    (root / split).mkdir(parents=True, exist_ok=True)
    if any((root / split).iterdir()):
        raise RuntimeError(f"Use empty split directories: {root / split}")
for file in files:
    split = "test" if file.stem in test_ids else "train"
    (root / split / file.name).symlink_to(file.resolve())
print("Training:", len(files) - len(test_ids), "Test:", len(test_ids))
PY
```

On systems without symbolic-link support, copy the files into the corresponding
directories instead. For any other split, set the training and validation sample
counts to match the actual directories and keep test cases independent.

## 5. Model training

The chassis recipe is [chassis_geoflare_oneshot.yaml](conf/chassis_geoflare_oneshot.yaml).
It uses AdamW, 1000 epochs, a constant learning rate of 1e-4, and MSE in
normalized space. Input geometry, displacement and scalar stress/strain
targets are normalized separately using training-set statistics only; the model
predicts normalized displacement rather than absolute positions. Inference
reverses these transforms and reconstructs the deformed geometry.

From the chassis directory, with the example split above:

```bash
torchrun --standalone --nproc-per-node=1 train.py \
    --config-name=chassis_geoflare_oneshot \
    training.num_training_samples=216 \
    training.global_features_filepath="$PWD/data_vtp/all/global_features.json"
```

For the configuration's original 215-case training layout, use the actual
215-case split and omit the sample-count override. The default checkpoint
directory is `outputs/chassis_geoflare_oneshot/checkpoints_displacement_v1/`;
normalization statistics are in `stats_displacement_v1/`. Use new checkpoint
and statistics directories when changing the split, normalization or model.
Do not reuse checkpoints trained with a different target convention.

## 6. Inference

Use the trained checkpoint and the same normalization statistics and
global-feature mapping:

```bash
torchrun --standalone --nproc-per-node=1 inference.py \
    --config-name=chassis_geoflare_oneshot \
    training.global_features_filepath="$PWD/data_vtp/all/global_features.json" \
    training.ckpt_path="$PWD/outputs/chassis_geoflare_oneshot/checkpoints_displacement_v1" \
    hydra.run.dir=./outputs/chassis_inference
```

The default test input is `data_vtp/test/`. Inference exports
`predicted_vtps/<RunID>/` and `exact_vtps/<RunID>/` under
`outputs/chassis_inference/`, with one VTP per predicted load step.
They can be compared in ParaView.

## 7. Recorded results

The [PostProcessing](PostProcessing/) folder contains the archived training
curve and quantitative evaluation of nine held-out runs (90 sample–step pairs
per field). The reported error is the relative L2 norm, in percent, evaluated
over the nodal field of an individual run and load increment:

```math
e_{r,k}=100\,\frac{\|\hat{q}_{r,k}-q_{r,k}\|_2}{\|q_{r,k}\|_2}.
```

The mean below averages all 90 sample–step errors. The maximum is the
largest individual sample–step error, not the largest per-run mean.

| Field | Mean relative L2 error | Maximum sample–step error |
| --- | ---: | ---: |
| Displacement | 0.682% | 1.483% (Run123, step 1) |
| Von Mises stress | 1.455% | 3.552% (Run219, step 1) |
| Equivalent strain | 1.573% | 2.774% (Run219, step 1) |

Source: [individual errors](PostProcessing/relative_l2/errors_per_run.csv),
[aggregate metrics](PostProcessing/relative_l2/mean_over_sample_over_step.csv)
and [evaluation summary](PostProcessing/evaluation_summary.json).
These are results for the evaluated cases, not guarantees for extrapolation or
unseen geometries. No inference speed-up is asserted here because the
committed evaluation does not include a timed FE/NN benchmark.

### Training loss

<img src="PostProcessing/training/training_loss.png" alt="Training loss over 1000 epochs" width="50%">

### Error over load increments

<img src="PostProcessing/relative_l2/mean_over_sample.png" alt="Mean relative L2 error over evaluated samples" width="50%">

Additional plots: [per-run mean error](PostProcessing/relative_l2/mean_over_step.png)
and [individual run plots](PostProcessing/relative_l2/).

## 8. Repository layout

| Path | Purpose |
| --- | --- |
| [dataset_gen/](dataset_gen/) | Chassis FE model, DoE and generation guide |
| [conf/chassis_geoflare_oneshot.yaml](conf/chassis_geoflare_oneshot.yaml) | Experiment configuration |
| [readers/](readers/) | VTP and other data readers |
| [datapipes/](datapipes/) | Dataset construction, feature and target normalization |
| [models/](models/) | One-shot model and rollout wrappers |
| [train.py](train.py), [inference.py](inference.py) | Training and inference entry points |
| [PostProcessing/](PostProcessing/) | Archived loss curves, error plots and numerical results |

Generated native simulation data, converted VTP samples, normalization
statistics and trained checkpoints are not included in this Git checkout.
The broader inherited crash, bumper and Yaris recipes remain available in the
source; they are not additional chassis experiments. For the upstream-style
architecture and alternative recipes, see the [crash example](../crash/README.md).

## References and credits

- [NVIDIA PhysicsNeMo](https://github.com/NVIDIA/physicsnemo): the underlying ML framework and structural-mechanics example.
- [NVIDIA PhysicsNeMo-Curator](https://github.com/NVIDIA/physicsnemo-curator): the underlying curation framework.
- [MyCurator](https://github.com/NamVo11/MyCurator/tree/Mycurator): the extended mechanical-field sources and element-to-node processing used by the common conversion pipeline.
- [PhysicsNeMo crash dynamics paper](https://arxiv.org/abs/2510.15201): background on the original structural-mechanics recipe.
