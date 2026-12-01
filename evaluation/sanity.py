"""Reproduce the data card's random forest figures before trusting any model result.

python -m evaluation.sanity     # writes reports/sanity.json

The IDS-Synth README reports, for a random forest on the campaign-held-out test split:
binary accuracy 94.7%, five-class accuracy 94.3% and macro F1 0.887. If our loader and
preprocessing reproduce these within about one point, the splits and features are sound.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from evaluation.metrics import accuracy, macro_f1, recall_per_class
from idsc.core.preprocess import fit_preprocess, transform
from idsc.core.schema import CLASSES, FEATURE_SETS, get_logger
from idsc.data.loader import default_dataset, labels, records, splits

log = get_logger("sanity")
CARD = {"binary_accuracy": 0.947, "accuracy": 0.943, "macro_f1": 0.887}


def main() -> dict:
    from sklearn.ensemble import RandomForestClassifier

    df, demo = default_dataset()
    parts = splits(df)
    train, test = parts["train"], parts["test"]
    services = sorted(set(df["service"].astype(str)) | {"other"})
    spec = fit_preprocess(
        {c: train[c].to_numpy() for c in FEATURE_SETS["full41"]}, "full41", services
    )
    x_tr = transform(spec, records(train, "full41")).reshape(len(train), -1)
    x_te = transform(spec, records(test, "full41")).reshape(len(test), -1)
    y_tr, y_te = labels(train), labels(test)
    runs = []
    for seed in (0, 1, 2):
        clf = RandomForestClassifier(n_estimators=200, n_jobs=4, random_state=seed).fit(x_tr, y_tr)
        p = clf.predict(x_te)
        bin_clf = RandomForestClassifier(n_estimators=200, n_jobs=4, random_state=seed)
        pb = bin_clf.fit(x_tr, y_tr != 0).predict(x_te)
        runs.append(
            {
                "seed": seed,
                "binary_accuracy": float(np.mean(pb == (y_te != 0))),
                "accuracy": accuracy(y_te, p),
                "macro_f1": macro_f1(y_te, p),
                "recall_per_class": dict(zip(CLASSES, recall_per_class(y_te, p), strict=True)),
            }
        )
        log.info("seed %d: %s", seed, runs[-1])
    mean = {k: float(np.mean([r[k] for r in runs])) for k in CARD}
    report = {
        "demo": demo,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "what": "random forest, 200 trees, full41 features through our preprocess.json, test split",
        "data_card": CARD,
        "measured_mean": mean,
        "within_one_point": all(abs(mean[k] - CARD[k]) <= 0.012 for k in CARD),
        "runs": runs,
    }
    Path("reports").mkdir(exist_ok=True)
    Path("reports/sanity.json").write_text(json.dumps(report, indent=1) + "\n")
    return report


if __name__ == "__main__":
    r = main()
    print(
        json.dumps({k: r[k] for k in ("data_card", "measured_mean", "within_one_point")}, indent=1)
    )
