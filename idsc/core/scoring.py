"""Score a batch of events with a bundle and return calibrated predictions."""

from __future__ import annotations

import time

import numpy as np

from idsc.core.bundle import Bundle
from idsc.core.calibration import softmax
from idsc.core.novelty import novelty_scores
from idsc.core.preprocess import transform
from idsc.core.schema import Event, Prediction

DEFAULT_ALERT_THRESHOLD = 0.5


def predict_proba(bundle: Bundle, rows: list[dict]) -> np.ndarray:
    """Return calibrated class probabilities for feature dictionaries."""
    x = transform(bundle.preprocess, rows)
    return softmax(bundle.logits(x), bundle.calibration["temperature"])


def score(
    bundle: Bundle, events: list[Event], alert_threshold: float = DEFAULT_ALERT_THRESHOLD
) -> list[Prediction]:
    """Score events in one ONNX call and attach alert and novelty flags."""
    if not events:
        return []
    start = time.perf_counter()
    probs = predict_proba(bundle, [e.features for e in events])
    latency = (time.perf_counter() - start) * 1000 / len(events)
    normal = bundle.classes.index("normal")
    novelty = novelty_scores(probs)
    novelty_threshold = bundle.calibration["novelty_threshold"]
    out = []
    for e, p, nov in zip(events, probs, novelty, strict=True):
        attack = float(1.0 - p[normal])
        flags = (["alert"] if attack >= alert_threshold else []) + (
            ["novel"] if nov > novelty_threshold else []
        )
        out.append(
            Prediction(
                event_id=e.event_id,
                model=bundle.id,
                probs={c: float(v) for c, v in zip(bundle.classes, p, strict=True)},
                pred=bundle.classes[int(p.argmax())],
                attack_score=attack,
                novelty_score=float(nov),
                flags=flags,
                latency_ms=latency,
            )
        )
    return out
