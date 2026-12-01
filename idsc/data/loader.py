"""Load IDS-Synth (or the demo stand-in) and split it by campaign."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from idsc.core.schema import CLASSES, FEATURE_SETS, KDD_FEATURES, LABEL, IdscError

REQUIRED = KDD_FEATURES + [LABEL, "split", "group_id", "novel_attack", "timestamp"]
SPLIT_NAMES = {
    "train": "train",
    "val": "validation",
    "valid": "validation",
    "validation": "validation",
    "test": "test",
}
DEFAULT_PATH = Path("reference/ids_synth/ids_synth.csv")
DEMO_PATH = Path("data_cache/demo_ids_synth.csv")


def load_dataset(path: str | Path) -> pd.DataFrame:
    """Read an IDS-Synth CSV and check it has every column the project relies on."""
    path = Path(path)
    if not path.exists():
        raise IdscError(f"Dataset not found at {path}")
    df = pd.read_csv(path)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise IdscError(f"Dataset is missing columns: {', '.join(missing)}")
    df["split"] = df["split"].str.lower().map(SPLIT_NAMES)
    if df["split"].isna().any():
        raise IdscError("Dataset has split values other than train, validation and test")
    return df


def default_dataset() -> tuple[pd.DataFrame, bool]:
    """Return the real dataset if present, else the demo stand-in, and whether it is demo."""
    if DEFAULT_PATH.exists():
        return load_dataset(DEFAULT_PATH), False
    if DEMO_PATH.exists():
        return load_dataset(DEMO_PATH), True
    raise IdscError("No dataset: add reference/ids_synth/ids_synth.csv or run make_demo_assets")


def splits(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Return the train, validation and test frames; splits are by campaign in the data."""
    return {s: df[df["split"] == s].reset_index(drop=True) for s in ("train", "validation", "test")}


def records(df: pd.DataFrame, feature_set: str) -> list[dict[str, Any]]:
    """Return feature dictionaries for a frame, limited to one feature set."""
    return df[FEATURE_SETS[feature_set]].to_dict("records")


def labels(df: pd.DataFrame) -> np.ndarray:
    """Return class indices in CLASSES order."""
    return df[LABEL].map({c: i for i, c in enumerate(CLASSES)}).to_numpy()
