"""The Range hub: joining, roles on every action, caps, fair sharing and the kill switch."""

import threading
import time

import pytest

from idsc.auth.roles import ADMIN, REDTEAM, VIEWER, Actor
from idsc.core.schema import Event
from idsc.service.baseline import BaselineRecorder
from idsc.service.range_hub import RangeHub

ADMIN_ACTOR = Actor(ADMIN, "exam", "admin-token")
FLOOD = {
    "scenario": "syn_flood",
    "target": "web server",
    "intensity": 5,
    "duration_s": 30,
    "stealth": "low",
}


@pytest.fixture
def hub(lite_bundle, full_bundle):
    h = RangeHub(
        {"network": lite_bundle, "network_host": full_bundle}, seed=0, threaded=False, warm_s=600
    )
    h.admin_configured = True
    yield h
    h.close()


def code(hub):
    return hub.status(ADMIN_ACTOR)["code"]


def test_join_rules(hub):
    with pytest.raises(PermissionError):
        hub.join("t1", "neo", "WRONG")
    a = hub.join("t1", "neo", code(hub))
    assert a.role == REDTEAM and a.name == "neo"
    with pytest.raises(ValueError):
        hub.join("t2", "NEO", code(hub))  # unique while online, ignoring case
    with pytest.raises(ValueError):
        hub.join("t3", "<script>", code(hub))
    hub.set_config(ADMIN_ACTOR, mode="closed")
    with pytest.raises(PermissionError):
        hub.join("t4", "trinity", code(hub))
    hub.set_config(ADMIN_ACTOR, mode="open")
    assert hub.join("t4", "trinity", "").name == "trinity"


def test_range_stays_closed_without_an_admin(hub):
    hub.admin_configured = False
    hub.set_config(ADMIN_ACTOR, mode="open")
    with pytest.raises(PermissionError):
        hub.join("t1", "neo", "")


def test_every_action_checks_the_role(hub):
    red = hub.join("t1", "neo", code(hub))
    viewer = Actor(VIEWER, "guest", "v")
    for call in (
        lambda: hub.set_config(red, mode="open"),
        lambda: hub.pause(red),
        lambda: hub.kick(red, "neo"),
        lambda: hub.clear(viewer),
        lambda: hub.set_config(viewer, scale=5),
        lambda: hub.launch(ADMIN_ACTOR, FLOOD),
        lambda: hub.launch(viewer, FLOOD),
        lambda: hub.attacker_table(red),
        lambda: hub.audit_rows(red),
        lambda: hub.status(None),
    ):
        with pytest.raises(PermissionError):
            call()
    assert "code" not in hub.status(red) and "code" not in hub.status(viewer)


def test_invalid_requests_and_settings_are_refused(hub):
    red = hub.join("t1", "neo", code(hub))
    for bad in ({**FLOOD, "target": "192.168.0.1"}, {**FLOOD, "intensity": 9}, {"scenario": "x"}):
        with pytest.raises(ValueError):
            hub.launch(red, bad)
    for bad in ({"scale": 0}, {"scale": 31}, {"global_eps": 10**6}, {"mode": "public"}, {"x": 1}):
        with pytest.raises(ValueError):
            hub.set_config(ADMIN_ACTOR, **bad)


def test_campaign_caps_and_cooldown(hub):
    red = hub.join("t1", "neo", code(hub))
    hub.launch(red, FLOOD)
    with pytest.raises(PermissionError, match="Cooling down"):
        hub.launch(red, FLOOD)
    hub.attackers["t1"].last_launch -= 10
    hub.launch(red, FLOOD)
    hub.attackers["t1"].last_launch -= 10
    with pytest.raises(PermissionError, match="2 campaigns"):
        hub.launch(red, FLOOD)


def test_red_teamers_see_only_their_own_events(hub):
    neo = hub.join("t1", "neo", code(hub))
    tri = hub.join("t2", "trinity", code(hub))
    hub.launch(neo, FLOOD)
    hub.launch(tri, {**FLOOD, "scenario": "port_scan"})
    now = time.monotonic()
    for i in range(20):
        hub.tick(now + i * 0.1)
    mine = hub.events_since(neo, 0)
    assert mine and {r["source_id"] for r in mine} == {"neo"}
    other = hub.events_since(tri, 0)[0]["event_id"]
    assert hub.event(neo, other) is None
    assert {"neo", "trinity"} <= {r["source_id"] for r in hub.events_since(ADMIN_ACTOR, 0)}


def test_global_cap_is_shared_fairly(hub):
    hub.set_config(ADMIN_ACTOR, global_eps=50, background_eps=0, max_attackers=10)
    hub.attackers.clear()
    players = [hub.join(f"t{i}", f"player{i}", code(hub)) for i in range(5)]
    for p in players:
        hub.launch(p, FLOOD)  # 5 x 40 asked against a cap of 50
    now = hub.last_tick = time.monotonic()
    for i in range(1, 101):
        hub.tick(now + i * 0.1)
    sent = [c.sent for c in hub.campaigns.values()]
    assert sum(sent) == pytest.approx(500, rel=0.05)  # 50 a second for 10 seconds
    assert max(sent) - min(sent) <= 2  # equal requests get equal shares
    assert hub.status(ADMIN_ACTOR)["busy"] and all(c.skipped > 0 for c in hub.campaigns.values())


def test_kill_switch_halts_within_one_second(hub):
    hub.threaded = True
    red = hub.join("t1", "neo", code(hub))
    hub.launch(red, FLOOD)
    hub.watch(ADMIN_ACTOR)
    time.sleep(0.6)
    assert hub.store.count() > 0
    hub.pause(ADMIN_ACTOR)
    time.sleep(0.15)  # one tick at most may finish
    stored = hub.store.count()
    time.sleep(1.0)
    assert hub.store.count() == stored and not hub.campaigns
    with pytest.raises(PermissionError):
        hub.launch(red, FLOOD)


def test_close_leaves_no_thread(hub):
    hub.threaded = True
    hub.watch(ADMIN_ACTOR)
    assert any(t.name == "idsc-range" for t in threading.enumerate())
    hub.close()
    assert not hub.thread.is_alive()


def test_kick_and_audit_hold_no_addresses(hub):
    red = hub.join("t1", "neo", code(hub))
    hub.launch(red, FLOOD)
    hub.kick(ADMIN_ACTOR, "neo")
    assert not hub.attackers and not hub.campaigns
    rows = hub.audit_rows(ADMIN_ACTOR)
    assert [r["action"] for r in rows][:2] == ["joined", "launched"]
    allowed = {"time", "who", "action", "scenario", "target", "intensity", "duration_s",
               "stealth", "setting", "value"}  # fmt: skip
    assert all(set(r) <= allowed for r in rows)


def test_range_events_never_reach_a_baseline():
    rec = BaselineRecorder(minutes=1, min_records=1, old_threshold=0.5)
    e = Event("range", "neo", "2026-01-05T10:00:00.000Z", "full41", {"duration": 0}, label="dos")
    from idsc.core.schema import Prediction

    p = Prediction(e.event_id, "m", {}, "dos", 0.9, 0.1, ["alert"], 1.0)
    rec.add([e], [p])
    assert rec.scores == [] and rec.values == {}
