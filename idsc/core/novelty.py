"""Novelty: flag records the model is unsure about, so unfamiliar traffic is visible."""

from __future__ import annotations

import numpy as np


def novelty_scores(probs: np.ndarray) -> np.ndarray:
    """Return 1 minus the largest calibrated class probability for each row."""
    return 1.0 - np.asarray(probs).max(axis=1)


def fit_novelty_threshold(known_scores: np.ndarray, quantile: float = 95.0) -> float:
    """Return the score above which at most 5 percent of known validation records lie."""
    return float(np.percentile(known_scores, quantile))
