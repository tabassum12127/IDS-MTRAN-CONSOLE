# 0001 Serve the model with ONNX Runtime, not PyTorch

Status: accepted. Owner: role B.

## Context

The hosted app must start in under a minute after a cold wake and stay under 512 MB on Render's free tier. PyTorch alone is about 1 GB installed and imports slowly. The app only needs to run a trained model forward, never to train it.

## Decision

Training stays in PyTorch (`training/`, installed from `requirements-train.txt`). `training/export_bundle.py` exports the model to ONNX, and the app runs it with ONNX Runtime on the CPU with one thread. `torch.onnx.export` is called with `dynamo=False` (the TorchScript exporter): the newer exporter needs the extra `onnxscript` package, and the older one exports this model with a maximum difference of about 5e-6. PyTorch prints a deprecation warning for it, which is silenced in the export script.

Every bundle carries 256 inputs with their PyTorch outputs. `idsc/core/bundle.py` re-runs them at load time and refuses the bundle if any output differs by 1e-4 or more, or any class differs.

## Consequences

- Hosted memory measured at about 370 MB peak for the whole app (`reports/bench.json`).
- The app cannot be fine-tuned online; retraining means a new bundle.
- If a future PyTorch removes the TorchScript exporter, install `onnxscript` and switch to `dynamo=True`; the parity check will say whether the result is equivalent.
