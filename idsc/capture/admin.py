"""One-button capture on macOS: the system password window runs tcpdump alone.

    python -m idsc.capture --ask-password [--iface en0]

This process is the sensor and runs as the normal user. It makes a named pipe (FIFO) in a
fresh private folder, then asks macOS through osascript to run the fixed tcpdump command with
administrator rights. The password goes to the macOS window, never to this program. tcpdump
opens the interface as root, then gives up root for this user (-Z) before it opens the pipe.
When the sensor stops it closes the pipe, and tcpdump ends on its next write, so no
administrator process is left behind (docs/adr/0018).
"""

from __future__ import annotations

import os
import platform
import pwd
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import BinaryIO

from idsc.capture import cmd
from idsc.capture.sensor import Sensor, run_stream
from idsc.core.schema import IdscError

PROMPT = (
    "IDS-MTran wants to read this computer's own packet headers with tcpdump. Headers only; "
    "nothing is sent."
)
USER_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._-]{0,31}$")
CANCELLED = "The password window was cancelled, so capture did not start. Press Start to try again."
REFUSED = "macOS did not start tcpdump. Check the interface, or use the capture launcher instead."


def available(system: str | None = None) -> bool:
    """True when this computer can show the macOS password window."""
    return (system or platform.system()) == "Darwin" and shutil.which("osascript") is not None


def user_name() -> str:
    """Return this user's login name, checked so it can sit on a command line."""
    name = pwd.getpwuid(os.getuid()).pw_name
    if not USER_RE.fullmatch(name):
        raise IdscError("This account name cannot be used safely; use the capture launcher.")
    return name


def tcpdump_line(tcpdump: str, iface: str, fifo: Path, user: str) -> list[str]:
    """Return the tcpdump arguments: the usual fixed ones, -Z user, writing to the FIFO."""
    args = [tcpdump, *cmd.tcpdump_args(iface)[1:]]
    w = args.index("-w")
    args[w + 1] = str(fifo)
    return [*args[:w], "-Z", user, *args[w:]]


def applescript(args: list[str]) -> str:
    """Return the AppleScript that runs args with administrator rights, quoted twice."""
    shell = shlex.join(args) + " 2>/dev/null"
    text = shell.replace("\\", "\\\\").replace('"', '\\"')
    return f'do shell script "{text}" with prompt "{PROMPT}" with administrator privileges'


def open_fifo(proc: subprocess.Popen, fifo: Path) -> BinaryIO:
    """Open the FIFO for reading. If the helper ends before tcpdump opens it (the password
    window was cancelled), open and close the write end so the read gives end of file."""
    opened = threading.Event()

    def watch() -> None:
        proc.wait()
        while not opened.wait(0.1):
            try:
                os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
            except OSError:
                pass  # no reader yet; try again

    threading.Thread(target=watch, name="idsc-capture-watch", daemon=True).start()
    try:
        return open(fifo, "rb")  # noqa: SIM115 - the caller closes it
    finally:
        opened.set()


def run(sensor: Sensor, iface: str, tcpdump: str, runner=subprocess.Popen) -> int:
    """Ask for the password, then run the sensor on tcpdump's output until stopped."""
    user = user_name()
    folder = Path(tempfile.mkdtemp(prefix="idsc-capture-"))  # mode 700, this user only
    fifo = folder / "pcap"
    try:
        os.mkfifo(fifo, 0o600)
        line = tcpdump_line(tcpdump, iface, fifo, user)
        proc = runner(["osascript", "-e", applescript(line)], stdin=subprocess.DEVNULL,
                      stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)  # fmt: skip
        sensor.write_status()
        try:
            f = open_fifo(proc, fifo)
        except KeyboardInterrupt:  # stopped while the password window was open
            proc.terminate()
            sensor.close()
            return 0
        with f:
            try:
                code = run_stream(sensor, f)
            except KeyboardInterrupt:  # stopped before the first packet arrived
                sensor.close()
                return 0
        # tcpdump ends on its next write now the pipe is closed
        if code and proc.poll() is not None:
            err = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
            sensor.fail(CANCELLED if "-128" in err else REFUSED)  # never the raw text
        return code
    finally:
        fifo.unlink(missing_ok=True)
        folder.rmdir()
