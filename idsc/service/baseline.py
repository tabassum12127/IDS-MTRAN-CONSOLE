"""Baseline recording: learn what this network's normal looks like, then set the alert threshold."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from idsc.core.drift import build_reference
from idsc.core.schema import CATEGORICAL, Event, Prediction

THRESHOLD_PERCENTILE = 99.9


@dataclass
class BaselineResult:
    """What a finished baseline produced."""

    threshold: float
    records: int
    alerts_at_old_threshold: int
    reference: dict[str, Any]
    finished_at: float


@dataclass
class BaselineRecorder:
    """Collect attack scores and feature values for a fixed period."""

    minutes: float
    min_records: int
    old_threshold: float
    started_at: float = field(default_factory=time.time)
    scores: list[float] = field(default_factory=list)
    values: dict[str, list[Any]] = field(default_factory=dict)

    def add(self, events: list[Event], preds: list[Prediction]) -> None:
        """Record one scored batch. Range events are simulated and never shape a baseline."""
        kept = [(e, p) for e, p in zip(events, preds, strict=True) if e.source_kind != "range"]
        self.scores += [p.attack_score for _, p in kept]
        for e, _ in kept:
            for k, v in e.features.items():
                self.values.setdefault(k, []).append(v)

    def progress(self, now: float | None = None) -> float:
        """Return progress from 0 to 1, limited by both time and record count."""
        span = self.minutes * 60
        elapsed = ((now or time.time()) - self.started_at) / span if span > 0 else 1.0
        return min(elapsed, len(self.scores) / self.min_records, 1.0)

    def finish(self) -> BaselineResult:
        """Return the new threshold and the per-feature reference from what was recorded."""
        scores = np.asarray(self.scores)
        return BaselineResult(
            threshold=float(np.percentile(scores, THRESHOLD_PERCENTILE)),
            records=len(scores),
            alerts_at_old_threshold=int(np.sum(scores >= self.old_threshold)),
            reference={k: build_reference(v, k in CATEGORICAL) for k, v in self.values.items()},
            finished_at=time.time(),
        )
