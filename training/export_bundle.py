"""Turn a training checkpoint into a verified model bundle. Trains nothing.

python -m training.export_bundle --checkpoint checkpoints/lite28-seed0.pt --version 1.0.0
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
import warnings
from pathlib import Path

import numpy as np
import torch

from evaluation.metrics import summarise
from idsc.core.bundle import load_bundle
from idsc.core.calibration import fit_temperature, softmax
from idsc.core.drift import build_reference
from idsc.core.novelty import fit_novelty_threshold, novelty_scores
from idsc.core.preprocess import transform
from idsc.core.schema import CATEGORICAL, get_logger
from idsc.data.loader import default_dataset, labels, records, splits
from training.model import parameter_count
from training.train import build_model, predict

log = get_logger("export")
PARITY_RECORDS, PARITY_SAMPLES = 5000, 256


def git_commit() -> str:
    """Return the current commit, or unknown outside a repository."""
    import subprocess

    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def export(
    checkpoint: Path,
    out_dir: Path,
    version: str,
    demo: bool = False,
    seeds: list[int] | None = None,
) -> Path:
    """Write models/<name>-<version>/ from a checkpoint and return its path."""
    ckpt = torch.load(checkpoint, map_location="cpu", weights_only=False)
    spec, name = ckpt["preprocess"], ckpt["feature_set"]
    event_set = spec["feature_set"]
    demo = demo or ckpt["data_demo"]
    model = build_model(spec["side"], ckpt.get("config", {}))
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    cpu = torch.device("cpu")

    df, data_demo = default_dataset()
    parts = splits(df)
    val, test = parts["validation"], parts["test"]
    x_va = transform(spec, records(val, event_set))
    x_te = transform(spec, records(test, event_set))
    lg_va, lg_te = predict(model, x_va, cpu), predict(model, x_te, cpu)

    temperature = fit_temperature(lg_va, labels(val))
    p_va = softmax(lg_va, temperature)
    from evaluation.metrics import expected_calibration_error

    calibration_error = {
        "validation_before": expected_calibration_error(softmax(lg_va), labels(val)),
        "validation_after": expected_calibration_error(p_va, labels(val)),
        "test_before": expected_calibration_error(softmax(lg_te), labels(test)),
        "test_after": expected_calibration_error(softmax(lg_te, temperature), labels(test)),
    }
    novelty_threshold = fit_novelty_threshold(novelty_scores(p_va))
    flagged_share = float(np.mean(novelty_scores(p_va) > novelty_threshold))

    folder = out_dir / f"{name}-{version}"
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)  # see docs/adr/0001
        torch.onnx.export(
            model, (torch.from_numpy(x_te[:2]),), str(folder / "model.onnx"),
            input_names=["x"], output_names=["logits"], dynamo=False, opset_version=18,
            dynamic_axes={"x": {0: "n"}, "logits": {0: "n"}},
        )  # fmt: skip

    import onnxruntime as ort

    session = ort.InferenceSession(str(folder / "model.onnx"), providers=["CPUExecutionProvider"])
    n = min(PARITY_RECORDS, len(x_te))
    got = session.run(None, {"x": x_te[:n]})[0]
    parity = {
        "records": n,
        "max_abs_diff": float(np.max(np.abs(got - lg_te[:n]))),
        "class_agreement": float(np.mean(got.argmax(1) == lg_te[:n].argmax(1))),
    }
    pick = np.random.default_rng(0).choice(len(x_te), min(PARITY_SAMPLES, len(x_te)), replace=False)
    np.savez_compressed(folder / "parity_samples.npz", x=x_te[pick], logits=lg_te[pick])

    train = parts["train"].sample(min(len(parts["train"]), 20000), random_state=0)
    reference = {"features": {}, "baseline": {}}
    for f in spec["features"]:
        cat = f in CATEGORICAL
        reference["features"][f] = build_reference(train[f].tolist(), cat)
        reference["baseline"][f] = str(train[f].mode()[0]) if cat else float(train[f].median())

    metrics = summarise(
        softmax(lg_te, temperature),
        labels(test),
        test["group_id"].to_numpy(),
        test["novel_attack"].to_numpy().astype(bool),
    )
    metrics["novelty"] = {
        "threshold": novelty_threshold,
        "validation_known_flagged_share": flagged_share,
    }
    metrics["split"] = "test"
    metrics["demo"] = demo
    metrics["calibration_error"] = calibration_error

    card = {
        "name": name,
        "version": version,
        "feature_set": name,
        "event_feature_set": event_set,
        "demo": demo,
        "training_data": "demo stand-in (random)"
        if data_demo
        else "IDS-Synth (simulated office network)",
        "trained_at": ckpt["trained_at"],
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "parameters": parameter_count(model),
        "seed": ckpt["seed"],
        "epochs_run": ckpt["epochs_run"],
        "best_val_macro_f1": ckpt["best_val_macro_f1"],
        "smoke": ckpt.get("smoke", False),
        "parity": parity,
        "model": "IDS-MTran, implemented from the paper (team code not supplied)",
        "config": ckpt.get("config", {}),
        "seeds_trained": seeds or [ckpt["seed"]],
        "selection": "median validation macro F1 of the seeds trained, never the best on test",
        "git_commit": git_commit(),
        "calibration_error": calibration_error,
    }
    files = {
        "preprocess.json": spec,
        "calibration.json": {"temperature": temperature, "novelty_threshold": novelty_threshold},
        "reference.json": reference,
        "classes.json": ckpt["classes"],
        "metrics.json": metrics,
        "model_card.json": card,
    }
    for fname, data in files.items():
        (folder / fname).write_text(json.dumps(data, indent=1) + "\n")
    load_bundle(folder)  # refuses the folder if parity or any file is wrong
    log.info("wrote %s (parity max diff %.2e)", folder, parity["max_abs_diff"])
    return folder


def main(argv: list[str] | None = None) -> None:
    """Parse arguments and export one bundle."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--checkpoint", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, default=Path("models"))
    ap.add_argument("--version", default="1.0.0")
    ap.add_argument("--demo", action="store_true", help="mark the bundle as demo")
    args = ap.parse_args(argv)
    export(args.checkpoint, args.out_dir, args.version, args.demo)


if __name__ == "__main__":
    main()
