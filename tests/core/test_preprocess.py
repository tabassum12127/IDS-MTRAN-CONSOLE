import numpy as np
import pytest

from idsc.core.preprocess import fit_preprocess, transform
from idsc.core.schema import FEATURE_SETS, IdscError
from tests.conftest import make_features


def test_bundle_shapes_match_the_design(full_bundle, lite_bundle):
    assert (
        len(full_bundle.preprocess["columns"]),
        full_bundle.preprocess["side"],
        full_bundle.preprocess["pad"],
    ) == (72, 9, 9)
    assert (
        len(lite_bundle.preprocess["columns"]),
        lite_bundle.preprocess["side"],
        lite_bundle.preprocess["pad"],
    ) == (59, 8, 5)


def test_transform_one_hot_scaling_and_padding(lite_bundle):
    spec = lite_bundle.preprocess
    x = transform(spec, [make_features(service="http", src_bytes=10**12)])
    flat = x.reshape(-1)
    assert x.shape == (1, 1, 8, 8) and x.dtype == np.float32
    cols = spec["columns"]
    assert flat[cols.index("service=http")] == 1.0
    assert flat[cols.index("src_bytes")] == 1.0  # clipped to the training maximum
    assert np.all(flat[len(cols) :] == 0)  # zero pads
    assert flat[[i for i, c in enumerate(cols) if c.startswith("protocol_type=")]].sum() == 1


def test_unknown_service_maps_to_other(lite_bundle):
    spec = lite_bundle.preprocess
    flat = transform(spec, [make_features(service="no_such_service")]).reshape(-1)
    assert flat[spec["columns"].index("service=other")] == 1.0


def test_missing_feature_is_a_clear_error(lite_bundle):
    f = make_features()
    del f["count"]
    with pytest.raises(IdscError, match="count"):
        transform(lite_bundle.preprocess, [f])


def test_fit_uses_log_only_for_heavy_columns():
    cols = {n: np.array([0.0, 1.0]) for n in FEATURE_SETS["live28"]}
    cols["src_bytes"] = np.array([0.0, 5000.0])
    spec = fit_preprocess(cols, "live28", ["http", "other"])
    assert spec["numeric"]["src_bytes"]["log1p"] and not spec["numeric"]["serror_rate"]["log1p"]
