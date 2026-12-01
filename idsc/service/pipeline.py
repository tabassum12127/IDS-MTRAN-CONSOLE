"""The pipeline: score a batch, store it, feed the baseline; plus drift tracking."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from idsc.core.bundle import Bundle
from idsc.core.drift import MAJOR, psi
from idsc.core.schema import Event, Prediction
from idsc.core.scoring import DEFAULT_ALERT_THRESHOLD, score
from idsc.service.baseline import BaselineRecorder, BaselineResult
from idsc.service.settings import Settings
from idsc.store.sqlite import Store
from idsc.streams.live import TailSource, load_recorded
from idsc.streams.pcap import PcapSummary, pcap_to_events
from idsc.streams.privacy import load_key
from idsc.streams.replay import PacedSource, load_replay, pace


@dataclass
class Pipeline:
    """Everything that happens to a batch after it leaves the queue."""

    bundle: Bundle
    store: Store
    threshold: float = DEFAULT_ALERT_THRESHOLD
    recorder: BaselineRecorder | None = None
    baseline: BaselineResult | None = None

    def process(self, events: list[Event]) -> list[Prediction]:
        """Score events, store the results and feed any baseline in progress."""
        preds = score(self.bundle, events, self.threshold)
        self.store.add(events, preds)
        if self.recorder:
            self.recorder.add(events, preds)
        return preds

    def finish_baseline(self) -> BaselineResult:
        """Close the recording and adopt its threshold."""
        assert self.recorder is not None
        self.baseline = self.recorder.finish()
        self.threshold = self.baseline.threshold
        self.recorder = None
        return self.baseline


def drift_rows(
    bundle: Bundle, recent: list[dict[str, Any]], baseline: BaselineResult | None, top: int = 10
) -> list[dict[str, Any]]:
    """Return the top features by PSI against training and, if recorded, the baseline."""
    rows = []
    for name, ref in bundle.reference["features"].items():
        values = [r[name] for r in recent if name in r]
        if not values:
            continue
        row = {"feature": name, "psi_training": psi(ref, values), "psi_baseline": None}
        if baseline and name in baseline.reference:
            row["psi_baseline"] = psi(baseline.reference[name], values)
        rows.append(row)
    rows.sort(key=lambda r: -max(r["psi_training"], r["psi_baseline"] or 0))
    return rows[:top]


@dataclass
class DriftWatch:
    """Raise a warning only when the largest PSI stays above 0.25 for the sustain period."""

    sustain_s: float
    above_since: float | None = None
    history: list[tuple[float, float]] = field(default_factory=list)

    def update(self, largest: float, now: float | None = None) -> bool:
        """Record the latest largest PSI and return True if the warning should show."""
        now = now or time.time()
        self.history = [*self.history[-299:], (now, largest)]
        if largest <= MAJOR:
            self.above_since = None
            return False
        self.above_since = self.above_since or now
        return now - self.above_since >= self.sustain_s


def replay_source(settings: Settings, feature_set: str) -> PacedSource:
    """Return the labelled replay sample as a paced source."""
    return load_replay(settings.replay_path, feature_set, load_key())


def recorded_source(settings: Settings) -> PacedSource:
    """Return the recorded live session as a paced source."""
    return load_recorded(settings.recorded_path)


def live_source(settings: Settings) -> TailSource:
    """Return a source that tails the capture helper's output file."""
    return TailSource(settings.live_path)


def pcap_source(
    settings: Settings, bundle: Bundle, data: bytes, name: str, progress=None
) -> tuple[PacedSource, PcapSummary]:
    """Parse an uploaded capture with the bundle's service names; return it paced."""
    vocab = bundle.preprocess["categorical"]["service"]
    events, summary = pcap_to_events(
        data, load_key(), vocab, name, settings.pcap_max_mb * 2**20, settings.pcap_max_packets,
        progress,
    )  # fmt: skip
    return pace(events), summary
