"""Compare IDS-MTran bundles with random forest and gradient boosting on the test split only.

python -m evaluation.run_baselines --feature-set full41

Writes reports/metrics.json. Intervals come from resampling whole campaigns (group_id).
Pass several bundles (one per training seed) to report the model over three seeds.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np

from evaluation.metrics import summarise
from idsc.core.bundle import list_bundles, load_bundle
from idsc.core.novelty import novelty_scores
from idsc.core.preprocess import transform
from idsc.core.schema import BUNDLE_FEATURE_SETS, CLASSES, get_logger
from idsc.core.scoring import predict_proba
from idsc.data.loader import default_dataset, labels, records, splits

log = get_logger("evaluate")
SEEDS = (0, 1, 2)
HEADLINE = (
    "accuracy",
    "macro_f1",
    "far_at_95_detection",
    "recall_novel_attacks",
    "recall_known_attacks",
)


def _mean(runs: list[dict[str, Any]]) -> dict[str, float]:
    out = {}
    for k in HEADLINE:
        values = [r[k]["value"] for r in runs if r[k]["value"] is not None]
        out[k] = float(np.mean(values)) if values else None
    return out


def novel_types(probs: np.ndarray, test, threshold: float) -> dict[str, dict[str, float]]:
    """Return, per novel attack type, the share detected as an attack and the share flagged novel."""
    novel = test["novel_attack"].to_numpy().astype(bool)
    detected = probs.argmax(1) != CLASSES.index("normal")
    flagged = novelty_scores(probs) > threshold
    out = {}
    for t in sorted(test.loc[novel, "attack_type"].unique()):
        m = novel & (test["attack_type"] == t).to_numpy()
        out[t] = {
            "records": int(m.sum()),
            "detected_as_attack": float(detected[m].mean()),
            "flagged_novel": float(flagged[m].mean()),
        }
    return out


def main(argv: list[str] | None = None) -> dict[str, Any]:
    """Run the evaluation and write reports/metrics.json."""
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--feature-set", choices=list(BUNDLE_FEATURE_SETS), default="full41")
    ap.add_argument("--bundles", nargs="*", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=Path("reports/metrics.json"))
    args = ap.parse_args(argv)

    df, demo = default_dataset()
    parts = splits(df)
    train, test = parts["train"], parts["test"]
    y_te = labels(test)
    groups = test["group_id"].to_numpy()
    novel = test["novel_attack"].to_numpy().astype(bool)
    event_set = BUNDLE_FEATURE_SETS[args.feature_set]
    paths = args.bundles or [
        p for p in list_bundles("models") if p.name.startswith(args.feature_set)
    ]
    if not paths:
        raise SystemExit(f"No {args.feature_set} bundle under models/")
    bundles = [load_bundle(p) for p in paths]
    demo = demo or any(b.demo for b in bundles)

    methods: dict[str, Any] = {}
    runs, extras = [], {}
    for b in bundles:
        probs = predict_proba(b, records(test, event_set))
        runs.append(summarise(probs, y_te, groups, novel))
        extras[b.id] = novel_types(probs, test, b.calibration["novelty_threshold"])
        log.info("%s macro F1 %.4f", b.id, runs[-1]["macro_f1"]["value"])
    methods[f"ids_mtran_{args.feature_set}"] = {
        "bundles": [b.id for b in bundles], "runs": runs, "mean": _mean(runs),
        "novel_attack_types": extras,
        "validation_known_flagged_share": {b.id: b.metrics["novelty"]["validation_known_flagged_share"] for b in bundles},
    }  # fmt: skip

    # Baselines see exactly the model's inputs: the same preprocess.json, flattened.
    spec = bundles[0].preprocess
    x_tr = transform(spec, records(train, event_set)).reshape(len(train), -1)
    x_te = transform(spec, records(test, event_set)).reshape(len(test), -1)
    y_tr = labels(train)
    makers = {
        "random_forest": lambda s: RandomForestClassifier(
            n_estimators=200, n_jobs=-1, random_state=s
        ),
        "gradient_boosting": lambda s: HistGradientBoostingClassifier(random_state=s),
    }
    for name, make in makers.items():
        runs = []
        for seed in SEEDS:
            clf = make(seed).fit(x_tr, y_tr)
            probs = np.zeros((len(x_te), len(CLASSES)))
            probs[:, clf.classes_] = clf.predict_proba(x_te)
            runs.append(summarise(probs, y_te, groups, novel))
            log.info("%s seed %d macro F1 %.4f", name, seed, runs[-1]["macro_f1"]["value"])
        methods[name] = {"seeds": list(SEEDS), "runs": runs, "mean": _mean(runs)}

    report = {
        "demo": demo,
        "dataset": "demo stand-in (random)" if demo else "IDS-Synth",
        "feature_set": args.feature_set,
        "split": "test",
        "test_records": int(len(test)),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "interval": "95% from 200 resamples of whole campaigns (group_id)",
        "note": "IDS-Synth has 41% attacks; never compare these scores with NSL-KDD scores.",
        "methods": methods,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(args.out.read_text()) if args.out.exists() else {}
    existing[args.feature_set] = report
    args.out.write_text(json.dumps(existing, indent=1) + "\n")
    log.info("wrote %s", args.out)
    return report


if __name__ == "__main__":
    main()
