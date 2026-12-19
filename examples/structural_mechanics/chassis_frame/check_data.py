#!/usr/bin/env python3
# Modified: 2026-12-20
# Changes: Accept a VTP path and feature metadata; validate both current and legacy nodal field conventions.

"""Preflight checks for one 11-state chassis VTP file."""
import argparse
import json
import re
from pathlib import Path

import numpy as np
import pyvista as pv

from readers.vtp_reader import load_vtp_file


def main():
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vtp", nargs="?", type=Path, default=root / "data_vtp/train/Run001.vtp")
    parser.add_argument("--global-features", type=Path, default=root / "global_features.json")
    args = parser.parse_args()
    poly = pv.read(args.vtp)
    if not isinstance(poly, pv.PolyData):
        raise ValueError("Expected a VTP PolyData mesh")
    names = sorted(k for k in poly.point_data if re.fullmatch(r"displacement_t\d{3}", k))
    expected = [f"displacement_t{i:03d}" for i in range(11)]
    if names != expected:
        raise ValueError(f"Expected {expected}, found {names}")
    for name in names:
        u = np.asarray(poly.point_data[name])
        if u.shape != (poly.n_points, 3) or not np.isfinite(u).all():
            raise ValueError(f"{name}: invalid shape or nonfinite displacement")
        position_name = name.replace("displacement_", "position_", 1)
        if position_name in poly.point_data:
            np.testing.assert_allclose(poly.point_data[position_name], poly.points + u,
                                       rtol=1e-5, atol=1e-6)
    if np.max(np.abs(poly.point_data[names[0]])) >= 1e-6:
        raise ValueError("Expected zero initial displacement")

    positions, cells, fields = load_vtp_file(str(args.vtp))
    n = positions.shape[1]
    if not cells or positions.shape != (11, n, 3) or not np.isfinite(positions).all():
        raise ValueError("Invalid shell geometry or trajectory")
    print(f"Training mesh: {n} nodes, {len(cells)} shell elements")
    required = ["thickness"] + [
        f"{prefix}_t{t:03d}" for prefix in ("stress_vm", "strain_vm") for t in range(11)
    ]
    for name in required:
        if name not in fields:
            raise ValueError(f"Missing nodal field: {name}")
        array = np.asarray(fields[name])
        if array.shape != (n,) or not np.isfinite(array).all():
            raise ValueError(f"{name}: invalid shape or nonfinite values")
    if np.any(fields["thickness"] <= 0):
        raise ValueError("Nonpositive nodal shell thickness")
    features = json.loads(args.global_features.read_text())
    sample = features[args.vtp.stem]
    for key in ("thickness_part_2", "force_negative_N", "force_positive_N"):
        if key not in sample or not np.isfinite(sample[key]):
            raise ValueError(f"Invalid global feature: {key}")
    print("PASS: ready for single-sample training preprocessing")


if __name__ == "__main__":
    main()
