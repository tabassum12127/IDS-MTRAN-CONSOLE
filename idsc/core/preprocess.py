"""Turn feature dictionaries into the square matrix the model reads, as preprocess.json says."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from idsc.core.schema import CATEGORICAL, FEATURE_SETS, FLAGS, PROTOCOLS, IdscError


def fit_preprocess(
    columns: dict[str, np.ndarray], feature_set: str, service_vocab: list[str]
) -> dict[str, Any]:
    """Fit scaling on training columns and return a preprocess.json dictionary."""
    names = FEATURE_SETS[feature_set]
    numeric: dict[str, dict[str, Any]] = {}
    vocab = {"protocol_type": PROTOCOLS, "service": sorted(service_vocab), "flag": FLAGS}
    expanded: list[str] = []
    for name in names:
        if name in CATEGORICAL:
            expanded += [f"{name}={v}" for v in vocab[name]]
            continue
        x = np.asarray(columns[name], dtype=np.float64)
        log = bool(x.max() > 1.0)  # counts and byte totals are heavy-tailed; rates are not
        x = np.log1p(np.clip(x, 0, None)) if log else x
        numeric[name] = {"log1p": log, "min": float(x.min()), "max": float(x.max())}
        expanded.append(name)
    side = math.ceil(math.sqrt(len(expanded)))
    return {
        "feature_set": feature_set,
        "features": names,
        "numeric": numeric,
        "categorical": {k: vocab[k] for k in CATEGORICAL if k in names},
        "columns": expanded,
        "side": side,
        "pad": side * side - len(expanded),
    }


def transform(spec: dict[str, Any], rows: list[dict[str, Any]]) -> np.ndarray:
    """Return a float32 array of shape (n, 1, side, side) for a list of feature dicts."""
    n, side = len(rows), spec["side"]
    out = np.zeros((n, side * side), dtype=np.float32)
    col = 0
    try:
        for name in spec["features"]:
            if name in spec["categorical"]:
                vocab = spec["categorical"][name]
                index = {v: i for i, v in enumerate(vocab)}
                fallback = index.get("other")
                for r, row in enumerate(rows):
                    i = index.get(str(row[name]), fallback)
                    if i is not None:
                        out[r, col + i] = 1.0
                col += len(vocab)
                continue
            p = spec["numeric"][name]
            x = np.array([float(row[name]) for row in rows], dtype=np.float64)
            if p["log1p"]:
                x = np.log1p(np.clip(x, 0, None))
            span = p["max"] - p["min"]
            x = (x - p["min"]) / span if span > 0 else np.zeros_like(x)
            out[:, col] = np.clip(x, 0.0, 1.0)
            col += 1
    except KeyError as e:
        raise IdscError(f"Event is missing feature {e.args[0]!r}") from None
    return out.reshape(n, 1, side, side)
