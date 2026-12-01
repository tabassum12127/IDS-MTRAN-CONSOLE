"""Check that occlusion explanations are faithful: hiding the top 3 features should hurt the
prediction at least twice as much as hiding 3 random features.

python -m evaluation.explanation_fidelity --bundle models/lite28-demo
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from idsc.core.bundle import load_bundle
from idsc.core.explain import occluded_drops, occlusion
from idsc.core.schema import get_logger
from idsc.data.loader import default_dataset, records, splits

log = get_logger("fidelity")
REQUIRED_RATIO = 2.0


def main(argv: list[str] | None = None) -> dict:
    """Run the fidelity test and write reports/explanation_fidelity.json."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--records", type=int, default=300)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, default=Path("reports/explanation_fidelity.json"))
    args = ap.parse_args(argv)

    bundle = load_bundle(args.bundle)
    df, demo = default_dataset()
    test = splits(df)["test"]
    rng = np.random.default_rng(args.seed)
    rows = test.sample(min(args.records, len(test)), random_state=args.seed)
    names = bundle.preprocess["features"]
    top_drops, rand_drops = [], []
    for features in records(rows, bundle.preprocess["feature_set"]):
        top3 = [n for n, _ in occlusion(bundle, features, top=3)]
        rand3 = list(rng.choice(names, 3, replace=False))
        _, drops = occluded_drops(bundle, features, [top3, rand3])
        top_drops.append(drops[0])
        rand_drops.append(drops[1])
    top_mean, rand_mean = float(np.mean(top_drops)), float(np.mean(rand_drops))
    ratio = top_mean / rand_mean if rand_mean > 0 else float("inf")
    result = {
        "bundle": bundle.id,
        "demo": demo or bundle.demo,
        "records": len(top_drops),
        "mean_drop_top3": top_mean,
        "mean_drop_random3": rand_mean,
        "ratio": ratio,
        "required_ratio": REQUIRED_RATIO,
        "passed": ratio >= REQUIRED_RATIO,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n")
    log.info("top-3 drop %.4f, random-3 drop %.4f, ratio %.2f", top_mean, rand_mean, ratio)
    return result


if __name__ == "__main__":
    main()
