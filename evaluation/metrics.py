"""Evaluation metrics with 95% intervals from resampling whole campaigns."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from idsc.core.schema import CLASSES

NORMAL = CLASSES.index("normal")


def confusion(y: np.ndarray, p: np.ndarray, k: int = len(CLASSES)) -> np.ndarray:
    """Return a k by k confusion matrix; rows are true classes."""
    return np.bincount(y * k + p, minlength=k * k).reshape(k, k)


def recall_per_class(y: np.ndarray, p: np.ndarray) -> list[float | None]:
    """Return recall for each class, or None where the class is absent."""
    cm = confusion(y, p)
    return [float(cm[i, i] / cm[i].sum()) if cm[i].sum() else None for i in range(len(CLASSES))]


def macro_f1(y: np.ndarray, p: np.ndarray) -> float:
    """Return the F1 score averaged over classes present in the truth."""
    cm = confusion(y, p)
    scores = []
    for i in range(len(CLASSES)):
        if cm[i].sum() == 0:
            continue
        precision = cm[i, i] / cm[:, i].sum() if cm[:, i].sum() else 0.0
        recall = cm[i, i] / cm[i].sum()
        scores.append(
            0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
        )
    return float(np.mean(scores))


def accuracy(y: np.ndarray, p: np.ndarray) -> float:
    """Return the share of correct predictions."""
    return float(np.mean(y == p))


def far_at_detection(
    attack_score: np.ndarray, is_attack: np.ndarray, detection: float = 0.95
) -> float:
    """Return the false alarm rate on normal records at the threshold catching 95% of attacks."""
    if not is_attack.any() or is_attack.all():
        return float("nan")
    threshold = np.quantile(attack_score[is_attack], 1 - detection)
    return float(np.mean(attack_score[~is_attack] >= threshold))


def reliability(probs: np.ndarray, y: np.ndarray, bins: int = 10) -> list[dict[str, float]]:
    """Return confidence against accuracy per bin, for a reliability diagram."""
    conf, correct = probs.max(1), probs.argmax(1) == y
    which = np.minimum((conf * bins).astype(int), bins - 1)
    out = []
    for b in range(bins):
        m = which == b
        if m.any():
            out.append(
                {
                    "confidence": float(conf[m].mean()),
                    "accuracy": float(correct[m].mean()),
                    "count": int(m.sum()),
                }
            )
    return out


def group_interval(
    metric: Callable[[np.ndarray], float], groups: np.ndarray, rounds: int = 200, seed: int = 0
) -> list[float | None]:
    """Return a 95% interval by resampling whole campaigns (group_id) with replacement."""
    rng = np.random.default_rng(seed)
    ids = np.unique(groups)
    members = {g: np.flatnonzero(groups == g) for g in ids}
    values = []
    for _ in range(rounds):
        idx = np.concatenate([members[g] for g in rng.choice(ids, len(ids))])
        v = metric(idx)
        if not np.isnan(v):
            values.append(v)
    if not values:
        return [None, None]
    return [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))]


def _finite(v: float) -> float | None:
    return None if np.isnan(v) else v  # JSON has no NaN; None means "no such records"


def summarise(
    probs: np.ndarray, y: np.ndarray, groups: np.ndarray, novel: np.ndarray
) -> dict[str, Any]:
    """Return the full test report for one model: point values plus campaign intervals."""
    p = probs.argmax(1)
    score = 1.0 - probs[:, NORMAL]
    is_attack = y != NORMAL
    flagged = p != NORMAL

    def novel_recall(idx: np.ndarray) -> float:
        m = is_attack[idx] & novel[idx]
        return float(flagged[idx][m].mean()) if m.any() else float("nan")

    def known_recall(idx: np.ndarray) -> float:
        m = is_attack[idx] & ~novel[idx]
        return float(flagged[idx][m].mean()) if m.any() else float("nan")

    point = {
        "accuracy": lambda i: accuracy(y[i], p[i]),
        "macro_f1": lambda i: macro_f1(y[i], p[i]),
        "far_at_95_detection": lambda i: far_at_detection(score[i], is_attack[i]),
        "recall_novel_attacks": novel_recall,
        "recall_known_attacks": known_recall,
    }
    every = np.arange(len(y))
    out: dict[str, Any] = {
        name: {"value": _finite(fn(every)), "ci95": group_interval(fn, groups)}
        for name, fn in point.items()
    }
    out["recall_per_class"] = dict(zip(CLASSES, recall_per_class(y, p), strict=True))
    out["confusion"] = confusion(y, p).tolist()
    out["reliability"] = reliability(probs, y)
    out["records"] = int(len(y))
    return out


def expected_calibration_error(probs: np.ndarray, y: np.ndarray, bins: int = 15) -> float:
    """Return the gap between confidence and accuracy, averaged over equal-width bins."""
    conf, correct = probs.max(1), probs.argmax(1) == y
    which = np.minimum((conf * bins).astype(int), bins - 1)
    total = 0.0
    for b in range(bins):
        m = which == b
        if m.any():
            total += m.mean() * abs(conf[m].mean() - correct[m].mean())
    return float(total)
