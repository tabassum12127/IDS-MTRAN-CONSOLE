"""Gate C4: the window engine reproduces IDS-Synth's window columns.

The strict check replays the generator's own timeline (seed 1492) before it removed 286
val/test rows that duplicated training rows; that removal shifts later host windows, so the
check against the published CSV allows for it.
"""

import sys
from pathlib import Path

import numpy as np
import pytest

from idsc.data.loader import DEFAULT_PATH, load_dataset
from idsc.streams.windows import Conn, WindowEngine

GENERATOR = Path("reference/ids_synth/generate_realistic_ids_dataset.py")
WINDOW_COLUMNS = [
    "count", "srv_count", "serror_rate", "srv_serror_rate", "rerror_rate", "srv_rerror_rate",
    "same_srv_rate", "diff_srv_rate", "srv_diff_host_rate", "dst_host_count",
    "dst_host_srv_count", "dst_host_same_srv_rate", "dst_host_diff_srv_rate",
    "dst_host_same_src_port_rate", "dst_host_srv_diff_host_rate", "dst_host_serror_rate",
    "dst_host_srv_serror_rate", "dst_host_rerror_rate", "dst_host_srv_rerror_rate",
]  # fmt: skip


def _match(computed, expected) -> tuple[float, dict]:
    m = np.isclose(computed.to_numpy(float), expected.to_numpy(float), atol=0.011)
    return float(m.mean()), dict(zip(WINDOW_COLUMNS, m.mean(0).round(4), strict=True))


@pytest.mark.skipif(not GENERATOR.exists(), reason="IDS-Synth generator not in reference/")
def test_window_features_match_the_generator_exactly():
    import pandas as pd

    sys.path.insert(0, str(GENERATOR.parent))
    try:
        import generate_realistic_ids_dataset as g
    finally:
        sys.path.pop(0)
    rng = np.random.default_rng(1492)
    ctx = g.Ctx(rng)
    share = sum(s for _, s, _, _, _ in g.ATTACK_PLAN)
    g.generate_benign(ctx, int(100000 * (1 - share)))
    g.generate_attacks(ctx, 100000)
    df = g.enforce_physics(ctx.rec.frame().sort_values("t", kind="stable").reset_index(drop=True))
    expected = g.kdd_windows(df)[WINDOW_COLUMNS]
    engine = WindowEngine()
    got = [engine.add(Conn(r.t, r.dst, r.service, r.flag, r.sport, r.src)) for r in df.itertuples()]
    share, per_column = _match(pd.DataFrame(got)[WINDOW_COLUMNS], expected)
    assert share >= 0.999, f"match by column: {per_column}"


@pytest.mark.skipif(not DEFAULT_PATH.exists(), reason="IDS-Synth not in reference/ids_synth/")
def test_window_features_round_trip_on_the_published_csv():
    import pandas as pd

    df = load_dataset(DEFAULT_PATH)
    df["t"] = pd.to_numeric(df["timestamp"])  # seconds since the start of the simulated day
    df = df.sort_values(["t", "record_id"])
    engine = WindowEngine()
    got = [
        engine.add(Conn(r.t, r.dst_host, r.service, r.flag, r.src_port, r.src_host))
        for r in df.itertuples()
    ]
    share, per_column = _match(
        pd.DataFrame(got, index=df.index)[WINDOW_COLUMNS], df[WINDOW_COLUMNS]
    )
    assert share >= 0.98, f"match by column: {per_column}"
