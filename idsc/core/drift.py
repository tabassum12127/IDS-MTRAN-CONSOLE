"""Population stability index (PSI): how far live feature values have moved from a reference."""

from __future__ import annotations

from typing import Any

import numpy as np

STABLE, MAJOR = 0.1, 0.25
_EPS = 1e-4


def build_reference(values: list[Any], categorical: bool, bins: int = 10) -> dict[str, Any]:
    """Return reference bins: quantile edges and shares, or category shares."""
    if categorical:
        cats, counts = np.unique(np.asarray(values, dtype=str), return_counts=True)
        share = (counts / counts.sum()).tolist()
        return {"kind": "categorical", "shares": dict(zip(cats.tolist(), share, strict=True))}
    x = np.asarray(values, dtype=np.float64)
    edges = np.unique(np.quantile(x, np.linspace(0, 1, bins + 1))[1:-1]).tolist()
    return {"kind": "numeric", "edges": edges, "shares": shares(x, edges).tolist()}


def shares(x: np.ndarray, edges: list[float]) -> np.ndarray:
    """Return the share of values falling in each bin defined by inner edges."""
    counts = np.bincount(np.searchsorted(edges, x, side="right"), minlength=len(edges) + 1)
    return counts / max(len(x), 1)


def psi(reference: dict[str, Any], values: list[Any]) -> float:
    """Return the PSI of values against one feature's reference."""
    if not len(values):
        return 0.0
    if reference["kind"] == "categorical":
        cats = list(reference["shares"])
        v = np.asarray(values, dtype=str)
        actual = np.array([np.mean(v == c) for c in cats] + [np.mean(~np.isin(v, cats))])
        expected = np.array(list(reference["shares"].values()) + [0.0])
    else:
        actual = shares(np.asarray(values, dtype=np.float64), reference["edges"])
        expected = np.asarray(reference["shares"])
    a, e = np.clip(actual, _EPS, None), np.clip(expected, _EPS, None)
    return float(np.sum((a - e) * np.log(a / e)))


def band(value: float) -> str:
    """Return stable, moderate or major for a PSI value."""
    return "stable" if value < STABLE else "major" if value > MAJOR else "moderate"
