from idsc.core.explain import occlusion, sentence
from tests.conftest import make_features


def test_occlusion_ranks_real_features(lite_bundle):
    ranking = occlusion(lite_bundle, make_features(serror_rate=1.0, count=300), top=5)
    assert len(ranking) == 5
    names = [n for n, _ in ranking]
    assert set(names) <= set(lite_bundle.preprocess["features"])
    drops = [d for _, d in ranking]
    assert drops == sorted(drops, reverse=True)


def test_sentence_is_plain_english():
    s = sentence("dos", [("serror_rate", 0.4), ("count", 0.2), ("flag", 0.0)])
    assert s.startswith("The model chose dos") and "serror rate and count" in s
    assert "spread out" in sentence("normal", [("count", 0.0)])
