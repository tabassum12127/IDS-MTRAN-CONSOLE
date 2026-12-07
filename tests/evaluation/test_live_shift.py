"""The live shift report: written for a real recording, skipped for a demo or missing one."""

from __future__ import annotations

import json
from pathlib import Path

from evaluation import live_shift
from idsc.capture.sensor import main as sensor
from tests.capture import fixtures

MODELS = Path(__file__).resolve().parents[2] / "models"


def recording(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    pcap = fixtures.office(tmp_path / "office.pcap")
    out = tmp_path / "recorded_session.jsonl"
    assert sensor(["--from-pcap", str(pcap), "--out", str(out)]) == 0
    return out


def test_real_recording_gives_shift_not_accuracy(tmp_path, monkeypatch):
    rec = recording(tmp_path, monkeypatch)
    report = live_shift.main(rec, tmp_path / "live_shift.json", MODELS)
    assert report == json.loads((tmp_path / "live_shift.json").read_text())
    assert report["events"] == 8 and report["bundle"].startswith("lite28")
    assert set(report["psi_training"]) >= {"service", "flag", "count"}
    assert (
        0 <= report["share_unfamiliar"] <= 1 and 0 <= report["share_above_default_threshold"] <= 1
    )
    assert report["top_services"]["http"] == 3 / 8 and report["share_other_service"] == 0
    assert "not accuracy" in report["caveat"]
    assert not any("accuracy" in k or "f1" in k for k in report)


def test_demo_or_missing_recording_is_skipped(tmp_path, monkeypatch, capsys):
    rec = recording(tmp_path, monkeypatch)
    (tmp_path / "recorded_session.meta.json").write_text('{"demo": true}')
    assert live_shift.main(rec, tmp_path / "x.json", MODELS) is None
    assert live_shift.main(tmp_path / "missing.jsonl", tmp_path / "x.json", MODELS) is None
    assert not (tmp_path / "x.json").exists()
    out = capsys.readouterr().out
    assert "marked demo" in out and "No recording" in out


def test_model_page_shows_the_check_with_its_caveat(tmp_path, monkeypatch):
    from idsc.ui.pages import model
    from tools.smoke import run_page

    rec = recording(tmp_path, monkeypatch)
    live_shift.main(rec, tmp_path / "reports/live_shift.json", MODELS)
    monkeypatch.setattr(model, "REPORTS", tmp_path / "reports")
    monkeypatch.chdir(MODELS.parent)
    at = run_page("model")
    text = " ".join(e.value for e in at.get("html"))
    assert (
        not at.exception and live_shift.CAVEAT in text and "Recorded session, 8 connections" in text
    )
