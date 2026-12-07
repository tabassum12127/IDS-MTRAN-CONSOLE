"""All settings in one place, read from environment variables with safe defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _hosted() -> bool:
    # Streamlit Community Cloud runs apps from /mount/src; Render sets RENDER.
    flag = os.environ.get("IDSC_HOSTED")
    if flag is not None:
        return flag == "1"
    return "RENDER" in os.environ or Path.cwd().as_posix().startswith("/mount/src")


@dataclass(frozen=True)
class Settings:
    """Runtime settings. Change them with IDSC_* environment variables."""

    models_dir: Path
    replay_path: Path
    recorded_path: Path
    live_path: Path
    db: str
    hosted: bool
    local_capture: bool = False  # IDSC_LOCAL_CAPTURE=1, set by the start launchers only
    queue_max: int = 5000
    batch_max: int = 64
    batch_wait_s: float = 0.1
    store_max: int = 20000
    drift_sustain_min: float = 30.0
    baseline_min: float = 15.0
    baseline_min_records: int = 200
    pcap_max_mb: int = 50
    pcap_max_packets: int = 500_000

    @classmethod
    def from_env(cls) -> Settings:
        """Build settings from the environment."""
        env = os.environ.get
        return cls(
            models_dir=Path(env("IDSC_MODELS", "models")),
            replay_path=Path(env("IDSC_REPLAY", "sample_data/replay_sample.csv")),
            recorded_path=Path(env("IDSC_RECORDED", "sample_data/recorded_session.jsonl")),
            live_path=Path(env("IDSC_LIVE", "live/events.jsonl")),
            db=env("IDSC_DB", ":memory:"),
            hosted=_hosted(),
            local_capture=env("IDSC_LOCAL_CAPTURE") == "1",
            drift_sustain_min=float(env("IDSC_DRIFT_SUSTAIN_MIN", "30")),
            baseline_min=float(env("IDSC_BASELINE_MIN", "15")),
        )
