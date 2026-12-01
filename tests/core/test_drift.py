import numpy as np

from idsc.core.drift import band, build_reference, psi


def test_same_distribution_is_stable():
    rng = np.random.default_rng(0)
    ref = build_reference(rng.normal(0, 1, 5000).tolist(), categorical=False)
    assert psi(ref, rng.normal(0, 1, 5000).tolist()) < 0.1


def test_shifted_distribution_is_major():
    rng = np.random.default_rng(0)
    ref = build_reference(rng.normal(0, 1, 5000).tolist(), categorical=False)
    assert psi(ref, rng.normal(1.5, 1, 5000).tolist()) > 0.25


def test_categorical_shares_and_unseen_categories():
    ref = build_reference(["tcp"] * 80 + ["udp"] * 20, categorical=True)
    assert psi(ref, ["tcp"] * 80 + ["udp"] * 20) < 0.01
    assert psi(ref, ["icmp"] * 100) > 0.25


def test_bands():
    assert (band(0.05), band(0.2), band(0.3)) == ("stable", "moderate", "major")


def test_empty_values_give_zero():
    assert psi(build_reference([1, 2, 3], categorical=False), []) == 0.0
