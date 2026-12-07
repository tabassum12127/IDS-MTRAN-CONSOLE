"""How far a real live recording sits from the training data. Shift, not accuracy.

python -m evaluation.live_shift     # writes reports/live_shift.json

Reads sample_data/recorded_session.jsonl, made by the live sensor on the team's own computer.
There are no true labels for live traffic, so this measures shift only: PSI (population
stability index) per feature against the training reference, the share flagged unfamiliar,
the share at or above the default alert threshold, the share of service "other" and the top
services. A recording whose sidecar recorded_session.meta.json says "demo": true is skipped.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

from idsc.core.bundle import list_bundles, load_bundle
from idsc.core.schema import Event, IdscError
from idsc.core.scoring import DEFAULT_ALERT_THRESHOLD, score
from idsc.service.pipeline import drift_rows

RECORDING = Path("sample_data/recorded_session.jsonl")
OUT = Path("reports/live_shift.json")
CAVEAT = "There is no ground truth for live traffic, so these are shift measurements, not accuracy."


def skip_reason(path: Path) -> str | None:
    """Return why the recording cannot be used, or None if it is a real recording."""
    if not path.exists():
        return f"No recording at {path}. Record one with the live sensor (SETUP.md)."
    meta = path.with_name(path.stem + ".meta.json")
    if meta.exists() and json.loads(meta.read_text()).get("demo", False):
        return f"{path} is marked demo in {meta.name}; a shift report needs a real recording."
    return None


def trained_lite(models: Path):
    paths = [p for p in list_bundles(models) if p.name.startswith("lite28")]
    if not paths:
        raise IdscError(f"No lite28 bundle under {models}")
    return load_bundle(sorted(paths, key=lambda p: (p.name.endswith("-demo"), p.name))[0])


def measure(events: list[Event], bundle) -> dict:
    """Return the shift figures for scored live events."""
    preds = score(bundle, events, DEFAULT_ALERT_THRESHOLD)
    feats = [e.features for e in events]
    services = Counter(f["service"] for f in feats)
    n = len(events)
    return {
        "bundle": bundle.id,
        "bundle_demo": bundle.demo,
        "events": n,
        "psi_training": {
            r["feature"]: round(r["psi_training"], 4)
            for r in drift_rows(bundle, feats, None, top=10**6)
        },  # fmt: skip
        "share_unfamiliar": sum("novel" in p.flags for p in preds) / n,
        "share_above_default_threshold": sum(
            p.attack_score >= DEFAULT_ALERT_THRESHOLD for p in preds
        )
        / n,
        "default_threshold": DEFAULT_ALERT_THRESHOLD,
        "share_other_service": services.get("other", 0) / n,
        "top_services": {k: v / n for k, v in services.most_common(5)},
        "caveat": CAVEAT,
    }


def main(path: Path = RECORDING, out: Path = OUT, models: Path = Path("models")) -> dict | None:
    """Write the report and return it, or print why not and return None."""
    reason = skip_reason(path)
    if reason is None:
        lines = [x for x in path.read_text().splitlines() if x.strip()]
        events = [Event.from_json(json.loads(x)) for x in lines]
        events = [e for e in events if e.source_kind == "live" and e.feature_set == "live28"]
        reason = None if events else f"{path} holds no live28 events from the live sensor."
    if reason:
        print(f"Skipped: {reason}")
        return None
    report = {**measure(events, trained_lite(models)), "recording": str(path),
              "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}  # fmt: skip
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n")
    print(f"Wrote {out}: {report['events']:,} events, largest PSI "
          f"{max(report['psi_training'].values(), default=0):.2f}.")  # fmt: skip
    return report


if __name__ == "__main__":
    main()  # a skip is not a failure: it prints its reason
