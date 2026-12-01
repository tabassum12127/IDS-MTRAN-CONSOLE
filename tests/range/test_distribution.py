"""Range window features look like IDS-Synth's, scenario by scenario (median within the
dataset's 5th to 95th percentile). Runs only where the dataset is present."""

import json
import time

import numpy as np
import pytest

from idsc.data.loader import DEFAULT_PATH
from idsc.service.range_hub import RangeHub, catalogue

FEATURES = (
    "count", "srv_count", "serror_rate", "rerror_rate", "same_srv_rate", "dst_host_count",
    "dst_host_srv_count", "dst_host_serror_rate", "dst_host_rerror_rate",
    "dst_host_srv_diff_host_rate",
)  # fmt: skip
STEALTH = {"dos": "low", "probe": "medium", "r2l": "low", "u2r": "low"}
# Median rows per campaign in IDS-Synth (ATTACK_PLAN in the generator). Each test campaign
# runs 10 s at the intensity whose event count comes closest, so campaigns are comparable.
MEDIAN_ROWS = {
    "syn_flood": 350, "icmp_reflection": 300, "ping_flood": 150, "udp_flood": 250,
    "http_flood": 350, "slow_dos": 100, "fragment_attack": 70, "ntp_amplification": 180,
    "port_scan": 300, "host_sweep": 150, "service_enum": 100, "slow_scan": 70,
    "fin_xmas_scan": 150, "credential_bruteforce": 220, "ftp_abuse": 40, "web_exploit": 90,
    "http_form_bruteforce": 120, "privilege_escalation": 7, "rootkit_install": 4,
    "http_tunnel": 4,
}  # fmt: skip


def intensity_for(scenario: str) -> int:
    rows = MEDIAN_ROWS[scenario]
    return min(catalogue.INTENSITY_EPS, key=lambda i: abs(catalogue.INTENSITY_EPS[i] * 10 - rows))


@pytest.fixture(scope="module")
def dataset():
    if not DEFAULT_PATH.exists():
        pytest.skip("IDS-Synth not in reference/ids_synth/")
    import pandas as pd

    return pd.read_csv(DEFAULT_PATH)


def range_rows(bundle, scenario: str) -> list[dict]:
    s = catalogue.CATALOGUE[scenario]
    intensity, stealth = intensity_for(scenario), STEALTH[s.family]
    hub = RangeHub({"network": bundle}, seed=11, threaded=False)
    hub.admin_configured, hub.config.mode = True, "open"
    rows = []
    for rep in range(6):
        hub.sim_t += 30  # campaigns in the data rarely overlap on one host
        red = hub.join(f"t{rep}", f"tester{rep}", "")
        target = s.targets[rep % len(s.targets)]  # the generator picks a random victim
        hub.launch(red, {"scenario": scenario, "target": target, "intensity": intensity,
                         "duration_s": 10, "stealth": stealth if s.stealth else "low"})  # fmt: skip
        now = hub.last_tick = time.monotonic()
        for i in range(1, 102):
            hub.tick(now + i * 0.1)
    for r in hub.store.recent(20000):
        if r["source_id"].startswith("tester"):
            rows.append(json.loads(r["features"]))
    return rows


@pytest.mark.parametrize("scenario", list(catalogue.CATALOGUE))
def test_window_features_match_ids_synth(dataset, lite_bundle, scenario):
    rows = range_rows(lite_bundle, scenario)
    data = dataset[dataset["attack_type"] == scenario]
    assert len(rows) > 100 and len(data) > 100
    off = []
    for f in FEATURES:
        lo, hi = np.percentile(data[f], [5, 95])
        slack = 0.02 if f.endswith("rate") else 1
        got = float(np.median([r[f] for r in rows]))
        if not lo - slack <= got <= hi + slack:
            off.append(f"{f}: range median {got:g}, IDS-Synth 5-95% [{lo:g}, {hi:g}]")
    assert not off, "\n".join(off)
