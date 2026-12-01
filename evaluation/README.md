# evaluation (role A)

Measures the model on the test split only.

- `metrics.py`: accuracy, macro F1, recall per class, false alarm rate at 95% detection, recall on novel and known attacks, confusion matrix, reliability bins, and 95% intervals from resampling whole campaigns.
- `run_baselines.py`: the model (one bundle per seed) against a random forest and gradient boosting with three seeds each. Writes `reports/metrics.json`.
- `explanation_fidelity.py`: checks that hiding the top 3 occlusion features hurts the prediction at least twice as much as hiding 3 random ones. Writes `reports/explanation_fidelity.json`.

Inputs: bundles and the dataset. Outputs: JSON reports the Model page reads.

Test: `pytest -q tests/evaluation`.
