"""Discover paired inference VTP files and extract physical structural fields.

The current PhysicsNeMo exporter stores deformed coordinates in mesh.points,
and stores the ground-truth displacement in the exact VTP. Therefore the
predicted displacement is reconstructed from:
    u_pred = u_exact + (x_pred - x_exact).
This avoids accidentally using the copied ground-truth 'displacement' array
in the predicted VTP as a prediction.

A different exporter can be supported later by changing ONLY this reader.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

import numpy as np

SUPPORTED_FIELDS = (
    "disp", "disp_x", "disp_y", "disp_z", "disp_mag", "stress", "strain"
)
_FRAME_RE = re.compile(r"^(.+)_(\d+)_(pred|exact)$")
_RANK_RE = re.compile(r"rank\d+$", flags=re.IGNORECASE)


@dataclass(frozen=True)
class FramePair:
    run: str
    step: int
    predicted: Path
    exact: Path


def _discover(root: Path, category: str, suffix: str) -> dict[tuple[str, int], Path]:
    base = root / category
    if not base.is_dir():
        raise FileNotFoundError(f"Missing inference directory: {base}")
    found: dict[tuple[str, int], Path] = {}
    for path in sorted(base.rglob("*.vtp")):
        match = _FRAME_RE.fullmatch(path.stem)
        if match is None or match.group(3) != suffix:
            continue
        # Ignore GPU-rank folders without losing run IDs or nested case paths.
        parts = [
            part for part in path.parent.relative_to(base).parts
            if not _RANK_RE.fullmatch(part)
        ]
        run = "/".join(parts) if parts else "."
        key = (run, int(match.group(2)))
        if key in found:
            raise ValueError(
                f"Duplicate frame for run={run!r}, step={key[1]} "
                f"(possible duplicate across GPU ranks): {found[key]} and {path}"
            )
        found[key] = path
    if not found:
        raise FileNotFoundError(f"No *_{suffix}.vtp files found under {base}")
    return found


def find_frame_pairs(output_dir: Path | str) -> list[FramePair]:
    """Match all runs and steps across GPU ranks; never silently drop frames."""
    root = Path(output_dir).expanduser().resolve()
    pred = _discover(root, "predicted_vtps", "pred")
    exact = _discover(root, "exact_vtps", "exact")
    missing_exact = sorted(pred.keys() - exact.keys())
    missing_pred = sorted(exact.keys() - pred.keys())
    if missing_exact or missing_pred:
        raise ValueError(
            "Unpaired inference frames. "
            f"Missing exact: {missing_exact[:10]}; "
            f"missing prediction: {missing_pred[:10]}"
        )
    return [
        FramePair(run, step, pred[(run, step)], exact[(run, step)])
        for run, step in sorted(pred.keys())
    ]


def _require_point_field(mesh, name: str, count: int) -> np.ndarray:
    if name not in mesh.point_data:
        raise KeyError(f"Required point_data field {name!r} not in VTP; "
                       f"available fields: {list(mesh.point_data.keys())}")
    data = np.asarray(mesh.point_data[name], dtype=np.float64)
    if data.shape[0] != count:
        raise ValueError(f"{name}: {data.shape[0]} values vs {count} mesh nodes")
    return data


def _as_scalar(values: np.ndarray, label: str) -> np.ndarray:
    if values.ndim == 2 and values.shape[1] == 1:
        values = values[:, 0]
    if values.ndim != 1:
        raise ValueError(f"{label} must contain exactly one scalar per node, got {values.shape}")
    return values


def extract_frame_fields(pred_mesh, exact_mesh, fields: list[str]) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Map field names to (prediction, ground_truth) arrays in physical units.

    The meshes must have the same node ordering and mesh connectivity.
    'disp' is the full vector; 'disp_mag' compares only magnitudes.
    """
    unknown = sorted(set(fields) - set(SUPPORTED_FIELDS))
    if unknown:
        raise ValueError(f"Unknown response fields: {unknown}. Supported: {SUPPORTED_FIELDS}")
    n = pred_mesh.n_points
    if n != exact_mesh.n_points:
        raise ValueError(f"Node count mismatch: {n} vs {exact_mesh.n_points}")
    if pred_mesh.n_cells != exact_mesh.n_cells:
        raise ValueError("Predicted and exact VTP meshes have different cell counts")
    if not np.array_equal(pred_mesh.faces, exact_mesh.faces):
        raise ValueError("Predicted and exact VTP meshes have different face connectivity")
    if not np.array_equal(pred_mesh.lines, exact_mesh.lines):
        raise ValueError("Predicted and exact VTP meshes have different line connectivity")

    result: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    if any(name.startswith("disp") for name in fields):
        true_u = _require_point_field(exact_mesh, "displacement", n)
        if true_u.shape != (n, 3):
            raise ValueError(f"displacement must be [N,3], got {true_u.shape}")
        pred_u = true_u + (
            np.asarray(pred_mesh.points, dtype=np.float64)
            - np.asarray(exact_mesh.points, dtype=np.float64)
        )
        for name in fields:
            if name == "disp":
                result[name] = (pred_u, true_u)
            elif name in ("disp_x", "disp_y", "disp_z"):
                axis = {"disp_x": 0, "disp_y": 1, "disp_z": 2}[name]
                result[name] = (pred_u[:, axis], true_u[:, axis])
            elif name == "disp_mag":
                result[name] = (
                    np.linalg.norm(pred_u, axis=1),
                    np.linalg.norm(true_u, axis=1),
                )

    for name, suffix in (("stress", "stress_vm"), ("strain", "strain_vm")):
        if name in fields:
            p = _as_scalar(_require_point_field(pred_mesh, f"pred_{suffix}", n), name)
            e = _as_scalar(_require_point_field(exact_mesh, f"exact_{suffix}", n), name)
            result[name] = (p, e)
    return result


def load_frame_fields(pair: FramePair, fields: list[str]) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Read each VTP only once even when several response fields are evaluated."""
    try:
        import pyvista as pv
    except ImportError as exc:
        raise RuntimeError("PyVista is required for VTP evaluation") from exc
    pred_mesh = pv.read(pair.predicted)
    exact_mesh = pv.read(pair.exact)
    try:
        return extract_frame_fields(pred_mesh, exact_mesh, fields)
    except (ValueError, KeyError) as exc:
        raise type(exc)(
            f"{pair.run}, step {pair.step}, "
            f"{pair.predicted.name} / {pair.exact.name}: {exc}"
        ) from exc
