"""The runner: one worker thread moves events from a source through a bounded queue to scoring.

The worker never touches Streamlit. Pages read results from the store.
"""

from __future__ import annotations

import statistics
import threading
import time
from collections import deque
from typing import Protocol

from idsc.core.schema import Event, get_logger
from idsc.service.pipeline import Pipeline
from idsc.service.settings import Settings

log = get_logger("runner")


class Source(Protocol):
    """Anything that hands out due events: replay, PCAP, recorded or live tail."""

    def poll(self, vclock: float) -> list[Event]: ...

    @property
    def done(self) -> bool: ...


class Runner:
    """Owns the worker thread, the stop event and the bounded queue."""

    def __init__(self, pipeline: Pipeline, settings: Settings) -> None:
        self.pipeline = pipeline
        self.settings = settings
        self.queue: deque[Event] = deque()
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.source: Source | None = None
        self.source_name = ""
        self.speed = 1.0
        self.error: str | None = None
        self.reset_counts()

    def reset_counts(self) -> None:
        """Zero the counters shown in the KPI strip."""
        self.scored = self.alerts = self.unfamiliar = self.skipped = 0
        self.correct = self.labelled = 0
        self.rate_log: deque[tuple[float, int]] = deque(maxlen=200)
        self.latency_log: deque[float] = deque(maxlen=500)
        self.score_log: deque[float] = deque(maxlen=300)
        self.vclock = 0.0
        self.last_tick = time.monotonic()
        self.first_queued: float | None = None

    @property
    def running(self) -> bool:
        """Return True while the worker thread is alive."""
        return self.thread is not None and self.thread.is_alive()

    @property
    def state(self) -> str:
        """Return running, finished, stopped, error or idle."""
        if self.error:
            return "error"
        if self.running:
            return "running"
        if self.source is not None:
            return "finished" if self.source.done and not self.queue else "stopped"
        return "idle"

    def submit(self, events: list[Event]) -> None:
        """Queue events; when full, drop the oldest and count them as skipped."""
        now = time.time()
        with self.lock:
            for e in events:
                if len(self.queue) >= self.settings.queue_max:
                    self.queue.popleft()
                    self.skipped += 1
                e.received_at = now
                self.queue.append(e)
            if self.first_queued is None and self.queue:
                self.first_queued = time.monotonic()

    def run_once(self, flush: bool = False) -> int:
        """Pull due events and score at most one batch; return how many were scored."""
        now = time.monotonic()
        self.vclock += (now - self.last_tick) * self.speed
        self.last_tick = now
        if self.source is not None:
            paced = getattr(self.source, "paced", False)
            self.submit(self.source.poll(self.vclock if paced else float("inf")))
        size = self.settings.batch_max
        with self.lock:
            waited = self.first_queued is not None
            waited = waited and now - self.first_queued >= self.settings.batch_wait_s
            idle_source = self.source is None or self.source.done
            if not self.queue or not (flush or waited or idle_source or len(self.queue) >= size):
                return 0
            batch = [self.queue.popleft() for _ in range(min(size, len(self.queue)))]
            self.first_queued = time.monotonic() if self.queue else None
        preds = self.pipeline.process(batch)
        self.scored += len(preds)
        self.alerts += sum("alert" in p.flags for p in preds)
        self.unfamiliar += sum("novel" in p.flags for p in preds)
        for e, p in zip(batch, preds, strict=True):
            self.latency_log.append(p.latency_ms)
            self.score_log.append(p.attack_score)
            if e.label is not None and e.source_kind != "range":  # simulated: never accuracy
                self.labelled += 1
                self.correct += int(e.label == p.pred)
        self.rate_log.append((time.monotonic(), len(preds)))
        return len(preds)

    def _work(self) -> None:
        try:
            while not self.stop_event.is_set():
                if not self.run_once():
                    if self.source is not None and self.source.done and not self.queue:
                        break
                    time.sleep(0.01)
        except Exception as e:  # surface any failure on the page instead of dying silently
            log.exception("runner stopped")
            self.error = str(e)

    def start(self, source: Source, name: str, speed: float = 1.0) -> None:
        """Start the worker on a new source, clearing previous counts."""
        self.stop()
        self.source, self.source_name, self.speed, self.error = source, name, speed, None
        self.reset_counts()
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._work, name="idsc-runner", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        """Stop the worker and wait for it to finish its current batch."""
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join(timeout=2)

    def events_per_second(self, window_s: float = 5.0) -> float:
        """Return the scoring rate over the last few seconds."""
        cutoff = time.monotonic() - window_s
        return sum(n for t, n in self.rate_log if t >= cutoff) / window_s

    def median_latency_ms(self) -> float | None:
        """Return the median model latency per event, or None before any scoring."""
        return statistics.median(self.latency_log) if self.latency_log else None
