"""Evaluate the final candidates once on the test split and write every report.

python -m training.finalise          # after python -m training.search has finished

For each feature set: the five final seeds of the chosen configuration are scored on the
test split (this is the only place test data is read), the median-validation seed is
exported as models/<set>-1.0.0, and random forest, gradient boosting and a multilayer
perceptron are trained on the same splits and inputs. Ablation checkpoints get their test
numbers. Writes reports/metrics.json, reports/ablations.json, reports/novelty.json and
reports/REPORT.md. Intervals resample whole campaigns (group_id).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch

from evaluation.metrics import expected_calibration_error, macro_f1, recall_per_class, summarise
from idsc.core.calibration import fit_temperature, softmax
from idsc.core.schema import CLASSES, get_logger
from training import export_bundle
from training.train import build_model, predict, prepare

log = get_logger("finalise")
REPORTS = Path("reports")
HEADLINE = (
    "accuracy",
    "macro_f1",
    "far_at_95_detection",
    "recall_novel_attacks",
    "recall_known_attacks",
)
NORMAL = CLASSES.index("normal")
CPU = torch.device("cpu")


def load_logits(path: str, data: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, dict]:
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    model = build_model(data["spec"]["side"], ckpt.get("config", {}))
    model.load_state_dict(ckpt["state_dict"])
    return (
        predict(model, data["validation"]["x"], CPU),
        predict(model, data["test"]["x"], CPU),
        ckpt,
    )


def energy(logits: np.ndarray, t: float) -> np.ndarray:
    """Return the negative free energy: higher means further from what the model knows."""
    z = logits / t
    m = z.max(1, keepdims=True)
    return -(m[:, 0] + np.log(np.exp(z - m).sum(1)))


def novelty_report(lg_va, lg_te, t, data) -> dict[str, Any]:
    """Compare max-softmax and energy novelty at a threshold that flags 5% of known validation."""
    test = data["test"]["frame"]
    novel = data["test"]["novel"]
    out = {}
    for name, fn in {
        "max_softmax": lambda lg: 1.0 - softmax(lg, t).max(1),
        "energy": lambda lg: energy(lg, t),
    }.items():
        va, te = fn(lg_va), fn(lg_te)
        thr = float(np.percentile(va, 95))
        flagged = te > thr
        per_type = {
            a: float(flagged[(test["attack_type"] == a).to_numpy() & novel].mean())
            for a in sorted(test.loc[novel, "attack_type"].unique())
        }
        out[name] = {
            "threshold": thr,
            "validation_known_flagged_share": float(np.mean(va > thr)),
            "test_known_flagged_share": float(flagged[~novel].mean()),
            "unseen_flag_rate": float(flagged[novel].mean()),
            "unseen_flag_rate_by_type": per_type,
        }
    return out


def seed_summary(runs: list[dict]) -> dict[str, dict[str, float]]:
    out = {}
    for k in HEADLINE:
        v = [r[k]["value"] for r in runs if r[k]["value"] is not None]
        if v:
            out[k] = {
                "mean": float(np.mean(v)),
                "sd": float(np.std(v)),
                "min": float(min(v)),
                "max": float(max(v)),
            }
    return out


def mean_of(runs: list[dict]) -> dict[str, float | None]:
    return {
        k: (
            float(np.mean(v))
            if (v := [r[k]["value"] for r in runs if r[k]["value"] is not None])
            else None
        )
        for k in HEADLINE
    }


def baselines(data: dict[str, Any]) -> dict[str, Any]:
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.neural_network import MLPClassifier

    tr, te = data["train"], data["test"]
    x_tr, x_te = tr["x"].reshape(len(tr["x"]), -1), te["x"].reshape(len(te["x"]), -1)
    makers = {
        "random_forest": lambda s: RandomForestClassifier(
            n_estimators=200, n_jobs=4, random_state=s
        ),
        "gradient_boosting": lambda s: HistGradientBoostingClassifier(random_state=s),
        "multilayer_perceptron": lambda s: MLPClassifier(
            (128, 64), early_stopping=True, max_iter=200, random_state=s
        ),
    }
    out = {}
    for name, make in makers.items():
        runs = []
        for seed in (0, 1, 2):
            clf = make(seed).fit(x_tr, tr["y"])
            probs = np.zeros((len(x_te), len(CLASSES)))
            probs[:, clf.classes_] = clf.predict_proba(x_te)
            runs.append(summarise(probs, te["y"], te["groups"], te["novel"]))
            log.info("%s seed %d test macro F1 %.4f", name, seed, runs[-1]["macro_f1"]["value"])
        out[name] = {
            "seeds": [0, 1, 2],
            "runs": runs,
            "mean": mean_of(runs),
            "seed_summary": seed_summary(runs),
        }
    return out


def finalise_set(fs: str, search: dict, metrics: dict, novelty: dict) -> None:
    data = prepare(fs)
    final = search[fs]["final"]
    te = data["test"]
    runs, cal = [], []
    median_seed = final["median_seed"]
    median_ckpt = None
    for r in final["runs"]:
        lg_va, lg_te, ckpt = load_logits(r["checkpoint"], data)
        t = fit_temperature(lg_va, data["validation"]["y"])
        probs = softmax(lg_te, t)
        runs.append(summarise(probs, te["y"], te["groups"], te["novel"]))
        cal.append({"seed": r["seed"], "temperature": t,
                    "test_ece_before": expected_calibration_error(softmax(lg_te), te["y"]),
                    "test_ece_after": expected_calibration_error(probs, te["y"])})  # fmt: skip
        log.info("%s seed %d test macro F1 %.4f", fs, r["seed"], runs[-1]["macro_f1"]["value"])
        if r["seed"] == median_seed:
            median_ckpt = r["checkpoint"]
            novelty[fs] = novelty_report(lg_va, lg_te, t, data)
    folder = export_bundle.export(
        Path(median_ckpt), Path("models"), "1.0.0", seeds=[r["seed"] for r in final["runs"]]
    )
    log.info("exported %s", folder)
    median_index = [r["seed"] for r in final["runs"]].index(median_seed)
    methods = {
        f"ids_mtran_{fs}": {
            "bundles": [folder.name],
            "seeds": [r["seed"] for r in final["runs"]],
            "shipped_seed": median_seed,
            "runs": [runs[median_index]],
            "all_seed_runs": runs,
            "mean": mean_of(runs),
            "seed_summary": seed_summary(runs),
            "calibration": cal,
        }
    }
    methods.update(baselines(data))
    metrics[fs] = {
        "demo": False,
        "dataset": "IDS-Synth",
        "feature_set": fs,
        "split": "test",
        "test_records": int(len(te["y"])),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "interval": "95% from 200 resamples of whole campaigns (group_id), shown for the shipped seed; seed spread over 5 seeds",
        "note": "IDS-Synth has 41% attacks; never compare these scores with NSL-KDD scores.",
        "methods": methods,
    }


def ablation_tests() -> None:
    path = REPORTS / "ablations.json"
    if not path.exists():
        return
    report = json.loads(path.read_text())
    for fs, rep in report.items():
        data = prepare(fs)
        te = data["test"]
        for name, v in rep["variants"].items():
            f1s, r2l, u2r = [], [], []
            for ck in v["checkpoints"]:
                lg_va, lg_te, _ = load_logits(ck, data)
                p = softmax(lg_te, fit_temperature(lg_va, data["validation"]["y"])).argmax(1)
                rec = recall_per_class(te["y"], p)
                f1s.append(macro_f1(te["y"], p))
                r2l.append(rec[CLASSES.index("r2l")])
                u2r.append(rec[CLASSES.index("u2r")])
            v["test"] = {"macro_f1": float(np.mean(f1s)), "macro_f1_sd": float(np.std(f1s)),
                         "recall_r2l": float(np.mean(r2l)), "recall_u2r": float(np.mean(u2r))}  # fmt: skip
            log.info("ablation %s test macro F1 %.4f", name, v["test"]["macro_f1"])
    path.write_text(json.dumps(report, indent=1) + "\n")


def main() -> None:
    search = json.loads((REPORTS / "search.json").read_text())
    metrics: dict[str, Any] = {}
    novelty: dict[str, Any] = {}
    for fs in ("full41", "lite28"):
        if "final" in search.get(fs, {}):
            finalise_set(fs, search, metrics, novelty)
    (REPORTS / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    (REPORTS / "novelty.json").write_text(json.dumps(novelty, indent=1) + "\n")
    ablation_tests()
    from training.report import write_report

    write_report()
    log.info("finalised")


if __name__ == "__main__":
    main()
