"""The sensor on hand-written benign captures: values, ordering, skips, privacy and rotation."""

from __future__ import annotations

import io
import json
import re
import stat
from pathlib import Path

import pytest

from idsc.capture import sensor as sensor_mod
from idsc.capture.sensor import Sensor, main, run_stream
from tests.capture import fixtures

IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.])")
IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])")


def run(tmp_path, monkeypatch, make) -> tuple[list[dict], dict, int]:
    monkeypatch.chdir(tmp_path)
    pcap = make(tmp_path / "capture.pcap")
    code = main(["--from-pcap", str(pcap)])
    events = [json.loads(line) for line in Path("live/events.jsonl").read_text().splitlines()]
    return events, json.loads(Path("live/sensor.json").read_text()), code


def test_every_connection_kind_matches_the_hand_computed_values(tmp_path, monkeypatch):
    events, status, code = run(tmp_path, monkeypatch, fixtures.office)
    assert code == 0 and status["state"] == "stopped"
    got = {e["src_port"]: e["features"] for e in events}
    assert set(got) == set(fixtures.EXPECTED)
    for port, want in fixtures.EXPECTED.items():
        f = got[port]
        assert {k: f[k] for k in want} == want, port
        assert f["protocol_type"] == ("udp" if port == 53000 else "icmp" if port == 0 else "tcp")
    assert status["packets_skipped"] == fixtures.EXPECTED_SKIPPED
    assert status["packets_seen"] == 32 and status["events_written"] == len(events) == 8
    assert status["link_type"] == "ethernet" and status["open_flows"] == 0


def test_flows_reach_the_windows_in_start_order_even_when_they_finish_out_of_order(
    tmp_path, monkeypatch
):
    events, _, _ = run(tmp_path, monkeypatch, fixtures.office)
    starts = [e["ts_start"] for e in events]
    assert starts == sorted(starts)
    first, second = (next(e for e in events if e["src_port"] == p) for p in (50000, 50010))
    assert events.index(first) < events.index(second)  # 50010 finished first
    assert (first["features"]["count"], second["features"]["count"]) == (1, 2)
    assert second["features"]["same_srv_rate"] == 1.0


def test_loopback_capture(tmp_path, monkeypatch):
    events, status, _ = run(tmp_path, monkeypatch, fixtures.loopback)
    (e,) = events
    f = e["features"]
    assert (f["service"], f["flag"], f["src_bytes"], f["dst_bytes"]) == ("private", "SF", 20, 60)
    assert e["src"] == e["dst"] and f["land"] == 0 and status["link_type"] == "loopback"


def test_unsupported_link_type_is_counted_not_fatal(tmp_path, monkeypatch):
    events, status, code = run(tmp_path, monkeypatch, fixtures.wifi_radio)
    assert code == 0 and events == []
    assert status["packets_skipped"] == {"unsupported link type 105": 3}
    assert status["link_type"] == "unsupported (105)"


def test_no_raw_address_reaches_any_file_or_message(tmp_path, monkeypatch, capsys):
    for make in (fixtures.office, fixtures.loopback):
        events, status, _ = run(tmp_path, monkeypatch, make)
        for e in events:
            assert e["src"].startswith("h:") and e["dst"].startswith("h:")
    written = "".join(p.read_text() for p in Path("live").iterdir() if p.name != ".key")
    out = capsys.readouterr()
    for text in (written, out.out + out.err):
        assert not any(a in text for a in fixtures.ADDRESSES)
        assert not IPV4.search(text) and not IPV6.search(text), (
            IPV4.search(text),
            IPV6.search(text),
        )


def test_key_and_outputs_are_private_to_this_user(tmp_path, monkeypatch):
    run(tmp_path, monkeypatch, fixtures.office)
    for name in (".key", "events.jsonl", "sensor.json"):
        assert stat.S_IMODE((Path("live") / name).stat().st_mode) == 0o600, name
    assert len(bytes.fromhex(Path("live/.key").read_text())) == 32


def test_a_bad_file_gives_a_plain_error_without_a_traceback(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "junk.pcap").write_bytes(b"not a capture at all")
    assert main(["--from-pcap", "junk.pcap"]) == 1
    assert main(["--from-pcap", "missing.pcap"]) == 1
    assert json.loads(Path("live/sensor.json").read_text())["state"] == "error"
    assert "Traceback" not in capsys.readouterr().err


def test_stream_mode_reads_a_pipe_and_writes_status(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    data = fixtures.office(tmp_path / "c.pcap").read_bytes()
    s = Sensor(Path("live/events.jsonl"), Path("live/sensor.json"), b"k" * 32, "en0")
    assert run_stream(s, io.BytesIO(data)) == 0
    status = json.loads(Path("live/sensor.json").read_text())
    assert status["events_written"] == 8 and status["interface"] == "en0"
    assert status["queue_drops"] == 0


def test_an_empty_pipe_reports_that_no_capture_data_arrived(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Sensor(Path("live/events.jsonl"), Path("live/sensor.json"), b"k" * 32, "en0")
    assert run_stream(s, io.BytesIO(b"")) == 1
    assert "No capture data arrived" in json.loads(Path("live/sensor.json").read_text())["error"]


def test_events_file_rotates_with_one_backup(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    data = fixtures.office(tmp_path / "c.pcap")
    s = Sensor(Path("live/events.jsonl"), Path("live/sensor.json"), b"k" * 32, rotate_bytes=500)
    assert sensor_mod.run_file(s, data) == 0
    assert Path("live/events.jsonl.1").exists()
    lines = Path("live/events.jsonl").read_text().splitlines()
    backup = Path("live/events.jsonl.1").read_text().splitlines()
    assert 0 < len(lines) < 8 and len(lines) + len(backup) <= 8


@pytest.mark.parametrize(
    "argv", [["--stdin", "--iface", "en0; rm -rf /"], ["--stdin", "--iface", "x" * 17]]
)
def test_bad_interface_names_are_refused(argv, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(argv) == 2


def test_a_planted_link_is_not_followed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "precious.txt"
    target.write_text("keep me")
    Path("live").mkdir()
    Path("live/events.jsonl").symlink_to(target)
    with pytest.raises(OSError):
        Sensor(Path("live/events.jsonl"), Path("live/sensor.json"), b"k" * 32)
    assert target.read_text() == "keep me"


def test_a_malformed_frame_is_counted_not_fatal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Sensor(Path("live/events.jsonl"), Path("live/sensor.json"), b"k" * 32)
    s.linktype = 1
    monkeypatch.setattr(sensor_mod, "parse_packet", lambda *a: (_ for _ in ()).throw(IndexError()))
    s.packet(1.0, b"\x00" * 60)
    assert s.skipped["malformed"] == 1
