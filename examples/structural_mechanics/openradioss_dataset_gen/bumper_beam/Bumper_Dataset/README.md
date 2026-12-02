# Training-ready bumper beam dataset

After running the OpenRadioss simulations and converting their d3plot outputs
to VTP using PhysicsNeMo-Curator, place disjoint sets of simulation VTP files
in `train/`, `validation/`, and `test/`. Copy the generated
`../global_features.json` here once it exists.

The current `crash/conf/bumper_geoflare_oneshot.yaml` requests 121 training
and 5 validation samples; with 135 successful simulations this leaves 9 test
samples. Set the absolute data paths in that YAML or via Hydra CLI overrides
before training. These directories are placeholders; no results are included.
