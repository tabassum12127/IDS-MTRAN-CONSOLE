"""Gate C3: every bundle's parity samples re-run through ONNX Runtime within 1e-4."""

import shutil

import numpy as np
import pytest

from idsc.core.bundle import PARITY_TOLERANCE, list_bundles, load_bundle
from idsc.core.schema import IdscError
from tests.conftest import ROOT


@pytest.mark.parametrize("path", list_bundles(ROOT / "models"), ids=lambda p: p.name)
def test_parity_samples_match_onnx(path):
    bundle = load_bundle(path)
    with np.load(path / "parity_samples.npz") as d:
        x, expected = d["x"], d["logits"]
    got = bundle.logits(x)
    assert np.max(np.abs(got - expected)) < PARITY_TOLERANCE
    assert np.array_equal(got.argmax(1), expected.argmax(1))
    assert bundle.card["parity"]["class_agreement"] == 1.0


def test_tampered_bundle_is_refused(tmp_path):
    src = ROOT / "models/lite28-demo"
    dst = tmp_path / "lite28-bad"
    shutil.copytree(src, dst)
    with np.load(dst / "parity_samples.npz") as d:
        x, logits = d["x"], d["logits"]
    np.savez(dst / "parity_samples.npz", x=x, logits=logits + 1e-3)
    with pytest.raises(IdscError, match="parity"):
        load_bundle(dst)


def test_incomplete_bundle_is_refused(tmp_path):
    dst = tmp_path / "lite28-missing"
    shutil.copytree(ROOT / "models/lite28-demo", dst)
    (dst / "calibration.json").unlink()
    with pytest.raises(IdscError, match="calibration.json"):
        load_bundle(dst)
