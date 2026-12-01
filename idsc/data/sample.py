"""Build the small replay sample shipped in sample_data/ from the test split.

python -m idsc.data.sample
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from idsc.core.schema import KDD_FEATURES, LABEL

SAMPLE_COLUMNS = ["timestamp", "src_host", "dst_host", "src_port", *KDD_FEATURES, LABEL,
                  "attack_type", "novel_attack", "group_id"]  # fmt: skip


def build_replay_sample(test: pd.DataFrame, max_rows: int = 8000) -> pd.DataFrame:
    """Take contiguous time slices around each test campaign, novel ones first."""
    test = test.sort_values("timestamp").reset_index(drop=True)
    starts = test.groupby("group_id").head(1)
    novel_first = starts.sort_values("novel_attack", ascending=False, kind="stable")
    budget = max(max_rows // max(len(novel_first), 1), 20)
    keep: set[int] = set()
    for i in novel_first.index:
        if len(keep) >= max_rows:
            break
        lo = max(i - budget // 4, 0)  # a little traffic before each campaign gives context
        keep.update(range(lo, min(lo + budget, len(test))))
    rows = sorted(keep)[:max_rows]
    return test.loc[rows, [c for c in SAMPLE_COLUMNS if c in test.columns]]


def write_replay_sample(test: pd.DataFrame, out: Path, demo: bool, max_rows: int = 8000) -> int:
    """Write the sample CSV and its demo marker; return the number of rows written."""
    sample = build_replay_sample(test, max_rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    sample.to_csv(out, index=False)
    out.with_suffix(".meta.json").write_text(f'{{"demo": {str(demo).lower()}}}\n')
    return len(sample)


def main() -> None:
    """Build sample_data/replay_sample.csv from reference/ids_synth/ids_synth.csv."""
    from idsc.data.loader import DEFAULT_PATH, load_dataset, splits

    test = splits(load_dataset(DEFAULT_PATH))["test"]
    rows = write_replay_sample(test, Path("sample_data/replay_sample.csv"), demo=False)
    covered = sorted(build_replay_sample(test).query("novel_attack == 1")["attack_type"].unique())
    print(f"Wrote {rows} rows covering novel attack types: {', '.join(covered) or 'none'}")


if __name__ == "__main__":
    main()
