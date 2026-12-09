#!/usr/bin/env python3
"""Preflight checks for the chassis 11-state single-run VTP."""
import json
import re
from pathlib import Path
import numpy as np
import pyvista as pv

root = Path(__file__).resolve().parent
data = root / "data_vtp/train/Run001.vtp"
if not data.is_file():
    raise SystemExit(f"Missing {data} (copy it from Curator output)")
poly = pv.read(data)
assert isinstance(poly, pv.PolyData), type(poly)
assert poly.n_points > 0 and poly.n_cells > 0
print(f"Mesh: {poly.n_points} nodes, {poly.n_cells} shells")

def check_series(prefix, arrays, shape, n=11):
    names = sorted((x for x in arrays if re.fullmatch(prefix + r"_t\\d{3}", x)))
    expected = [f"{prefix}_t{i:03d}" for i in range(n)]
    if names != expected:
        raise ValueError(f"{prefix}: expected {expected}, found {names}")
    maxima = []
    for name in names:
        arr = np.asarray(arrays[name])
        if arr.shape != shape or not np.isfinite(arr).all():
            raise ValueError(f"{name} invalid shape or nonfinite values: {arr.shape}")
        maxima.append(float(np.max(np.abs(arr))))
    print(prefix, "max abs first/last:", maxima[0], maxima[-1])

# The VTP reader assumes initial coords X + displacements.
check_series("displacement", poly.point_data, (poly.n_points, 3))
assert np.max(abs(poly.point_data["displacement_t000"])) < 1e-6
for name in ("thickness",):
    arr = np.asarray(poly.point_data[name])
    assert arr.shape == (poly.n_points,) and np.isfinite(arr).all(), name
    print(name, float(arr.min()), float(arr.max()))
for prefix in ("cell_stress_vm", "cell_effective_plastic_strain", "strain_vm"):
    association = poly.cell_data
    if prefix == "strain_vm" and not any(k.startswith("strain_vm_t") for k in association):
        prefix = "cell_strain_vm"
    check_series(prefix, association, (poly.n_cells,))
global_data = json.loads((root / "global_features.json").read_text())
assert "Run001" in global_data
for key in ("thickness_part_2", "thickness_part_3", "thickness_part_4", "thickness_part_5"):
    assert key in global_data["Run001"], key
print("PASS: ready for single-sample training preprocessing")
