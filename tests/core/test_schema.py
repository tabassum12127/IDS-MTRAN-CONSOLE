import pytest

from idsc.core.schema import CONTENT_FEATURES, FEATURE_SETS, KDD_FEATURES, Event, IdscError
from tests.conftest import make_event


def test_feature_sets_have_expected_sizes():
    assert len(KDD_FEATURES) == 41 and len(set(KDD_FEATURES)) == 41
    assert len(CONTENT_FEATURES) == 13
    assert len(FEATURE_SETS["live28"]) == 28


def test_event_round_trips_through_json():
    e = make_event(3)
    back = Event.from_json(e.to_json())
    assert back.to_json() == e.to_json()


def test_event_rejects_other_formats():
    d = make_event().to_json() | {"schema": "something/2"}
    with pytest.raises(IdscError):
        Event.from_json(d)


def test_meta_is_optional_and_closed():
    import pytest

    from idsc.core.schema import Event, IdscError

    e = Event(
        "range",
        "neo",
        "2026-01-05T10:00:00.000Z",
        "full41",
        {},
        meta={"attacker": "neo", "scenario": "syn_flood", "target": "web server", "sim_scale": 10},
    )
    d = e.to_json()
    assert d["schema"] == "ids-event/1" and d["meta"]["attacker"] == "neo"
    assert Event.from_json(d).meta == d["meta"]
    plain = Event("replay", "x", "t", "live28", {})
    assert "meta" not in plain.to_json()
    with pytest.raises(IdscError):
        Event.from_json({**d, "meta": {"attacker": "neo", "address": "10.0.0.1"}})
