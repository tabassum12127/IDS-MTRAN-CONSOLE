"""Hyperparameter search, seed confirmation, final seeds and ablations for IDS-MTran.

python -m training.search            # every stage, resumable; logs under training/runs/
python -m training.search --stage search --feature-set full41

Protocol (docs/adr and reports/REPORT.md): tune on the validation split only. The search
and the ablations train on a fixed 25% sample of the training split to fit the compute
budget; the final seeds train on all of it. The test split is never read here.
Results go to reports/search.json and reports/ablations.json (validation numbers only;
evaluation/final_report.py adds the test numbers once, for the final candidates).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch

from evaluation.metrics import expected_calibration_error
from idsc.core.calibration import fit_temperature, softmax
from idsc.core.schema import CLASSES, get_logger
from training.train import DEFAULT_CONFIG, fit, pick_device, prepare, save_checkpoint

log = get_logger("search")
RUNS = Path("training/runs")
SEARCH_REPORT = Path("reports/search.json")
ABLATION_REPORT = Path("reports/ablations.json")
SEARCH_TRIALS = 24
SEARCH_SHARE = 0.25
SEARCH_EPOCHS, SEARCH_PATIENCE = 10, 3
FINAL_EPOCHS, FINAL_PATIENCE = 14, 4
CONFIRM_TOP, CONFIRM_SEEDS = 3, (0, 1, 2)
FINAL_SEEDS = (0, 1, 2, 3, 4)
R2L, U2R = CLASSES.index("r2l"), CLASSES.index("u2r")
ABLATIONS = {
    "no_cfe": {"cfe": False},
    "no_pwp": {"pwp": False},
    "fine_only": {"branches": ["fine"]},
    "mid_only": {"branches": ["mid"]},
    "macro_only": {"branches": ["macro"]},
    "no_focal": {"gamma": 0.0},
    "cnn_only": {"transformer": False},
}


def sample_config(rng: np.random.Generator) -> dict[str, Any]:
    """Draw one configuration from the search space."""
    dim = int(rng.choice([16, 24, 32]))
    return {
        "lr": float(np.exp(rng.uniform(np.log(3e-4), np.log(3e-3)))),
        "weight_decay": float(np.exp(rng.uniform(np.log(1e-6), np.log(1e-2)))),
        "dropout": float(rng.choice([0.0, 0.1, 0.2, 0.3])),
        "dim": dim,
        "heads": int(rng.choice([1, 2, 4])),
        "gamma": float(rng.choice([0.0, 1.0, 2.0, 3.0])),
        "class_weights": str(rng.choice(["none", "sqrt_inv"])),
        "batch": int(rng.choice([128, 256, 512])),
        "smoothing": float(rng.choice([0.0, 0.05, 0.1])),
    }


def validation_summary(logits: np.ndarray, y: np.ndarray) -> dict[str, float]:
    """Return calibrated validation numbers used for model selection."""
    t = fit_temperature(logits, y)
    probs = softmax(logits, t)
    from evaluation.metrics import macro_f1, recall_per_class

    rec = recall_per_class(y, probs.argmax(1))
    return {
        "macro_f1": macro_f1(y, probs.argmax(1)),
        "recall_r2l": rec[R2L],
        "recall_u2r": rec[U2R],
        "ece_before": expected_calibration_error(softmax(logits), y),
        "ece_after": expected_calibration_error(probs, y),
        "temperature": t,
    }


def rank_key(row: dict[str, Any]) -> tuple[float, float, float]:
    """Order by mean macro F1, then r2l plus u2r recall, then lower calibration error."""
    return (
        round(row["macro_f1"], 3),
        round((row["recall_r2l"] + row["recall_u2r"]) / 2, 3),
        -row["ece_after"],
    )


class Runner:
    """Holds the prepared arrays and appends every finished run to a JSON Lines log."""

    def __init__(self, feature_set: str, device: torch.device) -> None:
        self.fs = feature_set
        self.device = device
        self.data = prepare(feature_set)
        tr = self.data["train"]
        rng = np.random.default_rng(0)
        idx = []
        for c in range(len(CLASSES)):
            members = np.flatnonzero(tr["y"] == c)
            idx.append(rng.choice(members, int(round(len(members) * SEARCH_SHARE)), replace=False))
        self.sub = np.sort(np.concatenate(idx))
        self.log_path = RUNS / f"{feature_set}.jsonl"
        RUNS.mkdir(parents=True, exist_ok=True)
        self.done = {}
        if self.log_path.exists():
            for line in self.log_path.read_text().splitlines():
                row = json.loads(line)
                self.done[row["key"]] = row

    def run(
        self, key: str, config: dict[str, Any], seed: int, full: bool, checkpoint: bool = False
    ) -> dict[str, Any]:
        """Train once unless this key already finished; return its log row."""
        if key in self.done:
            return self.done[key]
        tr, va = self.data["train"], self.data["validation"]
        x, y = (tr["x"], tr["y"]) if full else (tr["x"][self.sub], tr["y"][self.sub])
        epochs, patience = (
            (FINAL_EPOCHS, FINAL_PATIENCE) if full else (SEARCH_EPOCHS, SEARCH_PATIENCE)
        )
        started = time.time()
        best = fit(
            config, x, y, va["x"], va["y"], self.data["spec"]["side"], seed, self.device,
            epochs, patience, progress=RUNS / f"{self.fs}-progress.jsonl",
        )  # fmt: skip
        row = {
            "key": key,
            "feature_set": self.fs,
            "config": {**DEFAULT_CONFIG, **config},
            "seed": seed,
            "train_rows": int(len(x)),
            "epochs_run": best["epochs_run"],
            "best_epoch": best["epoch"],
            "parameters": best["parameters"],
            "seconds": round(time.time() - started, 1),
            **validation_summary(best["logits"], va["y"]),
        }
        if checkpoint:
            path = RUNS / "checkpoints" / f"{self.fs}-{key}.pt"
            save_checkpoint(path, best, self.data["spec"], self.fs, config, seed, self.data["demo"])
            row["checkpoint"] = str(path)
        with self.log_path.open("a") as fh:
            fh.write(json.dumps(row) + "\n")
        self.done[key] = row
        log.info(
            "%s %s seed %d: val macro F1 %.4f r2l %.3f u2r %.3f in %.0fs",
            self.fs, key, seed, row["macro_f1"], row["recall_r2l"], row["recall_u2r"],
            row["seconds"],
        )  # fmt: skip
        return row


def mean_row(rows: list[dict[str, Any]]) -> dict[str, Any]:
    keys = ("macro_f1", "recall_r2l", "recall_u2r", "ece_before", "ece_after")
    out = {k: float(np.mean([r[k] for r in rows])) for k in keys}
    out["macro_f1_sd"] = float(np.std([r["macro_f1"] for r in rows]))
    out["seeds"] = [r["seed"] for r in rows]
    return out


def write_json(path: Path, key: str, value: Any) -> None:
    existing = json.loads(path.read_text()) if path.exists() else {}
    existing[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(existing, indent=1) + "\n")


def search_and_confirm(r: Runner) -> dict[str, Any]:
    """Run the random search and confirm the top configurations over three seeds."""
    rng = np.random.default_rng(2026)
    configs = [sample_config(rng) for _ in range(SEARCH_TRIALS)]
    trials = [r.run(f"search-{i:02d}", c, 0, full=False) for i, c in enumerate(configs)]
    top = sorted(range(len(trials)), key=lambda i: rank_key(trials[i]), reverse=True)
    top = top[:CONFIRM_TOP]
    confirmed = []
    for i in top:
        rows = [
            trials[i] if s == 0 else r.run(f"search-{i:02d}-seed{s}", configs[i], s, full=False)
            for s in CONFIRM_SEEDS
        ]
        confirmed.append({"trial": i, "config": configs[i], **mean_row(rows)})
    confirmed.sort(key=rank_key, reverse=True)
    chosen = confirmed[0]
    summary = {
        "feature_set": r.fs,
        "protocol": (
            f"{SEARCH_TRIALS} random configurations, one seed each, on a fixed "
            f"{int(SEARCH_SHARE * 100)}% class-stratified sample of the training split "
            f"({len(r.sub)} rows), at most {SEARCH_EPOCHS} epochs with patience "
            f"{SEARCH_PATIENCE}. The top {CONFIRM_TOP} were rerun with seeds "
            f"{list(CONFIRM_SEEDS)} and ranked by mean validation macro F1, then mean r2l and "
            "u2r recall, then calibration error after temperature scaling. Test never read."
        ),
        "device": str(r.device),
        "trials": [
            {
                k: t[k]
                for k in (
                    "key",
                    "config",
                    "macro_f1",
                    "recall_r2l",
                    "recall_u2r",
                    "ece_after",
                    "epochs_run",
                    "seconds",
                    "parameters",
                )
            }
            for t in trials
        ],  # fmt: skip
        "confirmed": confirmed,
        "chosen": {"trial": chosen["trial"], "config": chosen["config"]},
    }
    write_json(SEARCH_REPORT, r.fs, summary)
    return chosen["config"]


def final(r: Runner, config: dict[str, Any]) -> list[dict[str, Any]]:
    """Train the chosen configuration on the whole training split with five seeds."""
    rows = [r.run(f"final-seed{s}", config, s, full=True, checkpoint=True) for s in FINAL_SEEDS]
    order = sorted(rows, key=lambda row: row["macro_f1"])
    median = order[len(order) // 2]
    report = json.loads(SEARCH_REPORT.read_text())
    report[r.fs]["final"] = {
        "protocol": (
            f"chosen configuration, whole training split, seeds {list(FINAL_SEEDS)}, at most "
            f"{FINAL_EPOCHS} epochs with patience {FINAL_PATIENCE}. The shipped bundle is the "
            "seed with the median validation macro F1, never the best on test."
        ),
        "runs": [
            {
                k: row[k]
                for k in (
                    "seed",
                    "macro_f1",
                    "recall_r2l",
                    "recall_u2r",
                    "ece_before",
                    "ece_after",
                    "temperature",
                    "epochs_run",
                    "best_epoch",
                    "seconds",
                    "checkpoint",
                    "parameters",
                )
            }
            for row in rows
        ],  # fmt: skip
        "median_seed": median["seed"],
        "mean": mean_row(rows),
    }
    SEARCH_REPORT.write_text(json.dumps(report, indent=1) + "\n")
    return rows


def ablate(r: Runner, config: dict[str, Any]) -> None:
    """Rerun the chosen configuration with one part removed, three seeds each."""
    out: dict[str, Any] = {
        "feature_set": r.fs,
        "protocol": (
            "Same budget as the search (25% training sample, seeds 0 to 2). Each variant "
            "changes one thing in the chosen configuration. Validation numbers only; the "
            "test numbers are added by evaluation/final_report.py."
        ),
        "variants": {},
    }
    variants = {"full_model": {}, **ABLATIONS}
    if config.get("gamma", 2.0) == 0.0:
        # The search chose plain cross entropy, so "without focal loss" would be the full model.
        # Test the opposite instead: the same model with focal loss added.
        variants.pop("no_focal")
        variants["with_focal"] = {"gamma": 2.0}
    for name, change in variants.items():
        rows = []
        for s in CONFIRM_SEEDS:
            key = f"ablate-{name}-seed{s}"
            rows.append(r.run(key, {**config, **change}, s, full=False, checkpoint=True))
        out["variants"][name] = {
            "change": change,
            "parameters": rows[0]["parameters"],
            "checkpoints": [row["checkpoint"] for row in rows],
            **mean_row(rows),
        }
    write_json(ABLATION_REPORT, r.fs, out)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", choices=["all", "search", "final", "ablate"], default="all")
    ap.add_argument("--feature-set", choices=["full41", "lite28", "both"], default="both")
    args = ap.parse_args(argv)
    device = pick_device()
    sets = ["full41", "lite28"] if args.feature_set == "both" else [args.feature_set]
    runners = {fs: Runner(fs, device) for fs in sets}
    chosen = {}
    if args.stage in ("all", "search", "final", "ablate"):
        for fs in sets:
            chosen[fs] = search_and_confirm(runners[fs])
    if args.stage in ("all", "final"):
        for fs in sets:
            final(runners[fs], chosen[fs])
    if args.stage in ("all", "ablate") and "full41" in sets:
        ablate(runners["full41"], chosen["full41"])
    log.info("search finished")


if __name__ == "__main__":
    main()
