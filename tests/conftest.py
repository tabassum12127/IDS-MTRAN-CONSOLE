"""Shared fixtures: the committed demo bundles, settings with temporary paths and events."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from idsc.core.bundle import load_bundle
from idsc.core.schema import FEATURE_SETS, Event
from idsc.service.settings import Settings

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def lite_bundle():
    return load_bundle(ROOT / "models/lite28-demo")


@pytest.fixture(scope="session")
def full_bundle():
    return load_bundle(ROOT / "models/full41-demo")


@pytest.fixture
def settings(tmp_path):
    base = Settings.from_env()
    return dataclasses.replace(
        base,
        models_dir=ROOT / "models",
        replay_path=ROOT / "sample_data/replay_sample.csv",
        recorded_path=tmp_path / "recorded.jsonl",
        live_path=tmp_path / "events.jsonl",
        db=":memory:",
        hosted=False,
    )


def make_features(feature_set: str = "live28", **overrides) -> dict:
    """Return a plausible feature dictionary for tests."""
    f = {n: 0.0 for n in FEATURE_SETS[feature_set]}
    f.update(protocol_type="tcp", service="http", flag="SF", src_bytes=300, dst_bytes=2000)
    f.update(overrides)
    return f


def make_event(i: int = 0, label: str | None = "normal", **overrides) -> Event:
    return Event(
        source_kind="replay",
        source_id="test",
        ts_start=f"2026-11-29T10:00:{i % 60:02d}.000Z",
        feature_set="live28",
        features=make_features(**overrides),
        label=label,
    )
