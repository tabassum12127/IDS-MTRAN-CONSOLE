"""Make the demo dataset, two demo bundles and the demo replay sample.

python -m tools.make_demo_assets

Everything it writes is marked demo and exists only so the app runs before real training.
"""

from __future__ import annotations

import sys
from pathlib import Path

from idsc.core.schema import get_logger
from idsc.data.demo import make_demo_dataset
from idsc.data.loader import DEFAULT_PATH, DEMO_PATH, splits
from idsc.data.sample import write_replay_sample
from training import export_bundle, train

log = get_logger("demo")


def main() -> None:
    """Write data_cache/demo_ids_synth.csv, models/*-demo and sample_data/replay_sample.csv."""
    if DEFAULT_PATH.exists():
        sys.exit(
            "The real dataset is present; train real bundles instead (see docs/development.md)."
        )
    df = make_demo_dataset()
    DEMO_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(DEMO_PATH, index=False)
    log.info("demo dataset: %d rows", len(df))
    for fs in ("full41", "lite28"):
        args = [
            "--feature-set",
            fs,
            "--epochs",
            "8",
            "--lr",
            "3e-3",
            "--out",
            f"checkpoints/{fs}-demo.pt",
        ]
        ckpt = train.main(args)
        export_bundle.export(ckpt, Path("models"), "demo", demo=True)
    rows = write_replay_sample(splits(df)["test"], Path("sample_data/replay_sample.csv"), demo=True)
    log.info("demo replay sample: %d rows", rows)


if __name__ == "__main__":
    main()
