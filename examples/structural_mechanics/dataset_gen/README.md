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
| `--companion` | No manually specified companions; matching Radioss Engine is still detected |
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
  Engine is copied unchanged if present (a warning is issued otherwise).
- Includes/submodels, parameter substitution, alternative/conditional card
  layouts, automatic ID/reference updates, and changing the number of records
  are not supported. Additional companion files are copied by basename, not
  with a nested include tree.
- Only full factorial sampling is implemented.

Test the first generated deck in the solver and verify the physics before
running a large dataset. Run the regression tests using
`python -m unittest discover -s . -p 'test_generate_dataset.py'` from this
directory.
