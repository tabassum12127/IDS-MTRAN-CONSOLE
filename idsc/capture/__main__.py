"""Passive capture helper: read packet headers from an interface and write ids-event/1 lines.

python -m idsc.capture --iface en0 --seconds 900 --out live/events.jsonl --i-have-permission

It runs tcpdump (macOS, Linux) or dumpcap (Windows with Npcap) with a 96-byte snap length, so
only headers are captured. Addresses are replaced by a keyed hash before anything is written.
Only use it on a network you own or have written permission to monitor.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import dpkt

from idsc.core.bundle import list_bundles
from idsc.core.schema import IdscError
from idsc.streams.features import flows_to_events
from idsc.streams.flows import FlowTable
from idsc.streams.pcap import parse_packet, read_packets
from idsc.streams.privacy import load_key
from idsc.streams.windows import WindowEngine

SNAPLEN = 96  # enough for link, IP and TCP headers; payloads are cut off by the kernel


def capture_command(iface: str) -> list[str]:
    """Return the capture command for this machine, writing pcap to standard output."""
    if shutil.which("tcpdump"):
        return ["tcpdump", "-i", iface, "-n", "-U", "-s", str(SNAPLEN), "-w", "-"]
    if shutil.which("dumpcap"):
        return ["dumpcap", "-i", iface, "-s", str(SNAPLEN), "-P", "-q", "-w", "-"]
    raise IdscError("Neither tcpdump nor dumpcap was found. See docs/development.md, live capture.")


def service_vocab(models_dir: Path) -> list[str]:
    """Return the service vocabulary of the newest lite28 bundle."""
    lite = [p for p in list_bundles(models_dir) if p.name.startswith("lite28")]
    if not lite:
        raise IdscError("No lite28 bundle under models/; the service names come from it.")
    return json.loads((lite[-1] / "preprocess.json").read_text())["categorical"]["service"]


def main(argv: list[str] | None = None) -> int:
    """Capture for a fixed time and write events; return a process exit code."""
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--iface", required=True, help="interface name, for example en0")
    ap.add_argument("--seconds", type=int, default=900)
    ap.add_argument("--out", type=Path, default=Path("live/events.jsonl"))
    ap.add_argument("--models", type=Path, default=Path("models"))
    ap.add_argument("--i-have-permission", action="store_true",
                    help="confirm you own this network or have written permission to monitor it")  # fmt: skip
    args = ap.parse_args(argv)
    if not args.i_have_permission:
        print("Refusing to start: add --i-have-permission to confirm you own this network or "
              "have written permission to monitor it.")  # fmt: skip
        return 2
    try:
        vocab, cmd = service_vocab(args.models), capture_command(args.iface)
    except IdscError as e:
        print(e)
        return 1
    key = load_key()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    table, engine, written = FlowTable(), WindowEngine(), 0
    deadline = time.time() + args.seconds
    try:
        frames, linktype = read_packets(proc.stdout)
    except (IdscError, ValueError, dpkt.NeedData):
        err = proc.stderr.read().decode(errors="replace")
        if "permission" in err.lower() or "not permitted" in err.lower():
            print("Capture needs administrator rights. Run the same command with sudo in front.")
        else:
            print(f"Capture did not start: {err.strip() or 'no output from ' + cmd[0]}")
        return 1
    print(f"Capturing headers on {args.iface} for {args.seconds} s into {args.out}. Ctrl+C stops.")
    with args.out.open("w") as out:
        try:
            for ts, buf in frames:
                p = parse_packet(float(ts), buf, linktype)
                finished = table.add(p) if p else table.expire(float(ts))
                # shortcut: flows enter the window engine in finish order, not start order;
                # upgrade to a short reorder buffer if live features drift from replay.
                for e in flows_to_events(finished, engine, key, vocab, "live", args.iface):
                    out.write(json.dumps(e.to_json()) + "\n")
                    written += 1
                out.flush()
                if time.time() >= deadline:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            proc.terminate()
        for e in flows_to_events(table.flush(), engine, key, vocab, "live", args.iface):
            out.write(json.dumps(e.to_json()) + "\n")
            written += 1
    print(f"Done: {written} connection events written to {args.out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
