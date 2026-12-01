# training (role B)

Never imported by the app. Needs `requirements-train.txt` (PyTorch).

- `model.py`: IDS-MTran, written from the paper's description: three convolution branches (fine, mid, macro) with a pool, smooth and upsample denoise step, a 2-layer Transformer per branch, cross feature enrichment and a linear classifier. About 30,000 parameters.
- `train.py`: focal loss, Adam and early stopping on validation macro F1, on CPU, Apple MPS or CUDA. `--feature-set full41|lite28`, `--epochs`, `--seed`, `--smoke`.
- `export_bundle.py`: trains nothing. Fits the temperature and novelty threshold, builds `reference.json`, exports ONNX, checks parity on 5,000 test records and writes the bundle folder.

Test: `python -m training.train --smoke`, or `pytest -q tests/training` (skipped without PyTorch).
