import numpy as np

from idsc.core.calibration import fit_temperature, softmax
from idsc.core.novelty import fit_novelty_threshold, novelty_scores


def test_softmax_rows_sum_to_one():
    p = softmax(np.array([[1.0, 2.0, 3.0], [1000.0, 0.0, -1000.0]]))
    assert np.allclose(p.sum(1), 1.0) and np.isfinite(p).all()


def test_fit_temperature_recovers_a_known_temperature():
    rng = np.random.default_rng(0)
    logits = rng.normal(0, 3, (20000, 5))
    true_t = 2.0
    p = softmax(logits, true_t)
    labels = np.array([rng.choice(5, p=row) for row in p])
    assert abs(fit_temperature(logits, labels) - true_t) < 0.2


def test_novelty_threshold_flags_at_most_five_percent():
    probs = softmax(np.random.default_rng(1).normal(0, 2, (5000, 5)))
    scores = novelty_scores(probs)
    threshold = fit_novelty_threshold(scores)
    assert np.mean(scores > threshold) <= 0.05


def test_demo_bundle_meets_the_novelty_rule(lite_bundle, full_bundle):
    for b in (lite_bundle, full_bundle):
        assert b.metrics["novelty"]["validation_known_flagged_share"] <= 0.05
