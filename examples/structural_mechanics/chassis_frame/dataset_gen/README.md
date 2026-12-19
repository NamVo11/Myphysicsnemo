<!-- Created: 2026-12-20
Purpose: Document chassis-specific DoE generation and LS-DYNA simulations using the shared FEA pipeline. -->

# Chassis frame: FE dataset generation

This directory contains the reference LS-DYNA model and the design of experiments
(DoE) for the chassis-frame surrogate. The solver-independent scripts are maintained
in [the shared FEA dataset framework](../../dataset_gen/README.md); no separate
chassis generator or simulation runner is required.

## 1. Finite element model and DoE

The supplied [LS-DYNA keyword deck](template/chassis_frame.k) describes a
nonlinear implicit static analysis of a shell chassis frame. It contains the
mesh, material, connections, boundary conditions, loading curve and output
requests. The two opposing point loads act in the global Z direction.
The model is configured for 11 output states (initial state plus ten load
increments, nominal analysis parameter 0 to 1).

Only the longitudinal-member thickness (shell section ID 2) and the two load
magnitudes vary across the DoE. The remaining shell-section thicknesses stay
at 4, 4 and 5 mm for section IDs 3, 4 and 5, respectively.

The schema-driven [doe.json](doe.json) defines:

| Design variable | LS-DYNA target | Values | Levels |
| --- | --- | --- | ---: |
| `thickness_part_2` | `*SECTION_SHELL`, SECID 2; T1–T4 | 4, 4.375, 4.75, 5.125, 5.5, 5.875, 6.25, 6.625, 7 mm | 9 |
| `force_negative_N` | `*LOAD_NODE_POINT`, row 2; SF | −8000, −7000, −6000, −5000, −4000 N | 5 |
| `force_positive_N` | `*LOAD_NODE_POINT`, row 1; SF | 8000, 7000, 6000, 5000, 4000 N | 5 |

Full factorial sampling produces **225 cases (9 × 5 × 5)**. All four
corner-thickness fields receive the same sampled value. The load selectors are
one-based row indices within the matching keyword; keep the two load records in
the supplied order if modifying the template. All unselected fields are preserved.

Run001 corresponds to 4 mm, −8000 N and +8000 N; Run225 to 7 mm, −4000 N
and +4000 N. The new DoE produces the same run IDs and three physical design
variables as the original 225-case design.

## 2. Generate the input decks

Use a Python environment with the shared framework available in this checkout.
All commands below are run from the **chassis_frame** directory
(`examples/structural_mechanics/chassis_frame`), not from this README's directory.

Validate the template, selector mappings and all sampled values without writing
files:

```bash
python ../dataset_gen/generate_dataset.py --solver lsdyna \
    --workdir dataset_gen --doe doe.json --dry-run
```

Generate a single case for an initial check:

```bash
python ../dataset_gen/generate_dataset.py --solver lsdyna \
    --workdir dataset_gen --doe doe.json --only Run001
```

Generate the full design:

```bash
python ../dataset_gen/generate_dataset.py --solver lsdyna \
    --workdir dataset_gen --doe doe.json
```

The default template is the unique .k file in `dataset_gen/template/`.
The DoE argument is relative to the working directory `dataset_gen`.
The [shared LS-DYNA keyword schema](../../dataset_gen/lsdyna/keyword_schema.json)
is selected automatically. An existing matching input deck is kept unchanged.

## 3. Run LS-DYNA

Install a licensed LS-DYNA executable separately. Set `LSDYNA_EXECUTABLE`
to its actual path (native Linux executable or a Windows executable accessible
through WSL interoperability), or make `lsdyna` available on PATH.
The commands use eight solver threads and one simultaneous case by default.

```bash
export LSDYNA_EXECUTABLE=/path/to/ls-dyna
python ../dataset_gen/run_simulations.py --solver lsdyna \
    --dataset dataset_gen/dataset --only Run001 --dry-run
python ../dataset_gen/run_simulations.py --solver lsdyna \
    --dataset dataset_gen/dataset --only Run001
```

Inspect Run001 in LS-PrePost or another suitable FE postprocessor. Check
convergence, the applied loads and the 11 output states before proceeding.

Run the full dataset after generating all input decks:

```bash
python ../dataset_gen/run_simulations.py --solver lsdyna \
    --dataset dataset_gen/dataset --cpus 8 --parallel-jobs 1
```

Use `--executable /path/to/ls-dyna` as an alternative to the environment
variable. Adjust CPU count, memory and parallel jobs to available resources and
licenses. A successful recorded case is skipped on subsequent runs when the
input hashes and result files still match. A solver status alone does not verify
the number of saved states or physical correctness.

## 4. Generated files

```text
dataset_gen/
  doe.json
  template/
    chassis_frame.k
  dataset/                         # generated locally (ignored by Git)
    Run001/
      chassis_frame.k
      parameters.json
      d3plot, d3plot01, ...         # native results after simulation
      solver.log
      solver_status.json
    ...
    Run225/
    manifest.csv
    global_features.json
```

Full generation writes the run manifest and global-feature mapping; a single
`--only` generation does not write dataset-level metadata. Preserve all native
d3plot continuation files. The FE data and solver itself are not bundled as
generated outputs in this repository.

## 5. Convert the results

Native results are converted to VTP by [MyCurator (branch Mycurator)](https://github.com/NamVo11/MyCurator/tree/Mycurator),
using the common [conversion entry point](../../dataset_gen/convert_results.py).
The Source reads D3PLOT and the keyword deck, the Filter maps mechanical fields
from elements to nodes, and the Sink writes a VTP file per run.

See [VTP conversion and training](../README.md#3-vtp-conversion) in the project
README for installation, conversion commands and dataset preparation.
