"""Load a model bundle folder, check every file and refuse it if ONNX parity fails."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from idsc.core.schema import IdscError

REQUIRED = [
    "model.onnx", "preprocess.json", "calibration.json", "reference.json", "classes.json",
    "metrics.json", "model_card.json", "parity_samples.npz",
]  # fmt: skip
PARITY_TOLERANCE = 1e-4


@dataclass
class Bundle:
    """A loaded, verified model bundle."""

    path: Path
    preprocess: dict[str, Any]
    calibration: dict[str, Any]
    reference: dict[str, Any]
    classes: list[str]
    metrics: dict[str, Any]
    card: dict[str, Any]
    session: Any
    parity_max_diff: float

    @property
    def id(self) -> str:
        """Return name-version, for example lite28-1.0.0."""
        return f"{self.card['name']}-{self.card['version']}"

    @property
    def demo(self) -> bool:
        """Return True while the bundle holds demo weights rather than a trained model."""
        return bool(self.card.get("demo", False))

    def logits(self, x: np.ndarray) -> np.ndarray:
        """Run the ONNX model on a (n, 1, side, side) float32 batch, CHUNK rows at a time.

        ONNX Runtime keeps the memory of its largest batch, and a 256-row batch of full41
        holds about 140 MB of activations. Chunks of 32 are as fast and hold about 28 MB.
        """
        name = self.session.get_inputs()[0].name
        x = x.astype(np.float32)
        parts = [
            self.session.run(None, {name: x[i : i + CHUNK]})[0] for i in range(0, len(x), CHUNK)
        ]
        return np.concatenate(parts) if parts else self.session.run(None, {name: x})[0]


CHUNK = 32


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        raise IdscError(f"Cannot read {path.name}: {e}") from None


def load_bundle(path: str | Path) -> Bundle:
    """Load and verify a bundle folder; raise IdscError if anything is missing or wrong."""
    import onnxruntime as ort  # heavy; imported only when a bundle is actually loaded

    path = Path(path)
    missing = [f for f in REQUIRED if not (path / f).exists()]
    if missing:
        raise IdscError(f"Bundle {path.name} is missing {', '.join(missing)}")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1  # small model; extra threads only add memory and contention
    session = ort.InferenceSession(
        str(path / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    bundle = Bundle(
        path=path,
        preprocess=_read_json(path / "preprocess.json"),
        calibration=_read_json(path / "calibration.json"),
        reference=_read_json(path / "reference.json"),
        classes=_read_json(path / "classes.json"),
        metrics=_read_json(path / "metrics.json"),
        card=_read_json(path / "model_card.json"),
        session=session,
        parity_max_diff=float("nan"),
    )
    bundle.parity_max_diff = check_parity(bundle)
    return bundle


def check_parity(bundle: Bundle) -> float:
    """Re-run the stored parity samples; raise unless ONNX matches PyTorch within tolerance."""
    with np.load(bundle.path / "parity_samples.npz") as data:
        x, expected = data["x"], data["logits"]
    got = bundle.logits(x)
    diff = float(np.max(np.abs(got - expected)))
    if diff >= PARITY_TOLERANCE or not np.array_equal(got.argmax(1), expected.argmax(1)):
        raise IdscError(
            f"Bundle {bundle.path.name} failed parity: ONNX differs from PyTorch by {diff:.2e}"
        )
    return diff


def list_bundles(models_dir: str | Path) -> list[Path]:
    """Return bundle folders under models_dir, newest version last."""
    root = Path(models_dir)
    return sorted(p for p in root.glob("*-*") if (p / "model_card.json").exists())
