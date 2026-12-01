"""Train IDS-MTran on IDS-Synth and save a checkpoint.

python -m training.train --feature-set lite28 --epochs 40 --seed 0
python -m training.train --smoke   # a tiny subset, proves the loop works in under a minute

training/search.py drives the same fit() for the hyperparameter search, the final seeds
and the ablations.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch

from evaluation.metrics import macro_f1, recall_per_class
from idsc.core.preprocess import fit_preprocess, transform
from idsc.core.schema import BUNDLE_FEATURE_SETS, CLASSES, FEATURE_SETS, get_logger
from idsc.data.loader import default_dataset, labels, records, splits
from training.model import BRANCHES, IDSMTran, focal_loss, parameter_count

log = get_logger("train")

# The configuration the first build used; search.py replaces it with the searched one.
DEFAULT_CONFIG: dict[str, Any] = {
    "lr": 1e-3,
    "weight_decay": 0.0,
    "dropout": 0.1,
    "dim": 16,
    "heads": 2,
    "gamma": 2.0,
    "class_weights": "none",
    "batch": 256,
    "smoothing": 0.0,
    "cfe": True,
    "pwp": True,
    "transformer": True,
    "branches": list(BRANCHES),
}


def pick_device() -> torch.device:
    """Return CUDA, then Apple MPS, then CPU, whichever is available first."""
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def build_model(side: int, config: dict[str, Any]) -> IDSMTran:
    """Return an untrained model for a configuration."""
    c = {**DEFAULT_CONFIG, **config}
    return IDSMTran(
        side,
        len(CLASSES),
        dim=c["dim"],
        ff=4 * c["dim"],
        heads=c["heads"],
        dropout=c["dropout"],
        cfe=c["cfe"],
        pwp=c["pwp"],
        transformer=c["transformer"],
        branches=tuple(c["branches"]),
    )


def predict(model: IDSMTran, x: np.ndarray, device: torch.device, batch: int = 2048) -> np.ndarray:
    """Return logits for a whole array in batches."""
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(x), batch):
            out.append(model(torch.from_numpy(x[i : i + batch]).to(device)).float().cpu().numpy())
    return np.concatenate(out)


def prepare(feature_set: str, df=None) -> dict[str, Any]:
    """Fit preprocessing on the training split and return arrays for every split."""
    if df is None:
        df, demo = default_dataset()
    else:
        demo = False
    parts = splits(df)
    event_set = BUNDLE_FEATURE_SETS[feature_set]
    train = parts["train"]
    services = sorted(set(df["service"].astype(str)) | {"other"})
    spec = fit_preprocess(
        {c: train[c].to_numpy() for c in FEATURE_SETS[event_set] if c in train}, event_set, services
    )
    data: dict[str, Any] = {"spec": spec, "demo": demo, "feature_set": feature_set}
    for name, frame in parts.items():
        data[name] = {
            "x": transform(spec, records(frame, event_set)),
            "y": labels(frame),
            "groups": frame["group_id"].to_numpy(),
            "novel": frame["novel_attack"].to_numpy().astype(bool),
            "frame": frame,
        }
    return data


def class_weight(y: np.ndarray, mode: str) -> torch.Tensor | None:
    """Return per-class loss weights, or None for unweighted."""
    if mode == "none":
        return None
    counts = np.bincount(y, minlength=len(CLASSES)).astype(np.float64)
    w = np.sqrt(counts.sum() / np.maximum(counts, 1))
    return torch.tensor(w / w.mean(), dtype=torch.float32)


def fit(
    config: dict[str, Any],
    x_tr: np.ndarray,
    y_tr: np.ndarray,
    x_va: np.ndarray,
    y_va: np.ndarray,
    side: int,
    seed: int,
    device: torch.device,
    max_epochs: int = 20,
    patience: int = 5,
    progress: Path | None = None,
) -> dict[str, Any]:
    """Train one model with cosine decay and early stopping on validation macro F1.

    Returns the best state, its validation logits and the per-epoch history.
    """
    c = {**DEFAULT_CONFIG, **config}
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = build_model(side, c).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=c["lr"], weight_decay=c["weight_decay"])
    steps = max_epochs * int(np.ceil(len(x_tr) / c["batch"]))
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, c["lr"], total_steps=steps, pct_start=0.15)
    weight = class_weight(y_tr, c["class_weights"])
    weight = weight.to(device) if weight is not None else None
    x_dev = torch.from_numpy(x_tr).to(device)
    y_dev = torch.from_numpy(y_tr).long().to(device)

    best = {"f1": -1.0, "state": None, "logits": None, "epoch": 0}
    history, stale, started = [], 0, time.time()
    for epoch in range(1, max_epochs + 1):
        model.train()
        order = torch.from_numpy(rng.permutation(len(x_tr))).to(device)
        for i in range(0, len(order), c["batch"]):
            idx = order[i : i + c["batch"]]
            opt.zero_grad()
            loss = focal_loss(model(x_dev[idx]), y_dev[idx], c["gamma"], weight, c["smoothing"])
            loss.backward()
            opt.step()
            sched.step()
        logits = predict(model, x_va, device)
        f1 = macro_f1(y_va, logits.argmax(1))
        history.append({"epoch": epoch, "val_macro_f1": f1, "seconds": time.time() - started})
        if progress is not None:
            with progress.open("a") as fh:
                fh.write(json.dumps({"seed": seed, **history[-1]}) + "\n")
        if f1 > best["f1"]:
            best = {
                "f1": f1,
                "state": {k: v.detach().cpu().clone() for k, v in model.state_dict().items()},
                "logits": logits,
                "epoch": epoch,
            }
            stale = 0
        else:
            stale += 1
            if stale >= patience:
                break
    best["history"] = history
    best["epochs_run"] = len(history)
    best["parameters"] = parameter_count(model)
    best["recall"] = recall_per_class(y_va, best["logits"].argmax(1))
    return best


def save_checkpoint(
    path: Path,
    best: dict[str, Any],
    spec: dict[str, Any],
    feature_set: str,
    config: dict[str, Any],
    seed: int,
    demo: bool,
    smoke: bool = False,
) -> Path:
    """Write a checkpoint that export_bundle.py can turn into a bundle."""
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "state_dict": best["state"],
            "preprocess": spec,
            "feature_set": feature_set,
            "classes": CLASSES,
            "config": {**DEFAULT_CONFIG, **config},
            "seed": seed,
            "epochs_run": best["epochs_run"],
            "best_epoch": best["epoch"],
            "best_val_macro_f1": best["f1"],
            "data_demo": demo,
            "smoke": smoke,
            "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        path,
    )
    return path


def main(argv: list[str] | None = None) -> Path:
    """Train one model and return the checkpoint path."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--feature-set", choices=list(BUNDLE_FEATURE_SETS), default="lite28")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--config", type=Path, default=None, help="JSON configuration file")
    ap.add_argument("--patience", type=int, default=6)
    ap.add_argument("--smoke", action="store_true", help="tiny subset and one epoch")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    config = json.loads(args.config.read_text()) if args.config else {}
    data = prepare(args.feature_set)
    tr, va = data["train"], data["validation"]
    x_tr, y_tr, x_va, y_va = tr["x"], tr["y"], va["x"], va["y"]
    if args.smoke:
        rng = np.random.default_rng(args.seed)
        a = rng.choice(len(x_tr), min(len(x_tr), 1500), replace=False)
        b = rng.choice(len(x_va), min(len(x_va), 1500), replace=False)
        x_tr, y_tr, x_va, y_va = x_tr[a], y_tr[a], x_va[b], y_va[b]
        args.epochs = 1
    device = pick_device()
    log.info("device %s, %d training rows, demo=%s", device, len(x_tr), data["demo"])
    best = fit(
        config, x_tr, y_tr, x_va, y_va, data["spec"]["side"], args.seed, device,
        args.epochs, args.patience,
    )  # fmt: skip
    log.info("best validation macro F1 %.4f at epoch %d", best["f1"], best["epoch"])
    out = args.out or Path("checkpoints") / f"{args.feature_set}-seed{args.seed}.pt"
    save_checkpoint(
        out, best, data["spec"], args.feature_set, config, args.seed, data["demo"], args.smoke
    )
    log.info("saved %s", out)
    return out


if __name__ == "__main__":
    main()
