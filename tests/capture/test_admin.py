"""One-button capture on macOS, with a stand-in for the password window and tcpdump.

Nothing here asks for a password or opens an interface: the stand-in writes a hand-made
capture into the pipe, the way tcpdump would after the password was accepted.
"""

from __future__ import annotations

import io
import json
import re
import shlex
import threading
from pathlib import Path

import pytest

from idsc.capture import admin
from idsc.capture.sensor import Sensor
from tests.capture import fixtures


class Helper:
    """Stands in for osascript: writes data to the pipe (None: the window was cancelled)."""

    def __init__(self, data: bytes | None, rc: int = 0, err: bytes = b"") -> None:
        self.data, self.rc, self.stderr = data, rc, io.BytesIO(err)
        self.done, self.args = threading.Event(), None

    def __call__(self, args, **_):
        self.args = args
        fifo = re.search(r"-w (\S+)", args[2]).group(1)

        def go():
            if self.data is not None:
                with open(fifo, "wb") as f:
                    f.write(self.data)
            self.done.set()

        threading.Thread(target=go, daemon=True).start()
        return self

    def wait(self, timeout=None):
        self.done.wait(timeout)
        return self.rc

    def poll(self):
        return self.rc if self.done.is_set() else None

    def terminate(self):
        self.done.set()


def _sensor(tmp_path: Path) -> Sensor:
    return Sensor(tmp_path / "live/events.jsonl", tmp_path / "live/sensor.json", b"k" * 32, "en0")


def test_tcpdump_line_keeps_the_fixed_arguments_and_drops_root():
    line = admin.tcpdump_line("/usr/sbin/tcpdump", "en0", Path("/tmp/x/pcap"), "alex")
    assert line[0] == "/usr/sbin/tcpdump" and "-p" in line and "sudo" not in line
    assert line[line.index("-s") + 1] == "128" and line[-1] == "ip or ip6"
    assert line[line.index("-Z") + 1] == "alex" and line[line.index("-w") + 1] == "/tmp/x/pcap"
    assert line.index("-Z") < line.index("-w")  # root is given up before the pipe is opened
    assert not {"-I", "--monitor-mode"} & set(line)


def test_applescript_quotes_paths_and_asks_for_administrator_rights():
    script = admin.applescript(["/usr/sbin/tcpdump", "-w", '/tmp/a "b"/pcap', "ip or ip6"])
    assert script.startswith('do shell script "') and script.endswith(
        "with administrator privileges"
    )
    inner = script[len('do shell script "') : script.index('" with prompt')]
    shell = inner.replace('\\"', '"').replace("\\\\", "\\")
    assert shlex.split(shell)[:4] == ["/usr/sbin/tcpdump", "-w", '/tmp/a "b"/pcap', "ip or ip6"]


def test_user_name_is_checked():
    assert admin.USER_RE.fullmatch("alex.smith")
    for bad in ("-Z", "a b", "x;id", ""):
        assert not admin.USER_RE.fullmatch(bad)


def test_accepted_password_streams_the_capture_into_summaries(tmp_path):
    data = fixtures.office(tmp_path / "c.pcap").read_bytes()
    helper = Helper(data)
    sensor = _sensor(tmp_path)
    assert admin.run(sensor, "en0", "/usr/sbin/tcpdump", runner=helper) == 0
    assert helper.args[:2] == ["osascript", "-e"] and "administrator privileges" in helper.args[2]
    status = json.loads((tmp_path / "live/sensor.json").read_text())
    assert status["state"] == "stopped" and status["events_written"] == 8
    assert not Path(re.search(r"-w (\S+)", helper.args[2]).group(1)).parent.exists()  # cleaned


@pytest.mark.parametrize(
    ("err", "says"), [(b"execution error: User canceled. (-128)", admin.CANCELLED),
                      (b"tcpdump: en9: No such device exists", admin.REFUSED)],
)  # fmt: skip
def test_cancelled_or_refused_gives_a_plain_reason_and_no_raw_text(tmp_path, err, says):
    sensor = _sensor(tmp_path)
    assert admin.run(sensor, "en0", "/usr/sbin/tcpdump", runner=Helper(None, 1, err)) == 1
    status = json.loads((tmp_path / "live/sensor.json").read_text())
    assert status["state"] == "error" and status["error"] == says
