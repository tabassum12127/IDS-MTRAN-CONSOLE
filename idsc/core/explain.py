"""Occlusion explanations: which features moved the model's decision the most."""

from __future__ import annotations

from typing import Any

import numpy as np

from idsc.core.bundle import Bundle
from idsc.core.scoring import predict_proba


def occluded_drops(
    bundle: Bundle, features: dict[str, Any], groups: list[list[str]]
) -> tuple[int, np.ndarray]:
    """Return the predicted class and the probability drop when each group is set to baseline."""
    baseline = bundle.reference["baseline"]
    # Occluding the raw feature replaces all its one-hot columns at once.
    variants = [features] + [features | {n: baseline[n] for n in g} for g in groups]
    probs = predict_proba(bundle, variants)
    c = int(probs[0].argmax())
    return c, probs[0, c] - probs[1:, c]


def occlusion(bundle: Bundle, features: dict[str, Any], top: int = 5) -> list[tuple[str, float]]:
    """Return the top features ranked by how much hiding them lowers the predicted class."""
    names = bundle.preprocess["features"]
    _, drops = occluded_drops(bundle, features, [[n] for n in names])
    order = np.argsort(-drops)[:top]
    return [(names[i], float(drops[i])) for i in order]


def sentence(pred: str, ranking: list[tuple[str, float]]) -> str:
    """Return one plain-English sentence describing an occlusion ranking."""
    useful = [n.replace("_", " ") for n, d in ranking if d > 0.01][:3]
    if not useful:
        return f"No single feature changes the {pred} verdict much; the decision is spread out."
    listed = useful[0] if len(useful) == 1 else ", ".join(useful[:-1]) + " and " + useful[-1]
    return (
        f"The model chose {pred} mostly because of {listed}; "
        "setting these to typical values lowers its confidence the most."
    )
