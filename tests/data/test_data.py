import pandas as pd

from idsc.core.schema import KDD_FEATURES, NON_FEATURES
from idsc.data.demo import make_demo_dataset
from idsc.data.loader import REQUIRED, splits
from idsc.data.sample import build_replay_sample


def test_demo_dataset_has_every_column_and_split():
    df = make_demo_dataset(n_campaigns=40, per_campaign=30)
    assert set(REQUIRED + NON_FEATURES) <= set(df.columns)
    parts = splits(df.assign(split=df["split"]))
    groups = [set(parts[s]["group_id"]) for s in ("train", "validation", "test")]
    assert not (groups[0] & groups[1]) and not (groups[0] & groups[2])  # split by campaign


def test_replay_sample_is_small_contiguous_and_covers_novel_types():
    df = make_demo_dataset()
    test = splits(df)["test"]
    sample = build_replay_sample(test, max_rows=1500)
    assert len(sample) <= 1500
    assert set(test.loc[test.novel_attack == 1, "attack_type"]) <= set(sample.attack_type)
    ts = pd.to_datetime(sample["timestamp"])
    assert ts.is_monotonic_increasing
    assert set(KDD_FEATURES) <= set(sample.columns)
