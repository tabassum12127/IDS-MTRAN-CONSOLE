"""The viewport payload: every new event is sent, nothing is sampled, Range rows carry names."""

import json

from idsc.service.range_hub import RANGE_LANES, lane_of
from idsc.ui.fx.fx import LANES, lane, payload


def row(seq, pred="normal", alert=0, unfamiliar=0, dst="h1", kind="replay", meta=None):
    return {
        "seq": seq, "ts": f"2026-11-01T14:40:{seq % 60:02d}.000000Z", "source_kind": kind,
        "source_id": "x", "src": "s", "dst": dst, "label": "normal", "pred": pred,
        "attack_score": 0.9 if alert else 0.1, "novelty_score": 0.2, "alert": alert,
        "unfamiliar": unfamiliar, "probs": "{}", "meta": json.dumps(meta) if meta else None,
        "event_id": f"e{seq}",
    }  # fmt: skip


def test_every_event_is_sent_in_order():
    rows = [row(i) for i in range(500)] + [row(500 + i, "dos", alert=1) for i in range(40)]
    p = payload(rows, "live", 1.0)
    assert len(p["events"]) == 540
    assert [e[0] for e in p["events"]] == list(range(540))
    assert p["origins"] == ["Replay"] and len(p["lanes"]) == LANES


def test_range_rows_use_named_lanes_and_codenames():
    rows = [
        row(
            1,
            "dos",
            1,
            kind="range",
            dst="web-01",
            meta={"attacker": "neo", "scenario": "syn_flood"},
        ),
        row(2, kind="range", dst="ws-07", meta={"attacker": "background"}),
    ]
    p = payload(rows, "console", 1.0)
    assert p["lanes"] == RANGE_LANES
    assert p["origins"] == ["neo", "Background"]
    assert p["events"][0][5] == lane_of("web-01") == 0 and p["events"][0][10] == "syn_flood"
    assert p["events"][1][5] == RANGE_LANES.index("workstations") and p["events"][1][10] == ""


def test_lane_is_a_stable_bucket_of_the_destination():
    assert lane("abc") == lane("abc")
    assert 0 <= lane(None) < LANES
    assert len({lane(f"host{i}") for i in range(200)}) == LANES


def test_empty_tick():
    assert payload([], "live", 1.0)["events"] == []
