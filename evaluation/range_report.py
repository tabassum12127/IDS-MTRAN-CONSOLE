"""Run every Range scenario headless and write reports/range_detection.json.

python -m evaluation.range_report --runs 3

Each scenario runs at default settings (intensity 3, 20 seconds, low stealth) several times
with each sensor: network (lite28, headers only) and network and host (full41). The simulator
shares its behaviour definitions with the training data, so these rates are upper bounds and
never real-world accuracy. Range results are never used to tune or select a model.
"""

from __future__ import annotations

import argparse
import copy
import json
import time
from pathlib import Path

import numpy as np

from idsc.auth.roles import Actor
from idsc.core.bundle import list_bundles, load_bundle
from idsc.core.schema import get_logger

log = get_logger("range-report")
CAVEAT = (
    "Simulator check: the Range shares its behaviour definitions with the IDS-Synth training "
    "data, so these detection rates are upper bounds and never real-world accuracy."
)
DEFAULTS = {"intensity": 3, "duration_s": 20, "stealth": "low"}


def _preferred(prefix: str) -> Path | None:
    paths = [p for p in list_bundles("models") if p.name.startswith(prefix)]
    return sorted(paths, key=lambda p: (p.name.endswith("-demo"), p.name))[0] if paths else None


def main(argv: list[str] | None = None) -> dict:
    from idsc.service.range_hub import RangeHub, catalogue

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--out", type=Path, default=Path("reports/range_detection.json"))
    args = ap.parse_args(argv)
    bundles = {s: load_bundle(p) for s, prefix in (("network", "lite28"), ("network_host", "full41"))
               if (p := _preferred(prefix))}  # fmt: skip
    hub = RangeHub(bundles, seed=7, threaded=False)
    hub.admin_configured, hub.config.mode = True, "open"
    hub.signups.limit = 10**6  # one headless client joins many times
    admin = Actor("admin", "report", "report")
    world = (copy.deepcopy(hub.engine), list(hub.pending), hub.sim_t)
    out: dict = {}
    for sid, s in catalogue.CATALOGUE.items():
        out[sid] = {}
        for sensor in bundles:
            hub.set_config(admin, sensor=sensor, background_eps=8.0)
            rates, firsts, unfamiliar, sent = [], [], [], 0
            for run in range(args.runs):
                hub.engine, hub.pending, hub.sim_t = (
                    copy.deepcopy(world[0]),
                    list(world[1]),
                    world[2],
                )
                hub.attackers.clear()
                red = hub.join(f"r{run}", f"report{run}", "")
                hub.launch(red, {"scenario": sid, "target": s.targets[0], **DEFAULTS})
                hub.last_watch = time.monotonic() + 1e6  # keep the office background running
                now = hub.last_tick = time.monotonic()
                steps = int(DEFAULTS["duration_s"] / 0.1) + 2
                for i in range(1, steps):
                    hub.tick(now + i * 0.1)
                c = hub.finished[-1].stats(now + steps * 0.1)
                sent += c["sent"]
                rates.append(c["detected_share"] or 0.0)
                unfamiliar.append(c["unfamiliar"] / c["sent"] if c["sent"] else 0.0)
                if c["first_detection_s"] is not None:
                    firsts.append(c["first_detection_s"])
            out[sid][sensor] = {
                "model": bundles[sensor].id,
                "detection_rate": float(np.mean(rates)),
                "detection_rate_runs": [round(r, 4) for r in rates],
                "time_to_first_detection_s": float(np.median(firsts)) if firsts else None,
                "runs_with_a_detection": len(firsts),
                "unfamiliar_rate": float(np.mean(unfamiliar)),
                "events": sent,
            }
            log.info("%s %s detection %.2f", sid, sensor, out[sid][sensor]["detection_rate"])
    report = {
        "caveat": CAVEAT,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "settings": DEFAULTS | {"background_eps": 8.0, "scale": hub.config.scale},
        "runs_per_scenario": args.runs,
        "demo": any(b.demo for b in bundles.values()),
        "scenarios": out,
        "unseen": list(catalogue.UNSEEN),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + "\n")
    return report


if __name__ == "__main__":
    main()
