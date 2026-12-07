"""Launchers: modes, line endings, fixed capture flags, and one run with stand-in tools."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from idsc.capture import cmd
from tests.capture import fixtures

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
UNIX = sorted([*TOOLS.glob("*.sh"), *TOOLS.glob("*.command")])
BATCH = sorted(TOOLS.glob("*.bat"))


@pytest.mark.parametrize("path", UNIX, ids=lambda p: p.name)
def test_unix_launchers_are_executable_lf_and_valid_bash(path):
    assert path.stat().st_mode & stat.S_IXUSR
    assert b"\r\n" not in path.read_bytes()
    assert subprocess.run(["bash", "-n", str(path)], check=False).returncode == 0


@pytest.mark.parametrize("path", BATCH, ids=lambda p: p.name)
def test_batch_launchers_use_crlf(path):
    data = path.read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") > 0


def test_capture_flags_match_the_sensor_module():
    sh = (TOOLS / "live_capture.sh").read_text()
    line = next(x for x in sh.splitlines() if 'sudo "$TCPDUMP"' in x)
    assert "-i \"$IFACE\" -p -n -U -s 128 -w - 'ip or ip6'" in line
    assert " -I" not in line and "--monitor-mode" not in line
    assert not [
        x
        for x in sh.splitlines()
        if "sudo" in x and "python" in x.lower() and not x.lstrip().startswith("#")
    ]
    bat = (TOOLS / "live_capture.bat").read_text()
    dump = next(x for x in bat.splitlines() if x.startswith("dumpcap -i"))
    assert all(f in dump.split() for f in ("-p", "-P", "128")) and " -I" not in dump
    assert cmd.SNAPLEN == 128 and cmd.FILTER == "ip or ip6"


@pytest.mark.parametrize("name", ["start.sh", "start.bat"])
def test_start_launchers_bind_to_loopback_and_allow_local_capture(name):
    text = (TOOLS / name).read_text()
    assert "--server.address 127.0.0.1" in text and "IDSC_LOCAL_CAPTURE=1" in text
    assert "idsc.doctor" in text


def test_command_wrappers_hand_over_to_the_shell_scripts():
    for name in ("live_capture", "start"):
        assert f'exec "$(dirname "$0")/{name}.sh" "$@"' in (TOOLS / f"{name}.command").read_text()


@pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="needs bash")
def test_live_capture_runs_end_to_end_with_stand_in_tools(tmp_path):
    project = tmp_path / "project"
    shutil.copytree(ROOT / "idsc", project / "idsc", ignore=shutil.ignore_patterns("__pycache__"))
    (project / "tools").mkdir()
    shutil.copy2(TOOLS / "live_capture.sh", project / "tools")
    (project / ".venv").symlink_to(ROOT / ".venv")
    pcap = fixtures.office(tmp_path / "office.pcap")
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "sudo").write_text('#!/bin/bash\n[ "$1" = "-v" ] && exit 0\nexec "$@"\n')
    (fake / "tcpdump").write_text(
        f'#!/bin/bash\necho "$@" > "{tmp_path}/args"\ncat "{pcap}"\n'
        'echo "32 packets captured" >&2\necho "0 packets dropped by kernel" >&2\n'
    )
    for f in fake.iterdir():
        f.chmod(0o755)
    iface = cmd.list_interfaces()[0]
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    run = subprocess.run(["bash", "tools/live_capture.sh", "--iface", iface], cwd=project, env=env,
                         input="\n", capture_output=True, text=True, timeout=120, check=False)  # fmt: skip
    assert run.returncode == 0, run.stdout + run.stderr
    assert (tmp_path / "args").read_text().split() == cmd.tcpdump_args(iface)[1:-1] + [
        "ip",
        "or",
        "ip6",
    ]
    assert "never does" in run.stdout and "0 packets dropped by kernel" in run.stdout
    lines = (project / "live/events.jsonl").read_text().splitlines()
    assert len(lines) == 8 and all(json.loads(x)["src"].startswith("h:") for x in lines)
    assert not re.search(r"10\.1\.0\.\d+", run.stdout + run.stderr)


def test_start_launchers_never_wait_on_streamlit_s_email_prompt():
    for name in ("start.sh", "start.bat"):
        text = (Path(__file__).resolve().parents[2] / "tools" / name).read_text()
        assert "--server.headless true" in text and "headless false" not in text, name
        assert "webbrowser.open('http://localhost:8501')" in text, name
