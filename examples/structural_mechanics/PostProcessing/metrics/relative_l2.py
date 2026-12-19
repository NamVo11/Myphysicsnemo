"""Relative L2 field error, in percent.

Works with scalar or vector fields; the entire field is flattened before
computing the norm. No solver, mesh, physical unit, or field name is assumed.
"""
from __future__ import annotations

import numpy as np


def relative_l2(
    prediction: np.ndarray,
    ground_truth: np.ndarray,
    *,
    zero_tolerance: float = 1e-12,
) -> float:
    """Return 100 * ||prediction - ground_truth||_2 / ||ground_truth||_2.

    When the reference norm is zero or below zero_tolerance, return NaN.
    This is an undefined relative error, NOT zero error. The caller must
    report such steps explicitly; do not discard them silently.
    """
    pred = np.asarray(prediction, dtype=np.float64)
    exact = np.asarray(ground_truth, dtype=np.float64)
    if pred.shape != exact.shape:
        raise ValueError(f"Field shape mismatch: prediction={pred.shape}, ground_truth={exact.shape}")
    if pred.size == 0:
        raise ValueError("Cannot evaluate an empty field")
    if not np.isfinite(pred).all() or not np.isfinite(exact).all():
        raise ValueError("Input fields contain NaN or infinite values")
    if zero_tolerance < 0:
        raise ValueError("zero_tolerance must be non-negative")

    denominator = float(np.linalg.norm(exact.ravel()))
    if denominator <= zero_tolerance:
        return float("nan")
    numerator = float(np.linalg.norm((pred - exact).ravel()))
    return 100.0 * numerator / denominator
