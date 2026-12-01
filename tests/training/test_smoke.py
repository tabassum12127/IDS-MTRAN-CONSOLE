"""Training and export run end to end with --smoke (skipped when PyTorch is not installed)."""

import pytest

torch = pytest.importorskip("torch")

from idsc.core.bundle import load_bundle  # noqa: E402
from idsc.data.demo import make_demo_dataset  # noqa: E402
from idsc.data.loader import DEFAULT_PATH, DEMO_PATH  # noqa: E402
from training import export_bundle, train  # noqa: E402
from training.model import IDSMTran, parameter_count  # noqa: E402


def test_model_is_about_33k_parameters():
    assert 25_000 < parameter_count(IDSMTran(9)) < 40_000
    assert IDSMTran(8)(torch.rand(3, 1, 8, 8)).shape == (3, 5)


def test_smoke_train_and_export(tmp_path):
    if not DEFAULT_PATH.exists() and not DEMO_PATH.exists():
        DEMO_PATH.parent.mkdir(parents=True, exist_ok=True)
        make_demo_dataset().to_csv(DEMO_PATH, index=False)
    ckpt = train.main(["--smoke", "--feature-set", "lite28", "--out", str(tmp_path / "c.pt")])
    folder = export_bundle.export(ckpt, tmp_path, "0.0.1", demo=True)
    bundle = load_bundle(folder)
    assert bundle.card["parity"]["max_abs_diff"] < 1e-4 and bundle.demo
