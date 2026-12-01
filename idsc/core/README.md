# idsc/core (role B)

The contracts and the model runtime. Every other package imports from here, and this package imports nothing from the project.

- `schema.py`: the `Event` and `Prediction` records (format `ids-event/1`), the 41 feature names, the class list and `IdscError`.
- `bundle.py`: loads a bundle folder, checks every file and refuses it if ONNX outputs differ from the stored PyTorch outputs by 1e-4 or more.
- `preprocess.py`: turns feature dictionaries into the square matrix the model reads, exactly as `preprocess.json` says.
- `scoring.py`: one ONNX call per batch, then calibrated probabilities, attack score and flags.
- `calibration.py`, `novelty.py`: temperature scaling and the 95th percentile novelty threshold.
- `explain.py`: occlusion explanations. `drift.py`: PSI.

Inputs: a bundle folder and events. Outputs: predictions.

Test: `pytest -q tests/core` (includes gate C3, `test_parity.py`).
