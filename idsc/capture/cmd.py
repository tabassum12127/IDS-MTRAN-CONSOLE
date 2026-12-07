"""Interface detection and the capture command lines, as plain argument lists.

Only the capture tool (tcpdump, or dumpcap on Windows) runs with administrator rights. It
listens on this computer's own interface, never in promiscuous or monitor mode, keeps 128
bytes of each packet (headers only) and passes IPv4 and IPv6 only. No user text reaches a
command line: the interface name is checked against a fixed pattern and the machine's own list.
"""

from __future__ import annotations

import os
import platform
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from idsc.core.schema import IdscError

SNAPLEN = 128  # link, IP and TCP headers with options; payloads are cut off by the kernel
FILTER = "ip or ip6"
IFACE_RE = re.compile(r"^[A-Za-z0-9._-]{1,16}$")
DEFAULT_OUT = "live/events.jsonl"


def tcpdump_args(iface: str) -> list[str]:
    """Return the tcpdump argument list: own traffic only (-p), headers only, pcap to stdout."""
    return ["tcpdump", "-i", check_name(iface), "-p", "-n", "-U", "-s", str(SNAPLEN), "-w", "-",
            FILTER]  # fmt: skip


def dumpcap_args(iface: str) -> list[str]:
    """Return the Windows dumpcap equivalent; -P writes pcap rather than pcapng."""
    return ["dumpcap", "-i", check_name(iface), "-p", "-s", str(SNAPLEN), "-f", FILTER, "-P",
            "-q", "-w", "-"]  # fmt: skip


def sensor_args(iface: str, python: str = ".venv/bin/python", out: str = DEFAULT_OUT) -> list[str]:
    """Return the unprivileged half of the pipeline."""
    return [python, "-m", "idsc.capture", "--stdin", "--iface", check_name(iface), "--out", out]


def pipeline_text(iface: str, python: str = ".venv/bin/python", out: str = DEFAULT_OUT) -> str:
    """Return the exact command a person types; sudo applies to the capture tool alone."""
    left = shlex.join(["sudo", *tcpdump_args(iface)])
    return f"{left} | {shlex.join(sensor_args(iface, python, out))}"


def check_name(iface: str) -> str:
    """Return the interface name if it matches the safe pattern, else raise."""
    if not IFACE_RE.fullmatch(iface or "") or iface.startswith("-"):  # never read as a flag
        raise IdscError("That is not a valid interface name. Use a name like en0 or wlan0.")
    return iface


def parse_route_get(text: str) -> str | None:
    """Return the interface from macOS `route -n get default` output."""
    m = re.search(r"^\s*interface:\s*(\S+)\s*$", text, re.MULTILINE)
    return m.group(1) if m else None


def parse_ip_route(text: str) -> str | None:
    """Return the interface from Linux `ip route show default` output."""
    m = re.search(r"^default\b.*?\bdev\s+(\S+)", text, re.MULTILINE)
    return m.group(1) if m else None


def parse_ifconfig_list(text: str) -> list[str]:
    """Return the names from macOS `ifconfig -l` output."""
    return text.split()


def parse_dumpcap_list(text: str) -> list[str]:
    """Return the numbers from `dumpcap -D` lines such as `1. \\Device\\NPF_{...} (Wi-Fi)`.

    dumpcap accepts the number as the interface, and it passes the name pattern.
    """
    return re.findall(r"^(\d+)\.\s", text, re.MULTILINE)


def _run(args: list[str]) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def list_interfaces(system: str | None = None) -> list[str]:
    """Return the interface names this machine lists."""
    system = system or platform.system()
    if system == "Darwin":
        return parse_ifconfig_list(_run(["ifconfig", "-l"]))
    if system == "Linux":
        net = Path("/sys/class/net")
        return sorted(os.listdir(net)) if net.is_dir() else []
    return parse_dumpcap_list(_run(["dumpcap", "-D"])) if shutil.which("dumpcap") else []


def default_interface(system: str | None = None) -> str | None:
    """Return the interface that carries the default route, or None if there is none."""
    system = system or platform.system()
    if system == "Darwin":
        return parse_route_get(_run(["route", "-n", "get", "default"]))
    if system == "Linux":
        return parse_ip_route(_run(["ip", "route", "show", "default"]))
    return None  # Windows: dumpcap names are long device paths; the launcher asks instead


def choose_interface(requested: str | None, available: list[str], default: str | None) -> str:
    """Return a safe interface name: the one asked for, else the default route's."""
    name = requested or default
    if not name:
        raise IdscError("No active network interface found. Connect to a network or pass --iface.")
    check_name(name)
    if name not in available:
        raise IdscError(f"This computer has no interface called {name}. Try one of: "
                        f"{', '.join(available) or 'none found'}.")  # fmt: skip
    return name


def capture_tool(system: str | None = None) -> str | None:
    """Return the path of the capture tool for this system, or None if it is missing."""
    name = "dumpcap" if (system or platform.system()) == "Windows" else "tcpdump"
    return shutil.which(name) or (
        f"/usr/sbin/{name}" if Path(f"/usr/sbin/{name}").exists() else None
    )
