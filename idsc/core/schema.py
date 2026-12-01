"""Shared contracts: the event and prediction records, feature names and the error type."""

from __future__ import annotations

import logging
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

EVENT_SCHEMA = "ids-event/1"
SOURCE_KINDS = ("replay", "pcap", "recorded", "live", "range")
META_KEYS = ("attacker", "scenario", "target", "sim_scale")
CLASSES = ["normal", "dos", "probe", "r2l", "u2r"]
CATEGORICAL = ["protocol_type", "service", "flag"]
PROTOCOLS = ["tcp", "udp", "icmp"]
FLAGS = ["SF", "S0", "S1", "S2", "S3", "REJ", "RSTO", "RSTOS0", "RSTR", "SH", "OTH"]

# The 41 KDD feature names in dataset column order. This is the dataset's schema;
# the order a model sees is set only by its bundle's preprocess.json.
KDD_FEATURES = [
    "duration", "protocol_type", "service", "flag", "src_bytes", "dst_bytes", "land",
    "wrong_fragment", "urgent", "hot", "num_failed_logins", "logged_in", "num_compromised",
    "root_shell", "su_attempted", "num_root", "num_file_creations", "num_shells",
    "num_access_files", "num_outbound_cmds", "is_host_login", "is_guest_login", "count",
    "srv_count", "serror_rate", "srv_serror_rate", "rerror_rate", "srv_rerror_rate",
    "same_srv_rate", "diff_srv_rate", "srv_diff_host_rate", "dst_host_count",
    "dst_host_srv_count", "dst_host_same_srv_rate", "dst_host_diff_srv_rate",
    "dst_host_same_src_port_rate", "dst_host_srv_diff_host_rate", "dst_host_serror_rate",
    "dst_host_srv_serror_rate", "dst_host_rerror_rate", "dst_host_srv_rerror_rate",
]  # fmt: skip

# Content features need packet payloads, so live capture cannot compute them.
CONTENT_FEATURES = KDD_FEATURES[9:22]
LIVE_FEATURES = [f for f in KDD_FEATURES if f not in CONTENT_FEATURES]
FEATURE_SETS = {"full41": KDD_FEATURES, "live28": LIVE_FEATURES}
# Bundle name to the event feature set it reads.
BUNDLE_FEATURE_SETS = {"full41": "full41", "lite28": "live28"}

# Columns in IDS-Synth that must never reach a model.
NON_FEATURES = [
    "attack_type", "scenario", "split", "novel_attack", "label_noise", "group_id", "src_host",
    "dst_host", "src_port", "record_id", "timestamp", "is_attack",
]  # fmt: skip
LABEL = "family"


class IdscError(Exception):
    """Raise for any expected failure the user should see in plain words."""


def get_logger(name: str) -> logging.Logger:
    """Return the project logger for a module."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    return logging.getLogger(name)


@dataclass
class Event:
    """One connection record from any source, in the ids-event/1 format."""

    source_kind: str
    source_id: str
    ts_start: str
    feature_set: str
    features: dict[str, Any]
    src: str = ""
    dst: str = ""
    src_port: int = 0
    dst_port: int = 0
    label: str | None = None
    novel: bool = False
    meta: dict[str, Any] | None = None  # Range only: attacker, scenario, target, sim_scale
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    received_at: float = 0.0  # set by the runner when queued; never serialised

    def to_json(self) -> dict[str, Any]:
        """Return the event as an ids-event/1 dictionary."""
        return {
            "schema": EVENT_SCHEMA,
            "event_id": self.event_id,
            "source": {"kind": self.source_kind, "id": self.source_id},
            "ts_start": self.ts_start,
            "src": self.src,
            "dst": self.dst,
            "src_port": self.src_port,
            "dst_port": self.dst_port,
            "feature_set": self.feature_set,
            "features": self.features,
            "label": self.label,
            **({"meta": self.meta} if self.meta else {}),
        }

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Event:
        """Build an event from an ids-event/1 dictionary, rejecting other formats."""
        if d.get("schema") != EVENT_SCHEMA:
            raise IdscError(f"Not an {EVENT_SCHEMA} record: {d.get('schema')!r}")
        if d.get("feature_set") not in FEATURE_SETS:
            raise IdscError(f"Unknown feature set {d.get('feature_set')!r}")
        meta = d.get("meta")
        if meta is not None and (not isinstance(meta, dict) or set(meta) - set(META_KEYS)):
            raise IdscError(f"meta may hold only {', '.join(META_KEYS)}")
        return cls(
            source_kind=d["source"]["kind"],
            source_id=d["source"]["id"],
            ts_start=d["ts_start"],
            feature_set=d["feature_set"],
            features=d["features"],
            src=d.get("src", ""),
            dst=d.get("dst", ""),
            src_port=int(d.get("src_port", 0)),
            dst_port=int(d.get("dst_port", 0)),
            label=d.get("label"),
            meta=meta,
            event_id=d.get("event_id") or str(uuid.uuid4()),
        )


@dataclass
class Prediction:
    """The model's verdict on one event."""

    event_id: str
    model: str
    probs: dict[str, float]
    pred: str
    attack_score: float
    novelty_score: float
    flags: list[str]
    latency_ms: float

    def to_json(self) -> dict[str, Any]:
        """Return the prediction as a plain dictionary."""
        return asdict(self)
