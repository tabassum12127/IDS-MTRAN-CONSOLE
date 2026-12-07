"""Readiness checklist: python -m idsc.doctor

Prints one line per check and one fix line under anything that needs attention. It never
captures traffic and never needs administrator rights. The exit code is 1 only when something
would stop the app from running; anything about live capture, which is optional, is a note.
"""

from __future__ import annotations

import importlib
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from idsc.core.bundle import list_bundles, load_bundle
from idsc.core.schema import IdscError

PACKAGES = ("streamlit", "altair", "onnxruntime", "numpy", "pandas", "dpkt")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
PORT = 8501


@dataclass
class Check:
    status: str  # ok, note or FAIL
    text: str
    fix: str = ""


def check_python(version: tuple[int, int] = sys.version_info[:2]) -> Check:
    if version >= (3, 12):
        return Check("ok", f"Python {version[0]}.{version[1]}")
    return Check("FAIL", f"Python {version[0]}.{version[1]} is too old",
                 "Install Python 3.12 from python.org, then run the start launcher again.")  # fmt: skip


def check_packages() -> Check:
    missing = []
    for name in PACKAGES:
        try:
            importlib.import_module(name)
        except ImportError:
            missing.append(name)
    if missing:
        return Check("FAIL", f"Packages missing: {', '.join(missing)}",
                     "Run: pip install -r requirements.txt (inside the .venv).")  # fmt: skip
    return Check("ok", f"Packages: {', '.join(PACKAGES)}")


def check_bundles(models: Path) -> list[Check]:
    paths = list_bundles(models) if models.is_dir() else []
    if not paths:
        return [Check("FAIL", f"No model bundle under {models}/",
                      "Unzip the project again: models/ must hold full41-1.0.0 and lite28-1.0.0.")]  # fmt: skip
    out = []
    for p in paths:
        try:
            b = load_bundle(p)
        except (IdscError, OSError, ValueError) as e:
            out.append(Check("FAIL", f"Model bundle {p.name} does not load: {e}",
                             "Unzip the project again; this bundle's files are damaged."))  # fmt: skip
            continue
        kind = "demo weights, shows DEMO DATA" if b.demo else "trained"
        out.append(Check("note" if b.demo else "ok",
                         f"Model bundle {p.name} loads and passes parity ({kind})"))  # fmt: skip
    return out


def check_live_dir(live: Path) -> Check:
    try:
        live.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=live):
            pass
    except OSError:
        return Check("FAIL", f"{live}/ is not writable",
                     "Move the project folder somewhere you own, such as Documents.")  # fmt: skip
    return Check("ok", f"{live}/ is writable (live capture data stays here)")


def check_port(port: int = PORT) -> Check:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return Check("note", f"Port {port} is in use",
                         f"If IDS-MTran is already running, open http://localhost:{port}. "
                         "Otherwise close the other program, or start with --server.port 8502.")  # fmt: skip
    return Check("ok", f"Port {port} is free")


def capture_tool(system: str) -> str | None:
    name = "dumpcap" if system == "Windows" else "tcpdump"
    found = shutil.which(name)
    return found or (f"/usr/sbin/{name}" if Path(f"/usr/sbin/{name}").exists() else None)


def check_capture(system: str) -> list[Check]:
    tool = capture_tool(system)
    if tool is None:
        fix = {
            "Linux": "Install it with: sudo apt install tcpdump (or your system's package manager).",
            "Windows": "Install Wireshark from wireshark.org with Npcap; it includes dumpcap.",
        }.get(system, "tcpdump ships with macOS at /usr/sbin/tcpdump; check that file exists.")
        return [Check("note", "Capture tool not found, so live capture is unavailable. "
                      "Replay, PCAP upload and the recorded session still work.", fix)]  # fmt: skip
    out = [Check("ok", f"Capture tool: {tool}")]
    found = subprocess.run([sys.executable, "-m", "idsc.capture", "--find-iface"],
                           capture_output=True, text=True, timeout=20, check=False)  # fmt: skip
    if found.returncode == 0 and found.stdout.strip():
        out.append(Check("ok", f"Active network interface: {found.stdout.strip()}"))
    else:
        out.append(Check("note", "No active network interface found",
                         found.stderr.strip() or "Connect to Wi-Fi, or pass --iface to the launcher."))  # fmt: skip
    if system == "Darwin" and os.access("/dev/bpf0", os.R_OK):
        out.append(Check("note", "Capture devices are readable without sudo (ChmodBPF is "
                         "installed). The launcher still asks for sudo; see SETUP.md, 'No password each time'."))  # fmt: skip
    elif system == "Windows":
        out.append(Check("note", "Capture needs Npcap. Run the launcher from an administrator "
                         "terminal unless Npcap allows capture without one."))  # fmt: skip
    else:
        out.append(Check("ok", "Capture needs sudo, which is normal: the launcher asks for your "
                         "password for tcpdump only"))  # fmt: skip
    return out


def server_address(config: Path = Path(".streamlit/config.toml")) -> str:
    """Return the configured Streamlit server address, or an empty string if none is set."""
    if os.environ.get("STREAMLIT_SERVER_ADDRESS"):
        return os.environ["STREAMLIT_SERVER_ADDRESS"]
    try:
        return str(tomllib.loads(config.read_text()).get("server", {}).get("address", ""))
    except (OSError, tomllib.TOMLDecodeError):
        return ""


def check_address(address: str) -> Check:
    if address in LOOPBACK:
        return Check("ok", f"Server address {address}: only this computer can open the app")
    if address:
        return Check("note", f"Server address {address} lets other computers reach the app, "
                     "so live capture stays off", "Use the start launcher, which binds to 127.0.0.1.")  # fmt: skip
    return Check("ok", "Server address: the start launchers bind to 127.0.0.1 (this computer "
                 "only). A bare `streamlit run app.py` listens on every network, so use the launcher.")  # fmt: skip


def run_checks(models: Path = Path("models"), live: Path = Path("live")) -> list[Check]:
    system = platform.system()
    return [
        check_python(),
        check_packages(),
        *check_bundles(models),
        check_live_dir(live),
        check_port(),
        *check_capture(system),
        check_address(server_address()),
    ]


def main() -> int:
    """Print the checklist; return 1 if anything would stop the app from running."""
    print(
        "IDS-MTran readiness check. Nothing here captures traffic or needs administrator rights.\n"
    )
    checks = run_checks(Path(os.environ.get("IDSC_MODELS", "models")))
    for c in checks:
        print(f"  {c.status:<5} {c.text}")
        if c.fix:
            print(f"        Fix: {c.fix}")
    fails = sum(c.status == "FAIL" for c in checks)
    notes = sum(c.status == "note" for c in checks)
    print(f"\n{'Ready' if not fails else f'{fails} problem(s) to fix'}, {notes} note(s).")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
