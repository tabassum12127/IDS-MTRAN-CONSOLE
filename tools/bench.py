"""Benchmark event-to-store latency and throughput at a steady rate, and the app's memory.

python -m tools.bench --rate 50 --seconds 30

Writes reports/bench.json. Target: p95 event-to-store latency under 2 seconds at 50 events
per second, and peak memory under 512 MB (the Render free tier).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import platform
import resource
import sys
import time
import uuid
from pathlib import Path

import numpy as np

from idsc.core.bundle import list_bundles, load_bundle
from idsc.core.schema import Event
from idsc.service.pipeline import Pipeline, replay_source
from idsc.service.runner import Runner
from idsc.service.settings import Settings
from idsc.store.sqlite import Store


class RateSource:
    """Hand out copies of template events at a fixed real-time rate."""

    paced = False

    def __init__(self, templates: list[Event], rate: float, seconds: float) -> None:
        self.templates, self.rate, self.total = templates, rate, int(rate * seconds)
        self.sent, self.start = 0, time.monotonic()

    def poll(self, vclock: float) -> list[Event]:
        due = min(int((time.monotonic() - self.start) * self.rate), self.total)
        out = []
        while self.sent < due:
            t = self.templates[self.sent % len(self.templates)]
            out.append(dataclasses.replace(t, event_id=str(uuid.uuid4())))
            self.sent += 1
        return out

    @property
    def done(self) -> bool:
        return self.sent >= self.total


def peak_rss_mb() -> float:
    """Return this process's peak resident memory in MB."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 2**20 if sys.platform == "darwin" else peak / 1024  # bytes on macOS, KB on Linux


def main(argv: list[str] | None = None) -> dict:
    """Run the benchmark and write reports/bench.json."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rate", type=float, default=50.0)
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--out", type=Path, default=Path("reports/bench.json"))
    args = ap.parse_args(argv)

    settings = Settings.from_env()
    paths = [p for p in list_bundles(settings.models_dir) if p.name.startswith("lite28")]
    path = sorted(paths, key=lambda p: (p.name.endswith("-demo"), p.name))[0]
    bundle = load_bundle(path)
    store = Store(store_max=settings.store_max)
    runner = Runner(Pipeline(bundle, store), settings)
    templates = [e for _, e in replay_source(settings, "live28").items[:2000]]
    source = RateSource(templates, args.rate, args.seconds)
    started = time.monotonic()
    runner.start(source, "bench")
    runner.thread.join(timeout=args.seconds + 30)
    elapsed = time.monotonic() - started
    lat = np.array(store.latencies(n=10**9))

    # Memory of the whole app: render every page through Streamlit in this same process.
    from tools.smoke import PAGES, run_page

    for page in PAGES:
        run_page(page, fill=True)

    report = {
        "bundle": bundle.id,
        "demo": bundle.demo,
        "target_rate_eps": args.rate,
        "seconds": args.seconds,
        "events_scored": runner.scored,
        "events_skipped": runner.skipped,
        "throughput_eps": runner.scored / elapsed,
        "event_to_store_latency_s": {
            "p50": float(np.percentile(lat, 50)),
            "p95": float(np.percentile(lat, 95)),
            "max": float(lat.max()),
        },
        "p95_target_s": 2.0,
        "p95_met": bool(np.percentile(lat, 95) < 2.0),
        "median_model_latency_ms": runner.median_latency_ms(),
        "peak_memory_mb": peak_rss_mb(),
        "memory_target_mb": 512,
        "memory_method": "peak resident memory of one process that ran the benchmark and rendered every page with Streamlit AppTest",
        "machine": f"{platform.system()} {platform.machine()}, Python {platform.python_version()}",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    report["memory_met"] = report["peak_memory_mb"] < 512
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))
    return report


if __name__ == "__main__":
    main()
