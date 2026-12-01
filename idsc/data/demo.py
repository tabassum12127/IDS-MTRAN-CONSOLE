"""A demo stand-in for IDS-Synth: random values in valid ranges and random labels.

It exists only to exercise code paths before the real dataset is added. Labels are random per
campaign; a few features are nudged by label (SHIFTS) so a demo model's outputs vary enough to
exercise alerts, novelty and explanations. Nothing trained or measured on it means anything, and
every page says so while it is in use.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from idsc.core.schema import CONTENT_FEATURES, FLAGS, KDD_FEATURES, PROTOCOLS

DEMO_SERVICES = [
    "http", "http_443", "smtp", "ftp", "ftp_data", "ssh", "telnet", "domain_u", "domain",
    "pop_3", "imap4", "ntp_u", "finger", "auth", "private", "eco_i", "ecr_i", "urp_i", "IRC",
    "other",
]  # fmt: skip
KNOWN_TYPES = {"dos": ["neptune", "smurf"], "probe": ["portsweep", "ipsweep"],
               "r2l": ["guess_passwd"], "u2r": ["buffer_overflow"]}  # fmt: skip
NOVEL_TYPES = {"dos": "apache2", "probe": "mscan", "r2l": "snmpguess", "u2r": "ps"}
SHIFTS = {
    "dos": {"serror_rate": 0.9, "dst_host_serror_rate": 0.9, "same_srv_rate": 0.95},
    "probe": {"diff_srv_rate": 0.9, "dst_host_diff_srv_rate": 0.9, "rerror_rate": 0.8},
    "r2l": {"num_failed_logins": 3, "hot": 4, "dst_host_same_src_port_rate": 0.9},
    "u2r": {"root_shell": 1, "num_file_creations": 5, "num_shells": 2},
}


def make_demo_dataset(
    n_campaigns: int = 120, per_campaign: int = 170, seed: int = 0
) -> pd.DataFrame:
    """Return a demo frame with the same columns as IDS-Synth."""
    rng = np.random.default_rng(seed)
    frames, t0 = [], pd.Timestamp("2026-11-01T08:00:00Z")
    cycle = [
        "normal",
        "dos",
        "normal",
        "probe",
        "normal",
        "r2l",
        "normal",
        "u2r",
        "normal",
        "normal",
    ]
    blocks = ["train"] * 4 + [
        "test",
        "train",
        "validation",
        "train",
        "test",
        "train",
        "train",
        "test",
    ]
    for g in range(n_campaigns):
        # Fixed cycles keep every class in every split; each test block's attacks alternate
        # between novel and known types, so all four novel types appear in test.
        family = cycle[g % len(cycle)]
        block = g // len(cycle)
        split = blocks[block % len(blocks)]
        novel = (
            family != "normal"
            and split == "test"
            and blocks[: block % len(blocks)].count("test") != 1
        )
        if family == "normal":
            attack_type = "normal"
        else:
            attack_type = NOVEL_TYPES[family] if novel else str(rng.choice(KNOWN_TYPES[family]))
        n = per_campaign
        f = pd.DataFrame(_random_features(rng, n))
        nudged = rng.random(n) < 0.6  # only some rows, so the classes still overlap
        for col, value in SHIFTS.get(family, {}).items():
            f.loc[nudged, col] = value
        f["family"] = family
        f["attack_type"] = attack_type
        f["scenario"] = f"demo-{g}"
        f["split"] = split
        f["novel_attack"] = int(novel)
        f["label_noise"] = 0
        f["group_id"] = g
        f["src_host"] = [f"10.0.{rng.integers(0, 4)}.{rng.integers(2, 250)}" for _ in range(n)]
        f["dst_host"] = [f"10.0.9.{rng.integers(2, 40)}" for _ in range(n)]
        f["src_port"] = rng.integers(1024, 65535, n)
        start = t0 + pd.Timedelta(minutes=10 * g)
        f["timestamp"] = start + pd.to_timedelta(np.sort(rng.uniform(0, 590, n)), unit="s")
        f["is_attack"] = int(family != "normal")
        frames.append(f)
    df = pd.concat(frames, ignore_index=True)
    df["record_id"] = np.arange(len(df))
    df["timestamp"] = df["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return df


def _random_features(rng: np.random.Generator, n: int) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    for name in KDD_FEATURES:
        if name == "protocol_type":
            out[name] = rng.choice(PROTOCOLS, n)
        elif name == "service":
            out[name] = rng.choice(DEMO_SERVICES, n)
        elif name == "flag":
            out[name] = rng.choice(FLAGS, n)
        elif name.endswith("_rate"):
            out[name] = rng.uniform(0, 1, n).round(2)
        elif name in ("src_bytes", "dst_bytes"):
            out[name] = rng.lognormal(5, 2, n).astype(int)
        elif name == "duration":
            out[name] = rng.exponential(30, n).astype(int)
        elif name in ("count", "srv_count"):
            out[name] = rng.integers(0, 512, n)
        elif name in ("dst_host_count", "dst_host_srv_count"):
            out[name] = rng.integers(0, 256, n)
        elif name in CONTENT_FEATURES and name.startswith("num_"):
            out[name] = rng.poisson(0.2, n)
        else:  # binary flags and small counters
            out[name] = (rng.random(n) < 0.05).astype(int)
    return out
