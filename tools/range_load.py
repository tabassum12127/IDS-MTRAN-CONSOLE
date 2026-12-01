"""Load test of the Range hub: 25 red teamers flooding for 60 seconds at the global cap.

python -m tools.range_load --players 25 --seconds 60

Runs the real hub thread with the preferred bundles, measures event-to-store latency, peak
memory and leftover threads, and writes reports/range_load.json. Targets: p95 under 2 s,
memory under 512 MB, no thread left after close().
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import threading
import time
from pathlib import Path

import numpy as np

from idsc.auth.roles import Actor
from idsc.core.bundle import list_bundles, load_bundle
from idsc.service.range_hub import RangeHub, catalogue

SCENARIOS = list(catalogue.CATALOGUE)


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--players", type=int, default=25)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--out", type=Path, default=Path("reports/range_load.json"))
    args = ap.parse_args(argv)
    before = {t.name for t in threading.enumerate()}
    paths = sorted(list_bundles("models"), key=lambda p: (p.name.endswith("-demo"), p.name))
    bundles = {"network": load_bundle(next(p for p in paths if p.name.startswith("lite28")))}
    hub = RangeHub(bundles, seed=3)
    hub.admin_configured, hub.config.mode = True, "open"
    admin = Actor("admin", "load", "admin")
    players = [hub.join(f"tok{i}", f"load{i:02d}", "") for i in range(args.players)]
    hub.watch(admin)
    started = time.monotonic()
    for i, p in enumerate(players):  # a mix of scenarios, all at the top intensity
        s = catalogue.CATALOGUE[SCENARIOS[i % len(SCENARIOS)]]
        hub.launch(p, {"scenario": s.id, "target": s.targets[0], "intensity": 5,
                       "duration_s": min(args.seconds, 60), "stealth": "low"})  # fmt: skip
    lat, eps = [], []
    seen = 0
    while time.monotonic() - started < args.seconds:
        time.sleep(1.0)
        hub.watch(admin)
        rows = hub.events_since(admin, seen, 20000)
        if rows:
            seen = rows[-1]["seq"]
        eps.append(len(rows))
        lat += hub.store.latencies(len(rows)) if rows else []
    status = hub.status(admin)
    hub.close()
    time.sleep(0.3)
    leftover = sorted({t.name for t in threading.enumerate()} - before - {"MainThread"})
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        2**20 if sys.platform == "darwin" else 2**10
    )
    p95 = float(np.percentile(lat, 95)) if lat else None
    report = {
        "players": args.players, "seconds": args.seconds, "global_cap_eps": hub.config.global_eps,
        "bundle": bundles["network"].id, "events_stored_per_second_median": float(np.median(eps)),
        "events_skipped": status["skipped"], "busy_notice_shown": status["busy"],
        "p95_event_to_store_s": p95, "p95_met": p95 is not None and p95 < 2.0,
        "peak_memory_mb": round(peak, 1), "memory_met": peak < 512,
        "leftover_threads": leftover, "threads_met": not any(t.startswith("idsc-range") for t in leftover),
        "median_tick_ms": status["tick_ms"],
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }  # fmt: skip
    args.out.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))
    return report


if __name__ == "__main__":
    main()
