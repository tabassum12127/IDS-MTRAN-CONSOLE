"""Replay labelled rows (or any time-stamped events) at their original pace, sped up."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from idsc.core.schema import CATEGORICAL, FEATURE_SETS, LABEL, Event, IdscError
from idsc.streams.privacy import hash_address

MAX_GAP_S = 2.0  # long quiet spells are shortened so a demonstration never stalls


@dataclass
class PacedSource:
    """Events with offsets in seconds at 1x speed; poll returns those now due."""

    items: list[tuple[float, Event]]
    pos: int = 0
    paced: bool = field(default=True)

    def poll(self, vclock: float) -> list[Event]:
        """Return events whose offset is at or before the virtual clock."""
        start = self.pos
        while self.pos < len(self.items) and self.items[self.pos][0] <= vclock:
            self.pos += 1
        return [e for _, e in self.items[start : self.pos]]

    @property
    def done(self) -> bool:
        """Return True once every event has been handed out."""
        return self.pos >= len(self.items)


# IDS-Synth stores seconds since the start of its simulated day; replay shows them on this date.
DAY_START = datetime(2026, 1, 5, tzinfo=UTC)


def iso_from_day_seconds(value: str) -> str:
    """Return an ISO 8601 timestamp for an IDS-Synth time, passing ISO strings through."""
    try:
        seconds = float(value)
    except ValueError:
        return value
    t = DAY_START + timedelta(seconds=seconds)
    return t.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def parse_ts(value: str) -> datetime:
    """Parse an ISO 8601 timestamp, accepting a trailing Z."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def pace(events: list[Event]) -> PacedSource:
    """Order events by start time and turn real gaps into capped offsets."""
    events = sorted(events, key=lambda e: e.ts_start)
    items, offset, prev = [], 0.0, None
    for e in events:
        t = parse_ts(e.ts_start)
        if prev is not None:
            offset += min(max((t - prev).total_seconds(), 0.0), MAX_GAP_S)
        items.append((offset, e))
        prev = t
    return PacedSource(items)


def load_replay(path: Path, feature_set: str, key: bytes) -> PacedSource:
    """Read the replay sample CSV into a paced source of labelled events."""
    if not path.exists():
        raise IdscError(f"Replay sample not found at {path}")
    names = FEATURE_SETS[feature_set]
    events = []
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            features = {n: row[n] if n in CATEGORICAL else float(row[n]) for n in names}
            events.append(
                Event(
                    source_kind="replay",
                    source_id=path.name,
                    ts_start=iso_from_day_seconds(row["timestamp"]),
                    feature_set=feature_set,
                    features=features,
                    src=hash_address(row["src_host"], key),
                    dst=hash_address(row["dst_host"], key),
                    src_port=int(float(row["src_port"])),
                    label=row[LABEL],
                    novel=row.get("novel_attack") == "1",
                )
            )
    return pace(events)
