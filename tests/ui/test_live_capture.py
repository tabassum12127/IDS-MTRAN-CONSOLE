"""The My laptop source: who may see it, the consent gate, the sensor card, shift and wording."""

from __future__ import annotations

import dataclasses
import json
import time

import pytest

from idsc.auth.roles import ADMIN, REDTEAM, VIEWER, Actor
from idsc.capture import cmd
from idsc.core.schema import Prediction
from idsc.store.sqlite import Store
from idsc.ui import access, components, copy, laptop
from idsc.ui.fx import fx
from tests.conftest import make_event
from tools.smoke import run_page

ADMIN_ACTOR = Actor(ADMIN, "a", "t")


@pytest.fixture
def local(monkeypatch, tmp_path):
    monkeypatch.setenv("IDSC_LIVE", str(tmp_path / "live/events.jsonl"))  # not this computer's
    monkeypatch.setenv("IDSC_LOCAL_CAPTURE", "1")
    monkeypatch.setenv("IDSC_HOSTED", "0")
    monkeypatch.setattr(access, "server_address", lambda: "127.0.0.1")


def test_guard_needs_all_four_conditions(settings, monkeypatch):
    on = dataclasses.replace(settings, local_capture=True, hosted=False)
    monkeypatch.setattr(access, "server_address", lambda: "127.0.0.1")
    assert access.live_capture_block(on, ADMIN_ACTOR) is None
    assert (
        access.live_capture_block(dataclasses.replace(on, local_capture=False), ADMIN_ACTOR)
        == copy.LIVE_OFF
    )
    assert (
        access.live_capture_block(dataclasses.replace(on, hosted=True), ADMIN_ACTOR)
        == copy.HOSTED_LIVE
    )
    for role in (VIEWER, REDTEAM):
        assert access.live_capture_block(on, Actor(role, "v", "t")) == copy.LIVE_ADMIN_ONLY
    assert access.live_capture_block(on, None) == copy.LIVE_ADMIN_ONLY
    for address in ("", "0.0.0.0", "192.0.2.5"):
        monkeypatch.setattr(access, "server_address", lambda a=address: a)
        assert access.live_capture_block(on, ADMIN_ACTOR) == copy.LIVE_NOT_LOOPBACK


def _choose_laptop(at):
    at.button_group(key="source_kind").set_value("live").run()
    return at


def test_variable_unset_hides_the_panel_and_gives_the_reason(monkeypatch):
    monkeypatch.delenv("IDSC_LOCAL_CAPTURE", raising=False)
    monkeypatch.setenv("IDSC_HOSTED", "0")
    at = _choose_laptop(run_page("live", fill=False))
    assert any(copy.LIVE_OFF in i.value for i in at.info)
    assert not [c for c in at.checkbox if c.key == "live_consent"]
    assert next(b for b in at.button if b.label == "Start").disabled


def test_not_loopback_hides_the_panel(monkeypatch):
    monkeypatch.setenv("IDSC_LOCAL_CAPTURE", "1")
    monkeypatch.setenv("IDSC_HOSTED", "0")
    monkeypatch.setattr(access, "server_address", lambda: "0.0.0.0")
    at = _choose_laptop(run_page("live", fill=False))
    assert any(copy.LIVE_NOT_LOOPBACK in i.value for i in at.info)
    assert not [c for c in at.checkbox if c.key == "live_consent"]


def test_viewer_never_sees_the_source(local):
    at = run_page("live", fill=False, role="viewer")
    assert not at.exception
    assert "live" not in at.button_group(key="source_kind").options


def test_consent_comes_before_the_steps_and_the_start_button(local):
    at = _choose_laptop(run_page("live", fill=False))
    consent = next(c for c in at.checkbox if c.key == "live_consent")
    assert consent.label == copy.CONSENT
    assert next(b for b in at.button if b.label == "Start").disabled
    assert not any(copy.LIVE_LAUNCHER in c.value for c in at.code)
    consent.check().run()
    assert not at.exception
    assert any(copy.LIVE_LAUNCHER in c.value for c in at.code)
    assert not next(b for b in at.button if b.label == "Start").disabled
    assert "Sensor: Not started" in " ".join(e.value for e in at.get("html"))


def test_printed_pipeline_matches_the_sensor_module():
    assert copy.LIVE_PIPELINE == cmd.pipeline_text("en0")


@pytest.mark.parametrize(
    ("status", "label"),
    [
        (None, "Not started"),
        ({"state": "stopped", "updated_at": 0}, "Not started"),
        ({"state": "error", "error": "No capture data arrived."}, "Error"),
        ({"state": "running", "updated_at": 100.0}, "Stalled"),
        (
            {"state": "running", "updated_at": 198.0, "interface": "en0", "link_type": "ethernet"},
            "Connected",
        ),
    ],
)
def test_sensor_states(status, label):
    assert laptop.sensor_state(status, now=200.0)[0] == label


def test_error_reason_is_shown():
    assert laptop.sensor_state({"state": "error", "error": "Boom"}, 0)[1] == "Boom"


def _live_store(n: int, unfamiliar: int) -> Store:
    store = Store()
    events = [dataclasses.replace(make_event(i), source_kind="live", label=None) for i in range(n)]
    preds = [
        Prediction(e.event_id, "m", {"normal": 1.0}, "normal", 0.01, 0.9 if i < unfamiliar else 0.0,
                   ["novel"] if i < unfamiliar else [], 1.0)
        for i, e in enumerate(events)
    ]  # fmt: skip
    store.add(events, preds)
    return store


def test_shift_banner_rule(lite_bundle):
    assert not laptop.shift_detected(_live_store(30, 30), lite_bundle)  # too few to judge
    assert laptop.shift_detected(_live_store(100, 30), lite_bundle)  # 30% unfamiliar


def test_clear_deletes_only_the_sensor_files(tmp_path):
    for name in ("events.jsonl", "events.jsonl.1", "sensor.json", ".key", "notes.txt"):
        (tmp_path / name).write_text("x")
    assert laptop.delete_live_files(tmp_path) == 4
    assert [p.name for p in tmp_path.iterdir()] == ["notes.txt"]


def test_live_rows_say_looks_like_and_unusual(monkeypatch):
    shown = []
    monkeypatch.setattr(components.st, "html", shown.append)
    row = {"source_kind": "live", "label": None, "attack_score": 0.9, "unfamiliar": 1, "alert": 1,
           "seq": 1, "ts": "2026-12-07T10:00:00.000Z", "pred": "dos"}  # fmt: skip
    components.feed([row], 0.5)
    html = shown[0]
    assert "looks like</small> dos" in html and ">unusual<" in html and copy.UNVALIDATED in html
    assert "attack detected" not in html.lower()


def test_viewport_names_my_laptop_and_says_addresses_are_hashed():
    row = {"seq": 1, "ts": "2026-12-07T10:00:00.000Z", "source_kind": "live", "dst": "h:abc", "pred": "normal",
           "attack_score": 0.1, "unfamiliar": 0, "alert": 0, "event_id": "e", "meta": None}  # fmt: skip
    out = fx.payload([row], "live", 1.0)
    assert out["origins"] == ["My laptop"] and "hashed on this computer" in out["note"]
    assert "note" not in fx.payload([{**row, "source_kind": "replay"}], "live", 1.0)


def test_status_file_is_read_safely(tmp_path):
    p = tmp_path / "sensor.json"
    assert laptop.read_status(p) is None
    p.write_text('{"state": "runn')  # half written
    assert laptop.read_status(p) is None
    p.write_text(json.dumps({"state": "running", "updated_at": time.time()}))
    assert laptop.read_status(p)["state"] == "running"


def test_waiting_for_the_password_has_its_own_state():
    assert laptop.sensor_state({"state": "starting", "updated_at": 0}, now=200.0)[0] == "Waiting"


def test_start_and_stop_drive_the_sensor_child(settings, monkeypatch):
    started = []

    class Child:
        rc = None

        def poll(self):
            return self.rc

        def terminate(self):
            self.rc = 0

        def wait(self, timeout=None):
            return 0

    def popen(args, **kw):
        started.append((args, kw))
        return Child()

    monkeypatch.setattr(laptop, "connected", lambda s: False)
    laptop.start_sensor(settings, popen)
    laptop.start_sensor(settings, popen)  # a second press does not start a second sensor
    assert len(started) == 1
    args, kw = started[0]
    assert args[1:4] == ["-m", "idsc.capture", "--ask-password"] and "sudo" not in args
    assert "shell" not in kw and laptop.child_running()
    laptop.stop_sensor()
    assert not laptop.child_running()


def test_mac_start_button_starts_the_sensor_and_the_feed(local, monkeypatch):
    calls = []
    monkeypatch.setattr(laptop, "one_button", lambda: True)
    monkeypatch.setattr(laptop, "start_sensor", lambda s: calls.append("sensor"))
    monkeypatch.setattr(laptop, "stop_sensor", lambda: calls.append("stop"))
    at = _choose_laptop(run_page("live", fill=False))
    next(c for c in at.checkbox if c.key == "live_consent").check().run()
    assert copy.LIVE_STEPS_BUTTON[0] in " ".join(e.value for e in at.get("html"))
    next(b for b in at.button if b.label == "Start").click().run()
    assert calls == ["sensor"] and not at.exception
    next(b for b in at.button if b.label == "Stop").click().run()
    assert calls == ["sensor", "stop"]


def test_lane_table_describes_lanes_without_naming_hosts():
    rows = [{"dst": "h:aaa", "service": "http_443", "alert": 0, "unfamiliar": 0}] * 3 + [
        {"dst": "h:aaa", "service": "domain_u", "alert": 1, "unfamiliar": 1},
        {"dst": "h:bbb", "service": "other", "alert": 0, "unfamiliar": 0},
    ]
    out = {r["Lane"]: r for r in laptop.lane_summary(rows)}
    a = out[f"lane {fx.lane('h:aaa') + 1:02d}"]
    assert a["Connections"] >= 4 and a["Alerts"] >= 1 and "https" in a["Main services"]
    assert not any("h:" in str(v) for r in out.values() for v in r.values())


def test_store_lane_rows_are_live_only():
    store = _live_store(3, 1)
    store.add([dataclasses.replace(make_event(99), source_kind="replay")],
              [Prediction("x", "m", {"normal": 1.0}, "normal", 0.0, 0.0, [], 1.0)])  # fmt: skip
    rows = store.live_lanes()
    assert len(rows) == 3 and {"dst", "service", "alert", "unfamiliar"} <= set(rows[0])


def test_live_lane_labels_show_main_service_and_count_only():
    rows = [{"dst": "h:aaa", "service": "http_443"}] * 3 + [{"dst": "h:aaa", "service": "other"}]
    labels = fx.lane_labels(rows)
    i = fx.lane("h:aaa")
    assert len(labels) == fx.LANES and labels[i] == f"lane {i + 1:02d} · https · 4"
    assert all(label == f"lane {j + 1:02d}" for j, label in enumerate(labels) if j != i)
    assert not any("h:" in label for label in labels)
