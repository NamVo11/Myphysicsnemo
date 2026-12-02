# Bumper beam input templates

Place the two original OpenRadioss decks in this directory:

- `Bumper_Beam_AP_meshed_0000.rad` (Starter)
- `Bumper_Beam_AP_meshed_0001.rad` (Engine)

Source: [OpenRadioss Bumper Beam example](https://openradioss.atlassian.net/wiki/spaces/OPENRADIOSS/pages/11075585/Bumper+Beam).

From the parent `bumper_beam/` directory, run `python generate_dataset.py`.
It reads `doe.json` and writes the parameterized models to `dataset/run*/`.
The original decks are not modified. The default sweep has 135 cases.
