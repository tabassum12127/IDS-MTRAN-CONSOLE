"""Read events written by the capture helper: tail a growing file, or replay a recorded one."""

from __future__ import annotations

import json
from pathlib import Path

from idsc.core.schema import Event, IdscError
from idsc.streams.replay import PacedSource, pace


class TailSource:
    """Hand out new complete lines of a JSON Lines file as they appear."""

    paced = False

    def __init__(self, path: Path) -> None:
        self.path = path
        self.offset = 0
        self.bad_lines = 0

    def poll(self, vclock: float) -> list[Event]:
        """Return events from lines appended since the last poll."""
        if not self.path.exists():
            return []
        with self.path.open("rb") as f:
            if self.path.stat().st_size < self.offset:
                self.offset = 0  # the sensor rotated the file: start the new one from the top
            f.seek(self.offset)
            chunk = f.read()
        end = chunk.rfind(b"\n") + 1  # leave a half-written last line for the next poll
        self.offset += end
        return parse_lines(chunk[:end].decode(errors="replace").splitlines(), self)

    @property
    def done(self) -> bool:
        """Return False: a live file can always grow."""
        return False


def parse_lines(lines: list[str], counter: TailSource | None = None) -> list[Event]:
    """Parse ids-event/1 lines, skipping and counting any that are malformed."""
    out = []
    for line in lines:
        if not line.strip():
            continue
        try:
            out.append(Event.from_json(json.loads(line)))
        except (json.JSONDecodeError, KeyError, TypeError, IdscError):
            if counter:
                counter.bad_lines += 1
    return out


def load_recorded(path: Path) -> PacedSource:
    """Replay a recorded capture session at its original pace."""
    if not path.exists():
        raise IdscError(f"No recorded session at {path}")
    return pace(parse_lines(path.read_text().splitlines()))
