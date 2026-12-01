import csv
import io
import json

import pytest

from idsc.core.schema import Prediction
from idsc.store.sqlite import Store
from tests.conftest import make_event


def pred(e, score=0.9, flags=("alert",)):
    return Prediction(
        e.event_id, "m", {"normal": 1 - score, "dos": score}, "dos", score, 0.1, list(flags), 1.0
    )


def test_retention_keeps_newest_rows():
    s = Store(store_max=10)
    events = [make_event(i) for i in range(25)]
    s.add(events, [pred(e) for e in events])
    assert s.count() == 10
    assert s.recent(1)[0]["event_id"] == events[-1].event_id


def test_verdicts_and_feedback_export():
    s = Store()
    events = [make_event(i) for i in range(3)]
    s.add(events, [pred(e) for e in events])
    assert s.feedback_csv() == ""
    s.set_verdict(events[0].event_id, "confirmed")
    s.set_verdict(events[1].event_id, "false_positive")
    rows = list(csv.DictReader(io.StringIO(s.feedback_csv())))
    assert [r["verdict"] for r in rows] == ["confirmed", "false_positive"]
    assert "serror_rate" in rows[0]
    with pytest.raises(ValueError):
        s.set_verdict(events[2].event_id, "maybe")


def test_alerts_and_features():
    s = Store()
    a, b = make_event(1), make_event(2)
    s.add([a, b], [pred(a), pred(b, 0.1, [])])
    assert [r["event_id"] for r in s.alerts()] == [a.event_id]
    assert len(s.recent_features()) == 2 and s.get(b.event_id)["alert"] == 0
    s.clear()
    assert s.count() == 0


def test_since_returns_only_newer_events_oldest_first():
    s = Store()
    events = [make_event(i) for i in range(5)]
    s.add(events, [pred(e) for e in events])
    first = s.recent(5)[-1]["seq"]
    rows = s.since(first + 1)
    assert [r["seq"] for r in rows] == [first + 2, first + 3, first + 4]
    assert set(rows[0]) == {
        "seq", "ts", "source_kind", "source_id", "src", "dst", "label", "pred", "attack_score",
        "novelty_score", "alert", "unfamiliar", "probs", "meta", "event_id",
    }  # fmt: skip
    assert [r["seq"] for r in s.since(0, limit=2)] == [first + 3, first + 4]


def test_since_can_filter_by_range_attacker():
    s = Store()
    events = [make_event(i) for i in range(4)]
    for i, e in enumerate(events):
        e.source_kind, e.meta = "range", {"attacker": "neo" if i % 2 else "trinity"}
    s.add(events, [pred(e) for e in events])
    assert len(s.since(0, attacker="neo")) == 2
    assert json.loads(s.since(0, attacker="neo")[0]["meta"])["attacker"] == "neo"
