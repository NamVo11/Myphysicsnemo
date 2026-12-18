<!-- Modified: 2026-12-18
Changes: Document Stage 3 conversion, task arguments, field conventions and solver limitations. -->

# Common FEA dataset generation

One entry point, three solver adapters. The DoE JSON format is shared; each
model has its own keyword/selector/field mapping and sampling values.
No solver is launched by this script.

## Inputs

Use a working directory A for each model:

```text
A/
  template/
    <solver input file>
    doe.json
  dataset/          # generated output
```

Only `--solver` and `--workdir` are required. Run from this directory:

```bash
python generate_dataset.py --solver lsdyna --workdir test_lsdyna
python generate_dataset.py --solver optistruct --workdir test_optistruct
python generate_dataset.py --solver radioss --workdir test_radioss
python generate_dataset.py --solver lsdyna --workdir test_lsdyna --dry-run
python generate_dataset.py --solver lsdyna --workdir test_lsdyna --only Run001
```

| Argument | Default |
| --- | --- |
| `--template` | Unique file in A/template matching .k, .fem or _0000.rad for the selected solver |
| `--doe` | A/template/doe.json |
| `--schema` | dataset_gen/<solver>/keyword_schema.json |
| `--dataset` | A/dataset |
| `--encoding` | utf-8 |
| `--only` | All cases |
| `--companion` | No manually specified companions; matching Radioss Engine is automatically detected and required |
| `--dry-run`, `--overwrite` | false |

Omit optional arguments, pass an empty string, or pass `false` to use their
defaults. Boolean options also accept an explicit `true` or the bare flag
(e.g. `--dry-run`). A nonempty relative path override is relative to A;
absolute paths are used directly. A itself is relative to the current working
directory unless absolute. Explicit missing input files are errors, not a
reason to fall back. If zero or multiple matching templates are present,
specify `--template` explicitly.

```bash
python generate_dataset.py --solver lsdyna --workdir test_lsdyna --template template/chassis_frame.k --dataset dataset_alt --dry-run true
```

DoE files contain ordered design variables (name, keyword, selector, fields,
values). Full factorial sampling assigns the same sampled value to all fields
within a variable. Schemas define registered card layouts and selector rules.
Use repeated `--companion` arguments to copy additional flat files.

The first task in `../11.json` is **Dataset: Generate FE Models**.
It uses the existing workspace Python interpreter and starts in dataset_gen.
Edit its solver and workdir values for another case; all other arguments can
remain empty/false. To use it in VS Code, keep it in the active workspace
tasks.json (the repository's 11.json is the task configuration source).

Inspect original rows and field values with dry-run before generating models,
especially row-index selectors. The OptiStruct example DoE must match the
chosen template's FORCE order. Use a separate dataset directory for each
independent template/DoE.

## Output

```text
A/dataset/
  Run001/
    <original template filename>
    parameters.json
    <companion files, if any>
  ...
  manifest.csv
  global_features.json
```

An `--only` run writes only that run directory; it does not write or replace
dataset-level metadata. Full generation writes both metadata files under the
dataset root. The global features contain all design variables by name, in
original physical units. No automatic copy into a training experiment or
legacy scale/node metadata is generated. The user can configure training
features or copy the metadata as needed.

Identical existing runs are kept. Different runs require `--overwrite`, which
refuses directories containing additional files (potential solver results).
Do not mix old and new DoEs in one dataset directory.

## Scope

The parser resolves all selected fields against the original immutable template
and changes only their text spans. Unknown keywords and unselected content
are preserved, not reserialized. All registered layouts are initial definitions,
not comprehensive keyword manuals. Unsupported target layouts are rejected when
detected; no full solver-level semantic or reference validation is performed.

- LS-DYNA: registered classic card layouts, fixed width or comma fields.
- OptiStruct: free-field Bulk Data, registered continuation layouts only.
- Radioss: registered Starter keywords, header IDs, positional blank cards;
  a matching nonempty `_0001.rad` Engine is required and copied unchanged into
  every selected Run. Place it next to `_0000.rad`, or supply its path with
  `--companion`. Missing Engine files cause an error before any Run is written.
  Existing Runs with only a missing Engine are repaired without `--overwrite`
  if their other generated files match; active simulation locks prevent repair.
- Includes/submodels, parameter substitution, alternative/conditional card
  layouts, automatic ID/reference updates, and changing the number of records
  are not supported. Additional companion files are copied by basename, not
  with a nested include tree.
- Only full factorial sampling is implemented.

Test the first generated deck in the solver and verify the physics before
running a large dataset. Run the regression tests using
`python -m unittest discover -s . -p 'test_generate_dataset.py'` from this
directory.


## Run simulations

After generation, run the common simulation entry point (no conversion):

```bash
python run_simulations.py --solver lsdyna --dataset test_lsdyna/dataset --only Run001 --dry-run
python run_simulations.py --solver lsdyna --dataset test_lsdyna/dataset --only Run001
```

Only `--solver` and `--dataset` are required; paths are relative to the
current directory unless absolute. The second task in `../11.json` is
**Dataset: Run Simulations**, with Windows LS-DYNA and OptiStruct paths and
native OpenCourant Starter/Engine paths set in its environment. Edit solver
and dataset together. Outside the task, set the environment variables or
provide executable overrides explicitly.

| Option | Default |
| --- | --- |
| `--executable` | LSDYNA_EXECUTABLE or OPTISTRUCT_EXECUTABLE, then solver name on PATH; for Radioss, optional Starter override |
| `--radioss-root` | OPENRADIOSS_ROOT or inferred from Starter's installation |
| `--starter-executable` | RADIOSS_STARTER_EXECUTABLE or installation/PATH default |
| `--engine-executable` | RADIOSS_ENGINE_EXECUTABLE or matching installation executable |
| `--input-file` | Unique solver input in each Run directory; for Radioss, matching _0001.rad also required |
| `--cpus` | 8 threads per job |
| `--memory` | LS-DYNA only; 7m (override for larger models) |
| `--scratch-dir` | OptiStruct only; Windows solver default `D:\\optistruct_temp`; native solver default unchanged |
| `--parallel-jobs` | 1 |
| `--only` | All Runs |
| `--dry-run`, `--rerun` | false |
| `--stream-output` | true (stream to terminal and log; explicit false disables terminal streaming) |

Optional arguments accept omitted or empty placeholders; explicit false disables boolean options. A supplied
invalid value is an error. A supplied executable path or Radioss root overrides
the task's environment defaults. Explicit executable paths are relative to
the invocation directory unless absolute. Dry-run validates inputs/executables
and prints commands without launching a solver or writing files.

**WSL:** Windows drive paths are converted with wslpath. Windows .exe
(LS-DYNA) and native Linux binaries (OpenCourant) are launched directly in the
Run directory. Windows .bat/.cmd (OptiStruct) launches through Windows
PowerShell, which passes the command line directly to CMD. CMD uses pushd/popd
to map the Run directory; this avoids WSL-to-CMD quoting problems.
The encoded PowerShell command may appear in dry-run/status; it contains the
batch invocation, not additional solver steps. WSL interoperability, Windows
permissions, license availability and solver support for the mapped location
are required. Windows OptiStruct uses `-tmpdir` with a unique scratch directory
under `D:\\optistruct_temp` by default; override with `--scratch-dir` (a local
Windows drive path or its WSL mount). The drive must be accessible from WSL.
Scratch directories are created only when a case launches, deleted after
verified success, and retained on failure. Input/output remain in the Run
directory. Native OptiStruct uses its own scratch default unless overridden.
If the batch launcher still cannot use the WSL filesystem,
test with the dataset on a Windows-mounted drive (e.g. /mnt/c or /mnt/d).
OpenCourant Starter gets -nt; Engine inherits OMP_NUM_THREADS and is invoked
with -i only, matching the tested commands.

With `--stream-output true`, OptiStruct also follows the main input's `.out`
report while the solver runs (polling every 0.5 seconds). Report lines use a
separate `[RunNNN/model.out]` prefix; stdout/stderr still go to `solver.log`.
Only data flushed by the solver is visible; an untouched report from a previous
run is not displayed. No report monitoring occurs with `--stream-output false`.

Every Run receives solver.log (LS-DYNA/OptiStruct) or starter.log and engine.log
(Radioss), native output files and solver_status.json. Existing successful
status is skipped only if the selected main input/Engine hashes match and
recorded result files still exist and are nonempty. Additional include file
changes are not tracked by this hash check; use --rerun after changing them.
The runner does not delete old result files on rerun; only newly created or
changed result/report files count toward success. If a solver refuses to
overwrite existing outputs, archive those files manually before retrying.
A stale .simulation_running lock may remain after forced termination; remove
it only after confirming no solver process is active.

Success requires exit code(s), a fresh normal-termination marker, and fresh
native result artifacts. Supported result filename patterns are initial
heuristics; inspect solver logs/status if a different output configuration
is used. This does not verify physics or number of saved states. Radioss
requires both Starter and Engine input decks and executes them in order.
No VTK, H3D, or d3plot conversion is performed here.

Test a single case first using --only Run001 and --dry-run true, followed by
an actual run with --dry-run false. Increase parallel jobs only if CPU, RAM
and licenses permit.


## Stop simulations

Three VS Code tasks in the repository's `../11.json` configuration source:

- Dataset: Kill LS-DYNA
- Dataset: Kill OptiStruct
- Dataset: Kill OpenCourant

Copy these tasks to the active workspace tasks.json. Run only the task for
the solver you intend to stop. The utility force-stops the matching dataset
runner in this checkout (to prevent it starting subsequent cases), its Linux
children, and matching local solver processes owned by the current user.
For LS-DYNA and OptiStruct, Windows processes are also checked and terminated
via PowerShell and taskkill. The OpenCourant task includes Starter/Engine
binary variants, including OpenMPI/MUMPS, and MPI launchers explicitly naming
those binaries. It does not kill unrelated Python or generic MPI processes.
This is a solver-family-wide stop, not a per-Run stop: other matching jobs
started manually by the same user may also be interrupted. Nonstandard binary
names, remote MPI ranks and processes outside the current user's permissions
are not guaranteed to be detected.

Preview targets without terminating anything:

```bash
python kill_simulations.py --solver radioss --dry-run
```

Force termination can leave incomplete output files and a stale
.simulation_running lock. No input, result or scratch file is deleted by the
kill utility. After verifying that no solver remains active, remove only the
stale lock in the interrupted Run before retrying. A status left in "running"
by a forced kill is not a successful simulation. Inspect terminal errors if
Windows process ownership or termination cannot be verified.


## Stage 3: Convert native results (MyCurator)

Install/update the MyCurator checkout on branch `Mycurator` in the same
Python environment as Crash2026, with its mesh extra (including h5py,
lasso-python, PyVista) and required native extension. Use an editable install
when developing. From `dataset_gen`:

```bash
python convert_results.py --solver lsdyna --dataset test_lsdyna/dataset --output test_lsdyna/data_vtp
python convert_results.py --solver optistruct --dataset test_optistruct/dataset --output test_optistruct/data_vtp
python convert_results.py --solver radioss --dataset test_radioss/dataset --output test_radioss/data_vtp --anim-to-vtk /path/to/anim_to_vtk_linux64_gf
```

VS Code task **Dataset: Convert Results** uses direct solver, dataset and
output arguments in `../11.json`. Edit these values in your active tasks.json.
The input is the directory containing Run001, Run002, etc.; the output must
be outside the raw dataset. Copy the new task from `../11.json`.
Use `--only Run001` for the first smoke test, `--workers N` for parallel
Curator runs, `--format vtu` for non-surface geometry. OpenCourant converts
native animations to per-state VTK in each run (or uses existing animation
VTK when native files are absent), and then Curator reads them. No solver is
launched. A recorded failed or stale status is rejected by default; legacy
runs without status are warned about. Diagnostic `--allow-unverified` bypasses
the status check but never an active solver lock. Source run IDs determine
output names; global_features.json is copied when present.

The common VTP fields keep the existing displacement_tNNN, stress_vm_tNNN,
strain_vm_tNNN, effective_plastic_strain_tNNN and thickness conventions.
Sources provide reference geometry and true displacement plus position_tNNN.
Cell-to-point mapping preserves element fields and pre-existing nodal results.
Missing results are omitted; partially available fields may contain NaN and
must be validated before NN training. VTP is for surface meshes; general solid
meshes require VTU. The FE shell connectivity representation uses explicit VTK
types with repeated padding vertices; do not apply generic simplex geometry
filters to it.

OptiStruct HDF5 support targets the real CQUAD4/CTRIA3 + PSHELL + GRID schema
with one subcase and global GRID coordinates. Rigid constraints are not shell
cells. The shell stress tensor is stored in its elemental frame as
stress_voigt_local_tNNN (not averaged across different local frames).
The H5 sample provides only in-plane strain components, retained as
strain_inplane_local_tNNN. Full 3D equivalent total strain is not identifiable from
those components alone. Explicit `--optistruct-strain-mode zero_out_of_plane`
writes strain_vm_tNNN under the documented approximation; it is not the
solver's exact 3D strain. Default mode does not invent unreported components.
OpenCourant mechanical reading supports fixed topology and the Starter
TYPE1/SHELL thickness schema; unsupported deck/result variants need further
validation.


The shell VTP readers in crash/ and chassis_frame/ prefer precomputed nodal
fields, ignore the redundant position_t arrays when reconstructing trajectories,
and compact points not incident to any polygon in the new FE VTP files. All
original points and element fields remain in the VTP itself. Training expects
the first state to be undeformed; new FE VTP files with a nonzero initial
displacement are rejected by the shell reader instead of silently resetting it.
For OptiStruct, the existing chassis strain_vm target requires the explicit
approximation option or a dataset providing the full strain tensor. Update
normalization statistics when switching datasets or physical conventions.
