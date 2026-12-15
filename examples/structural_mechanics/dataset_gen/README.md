# Common FEA dataset generation

One entry point, three solver adapters. The DoE JSON format is shared; each
model has its own keyword/selector/field mapping and sampling values.
No solver is launched by this script.

## Inputs

- A verified FE template (`.k`, `.fem`, or Radioss Starter `_0000.rad`).
- `<solver>/doe.json`: ordered design variables (name, keyword, selector,
  fields, values). Full factorial sampling; all fields in one variable receive
  the same sampled value.
- `<solver>/keyword_schema.json`: registered card layouts and selector rules.
- Optional companion input files (use repeated `--companion` arguments for
  flat files; a matching Radioss Engine deck is copied automatically if present).

Run from this directory:

```bash
python generate_dataset.py --solver lsdyna --template /path/to/chassis_frame.k --dry-run
python generate_dataset.py --solver lsdyna --template /path/to/chassis_frame.k --only Run001
python generate_dataset.py --solver lsdyna --template /path/to/chassis_frame.k
python generate_dataset.py --solver optistruct --template /path/to/chassis_frame.fem --dry-run
python generate_dataset.py --solver radioss --template /path/to/chassis_frame_0000.rad --dry-run
```

Inspect the original rows and field values printed by dry-run before generating
models, especially row-index selectors. The OptiStruct example DoE uses the
uploaded sample deck order (positive FORCE first, negative second), not the
older template in optistruct_dataset_gen/chassis_frame/templates.

`--doe`, `--schema`, and `--dataset` override default paths. Use a separate
dataset directory for each independent template/DoE. Use `--encoding` if the
template is not UTF-8.

## Output

```text
<solver>/dataset/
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
