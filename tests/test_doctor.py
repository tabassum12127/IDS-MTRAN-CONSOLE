"""The readiness checklist: plain lines, notes for optional parts, failures only when blocking."""

from __future__ import annotations

from idsc import doctor


def test_python_version():
    assert doctor.check_python((3, 12)).status == "ok"
    assert doctor.check_python((3, 11)).status == "FAIL"


def test_missing_capture_tool_is_a_readable_note(monkeypatch):
    monkeypatch.setattr(doctor, "capture_tool", lambda system: None)
    for system in ("Darwin", "Linux", "Windows"):
        (c,) = doctor.check_capture(system)
        assert c.status == "note" and "Replay" in c.text and c.fix


def test_server_address_checks():
    assert doctor.check_address("127.0.0.1").status == "ok"
    assert doctor.check_address("0.0.0.0").status == "note"
    assert "launcher" in doctor.check_address("").text


def test_main_is_ready_here_and_never_tracebacks(monkeypatch, capsys):
    monkeypatch.setattr(doctor, "capture_tool", lambda system: None)
    assert doctor.main() == 0
    out = capsys.readouterr().out
    assert "Ready" in out and "Traceback" not in out and "lite28-1.0.0" in out


def test_no_bundles_is_a_failure_with_a_fix(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("IDSC_MODELS", str(tmp_path))
    assert doctor.main() == 1
    assert "Fix: Unzip the project again" in capsys.readouterr().out


def test_live_folder_that_cannot_be_written(tmp_path):
    blocker = tmp_path / "live"
    blocker.write_text("a file where the folder should be")
    assert doctor.check_live_dir(blocker).status == "FAIL"
