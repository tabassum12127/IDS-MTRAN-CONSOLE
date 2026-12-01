"""Feature engine: finished flows plus window statistics become live28 events."""

from __future__ import annotations

from datetime import UTC, datetime

from idsc.core.schema import Event
from idsc.streams.flows import Flow
from idsc.streams.privacy import hash_address
from idsc.streams.windows import Conn, WindowEngine


def iso(ts: float) -> str:
    """Return a UTC ISO 8601 timestamp with milliseconds and a trailing Z."""
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def flows_to_events(
    flows: list[Flow],
    engine: WindowEngine,
    key: bytes,
    service_vocab: list[str],
    source_kind: str,
    source_id: str,
) -> list[Event]:
    """Turn flows into live28 events in start-time order, hashing every address."""
    out = []
    for f in sorted(flows, key=lambda f: f.start):
        service = f.service if f.service in service_vocab else "other"
        flag = f.flag()
        window = engine.add(Conn(f.start, f.dst, service, flag, f.sport, f.src))
        features = {
            "duration": int(f.last - f.start),
            "protocol_type": f.proto,
            "service": service,
            "flag": flag,
            "src_bytes": f.src_bytes,
            "dst_bytes": f.dst_bytes,
            "land": int(f.src == f.dst and f.sport == f.dport),
            "wrong_fragment": f.wrong_fragment,
            "urgent": f.urgent,
            **window,
        }
        out.append(
            Event(
                source_kind=source_kind,
                source_id=source_id,
                ts_start=iso(f.start),
                feature_set="live28",
                features=features,
                src=hash_address(f.src, key),
                dst=hash_address(f.dst, key),
                src_port=f.sport,
                dst_port=f.dport,
            )
        )
    return out
