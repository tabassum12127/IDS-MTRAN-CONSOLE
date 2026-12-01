import numpy as np

from evaluation.metrics import (
    accuracy,
    confusion,
    far_at_detection,
    group_interval,
    macro_f1,
    summarise,
)


def test_basic_metrics():
    y = np.array([0, 0, 1, 1, 2])
    p = np.array([0, 1, 1, 1, 2])
    assert confusion(y, p).sum() == 5 and confusion(y, p)[0, 1] == 1
    assert accuracy(y, p) == 0.8
    assert abs(macro_f1(y, p) - np.mean([2 / 3, 0.8, 1.0])) < 1e-9


def test_false_alarm_rate_at_95_detection():
    score = np.r_[np.linspace(0, 0.4, 100), np.linspace(0.5, 1, 100)]
    attack = np.r_[np.zeros(100, bool), np.ones(100, bool)]
    assert far_at_detection(score, attack) == 0.0


def test_group_interval_brackets_the_point_value():
    rng = np.random.default_rng(0)
    x = rng.random(1000)
    groups = np.repeat(np.arange(50), 20)
    lo, hi = group_interval(lambda i: float(x[i].mean()), groups)
    assert lo <= x.mean() <= hi


def test_summarise_has_every_field():
    probs = np.random.default_rng(0).dirichlet(np.ones(5), 200)
    y = np.random.default_rng(1).integers(0, 5, 200)
    out = summarise(probs, y, np.repeat(np.arange(20), 10), np.zeros(200, bool))
    assert {
        "accuracy",
        "macro_f1",
        "far_at_95_detection",
        "recall_per_class",
        "confusion",
        "reliability",
    } <= set(out)
