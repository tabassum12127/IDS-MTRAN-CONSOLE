"""The passive sensor: a pcap stream from standard input, or a pcap file, to ids-event/1 lines.

    sudo tcpdump -i en0 -p -n -U -s 128 -w - 'ip or ip6' | .venv/bin/python -m idsc.capture --stdin

It runs as the normal user and never sends anything. It reads packet headers only, replaces
every address with a keyed hash the moment a packet is parsed, writes one JSON line per
finished connection and rewrites a small status file once a second (docs/adr/0014, 0015).
"""

from __future__ import annotations

import argparse
import heapq
import itertools
import json
import os
import queue
import signal
import struct
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import BinaryIO

import dpkt

from idsc.core.schema import IdscError
from idsc.streams.features import flows_to_events
from idsc.streams.flows import ALL_SERVICES, Flow, FlowTable
from idsc.streams.pcap import (
    DLT_EN10MB,
    DLT_LINUX_SLL,
    DLT_LOOP,
    DLT_NULL,
    DLT_RAW,
    _ip_offset,
    parse_packet,
    read_packets,
)
from idsc.streams.privacy import hash_address, load_key
from idsc.streams.windows import WindowEngine

VERSION = "1.0"
IDLE_S, ACTIVE_S = 30.0, 120.0  # a flow ends after 30 s without packets; long ones split at 120 s
REORDER_S = IDLE_S  # how long a finished flow may wait for an earlier one that is still open
ROTATE_BYTES = 20 * 2**20  # one backup, events.jsonl.1
QUEUE_MAX = 20_000  # packets waiting between the reader and the parser; beyond that, counted drops
LIVE_DIR = Path("live")
KEY_PATH = LIVE_DIR / ".key"
STATUS_PATH = LIVE_DIR / "sensor.json"
LINK_NAMES = {
    DLT_EN10MB: "ethernet", DLT_NULL: "loopback", DLT_LOOP: "loopback", DLT_RAW: "raw IP",
    12: "raw IP", 14: "raw IP", DLT_LINUX_SLL: "Linux cooked",
}  # fmt: skip
_HASH_CACHE_MAX = 100_000


def skip_reason(buf: bytes, linktype: int) -> str:
    """Name why parse_packet gave up on a frame, from a fixed list with no addresses in it."""
    off = _ip_offset(linktype, buf)
    if off is None:
        return "not IP"
    if len(buf) < off + 20:
        return "too short"
    version = buf[off] >> 4
    if version == 4:
        if struct.unpack("!H", buf[off + 6 : off + 8])[0] & 0x1FFF:
            return "IP fragment"
        proto = buf[off + 9]
    elif version == 6:
        if len(buf) < off + 40:
            return "too short"
        proto = buf[off + 6]
    else:
        return "not IP"
    return "too short" if proto in (1, 6, 17, 58) else "other protocol"


def open_private(path: Path, mode: str = "w"):
    """Open a file that only this user can read, creating it with mode 600."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)  # never via a link
    fd = os.open(path, flags, 0o600)
    if hasattr(os, "fchmod"):
        os.fchmod(fd, 0o600)  # an older file may have been created with wider rights
    return os.fdopen(fd, mode)


class Sensor:
    """Packets in, connection summaries out, in start-time order."""

    def __init__(self, out: Path, status: Path, key: bytes, iface: str = "file",
                 rotate_bytes: int = ROTATE_BYTES) -> None:  # fmt: skip
        self.out_path, self.status_path, self.key, self.iface = out, status, key, iface
        self.rotate_bytes = rotate_bytes
        self.table = FlowTable(IDLE_S, IDLE_S, ACTIVE_S)
        self.engine = WindowEngine()
        self.pending: list[tuple[float, int, Flow]] = []  # finished flows waiting their turn
        self.seq = itertools.count()
        self.floor = float("-inf")  # the latest start the window engine has seen
        self.hashes: dict[str, str] = {}  # raw address to hash, in memory only
        self.linktype: int | None = None
        self.started_at = time.time()
        self.state, self.error = "starting", None
        self.packets = self.events = self.late = self.dropped = 0
        self.skipped: Counter[str] = Counter()
        self.last_event_at: float | None = None
        self.last_ts: float | None = None  # newest packet time, and when it arrived
        self.last_seen = 0.0
        out.parent.mkdir(parents=True, exist_ok=True)
        status.parent.mkdir(parents=True, exist_ok=True)
        self.out = open_private(out)

    def _hash(self, address: str) -> str:
        h = self.hashes.get(address)
        if h is None:
            if len(self.hashes) >= _HASH_CACHE_MAX:
                self.hashes.clear()
            h = self.hashes[address] = hash_address(address, self.key)
        return h

    def packet(self, ts: float, buf: bytes) -> None:
        """Parse one frame; finished flows wait in the reorder buffer."""
        self.packets += 1
        self.last_ts, self.last_seen = ts, time.monotonic()
        if self.linktype not in LINK_NAMES:
            self.skipped[f"unsupported link type {self.linktype}"] += 1
            return
        try:
            p = parse_packet(ts, buf, self.linktype)
        except (ValueError, IndexError, struct.error, OSError):
            p, reason = None, "malformed"  # counted, never fatal
        else:
            reason = None
        if p is None and reason:
            self.skipped[reason] += 1
            return
        if p is None:
            self.skipped[skip_reason(buf, self.linktype)] += 1
            return
        p.src, p.dst = self._hash(p.src), self._hash(p.dst)  # raw addresses go no further
        done = self.table.add(p)
        if done:
            self._hold(done)
            self.release(ts)

    def _hold(self, flows: list[Flow]) -> None:
        for f in flows:
            heapq.heappush(self.pending, (f.start, next(self.seq), f))

    def release(self, now: float, everything: bool = False) -> None:
        """Write finished flows that no earlier, still open flow can come before.

        Open flows older than REORDER_S do not hold anything back; when they finish they are
        late and enter the windows at the current floor (docs/adr/0015).
        """
        if everything:
            mark = float("inf")
        else:
            horizon = now - REORDER_S
            young = (f.start for f in self.table.flows.values() if f.start > horizon)
            mark = min(young, default=now)
        ready = []
        while self.pending and self.pending[0][0] <= mark:
            ready.append(heapq.heappop(self.pending)[2])
        if ready:
            self._write(ready)

    def _write(self, flows: list[Flow]) -> None:
        self.late += sum(f.start < self.floor for f in flows)
        events = flows_to_events(flows, self.engine, None, ALL_SERVICES, "live", self.iface,
                                 self.floor)  # fmt: skip
        self.floor = max(self.floor, *(f.start for f in flows))
        if self.out.tell() >= self.rotate_bytes:
            self.out.close()
            os.replace(self.out_path, self.out_path.with_name(self.out_path.name + ".1"))
            self.out = open_private(self.out_path)
        self.out.write("".join(json.dumps(e.to_json()) + "\n" for e in events))
        self.out.flush()
        self.events += len(events)
        self.last_event_at = time.time()

    def tick(self) -> None:
        """Expire idle flows and release what is ready; called once a second.

        Time runs on from the newest packet's timestamp, so a capture clock that differs from
        this computer's clock cannot expire flows early.
        """
        if self.last_ts is None:
            return
        now = self.last_ts + time.monotonic() - self.last_seen
        self._hold(self.table.expire(now))
        self.release(now)

    def close(self) -> None:
        """Flush every open flow, write the final status and close the file."""
        self._hold(self.table.flush())
        self.release(0.0, everything=True)
        self.out.close()
        if self.state != "error":
            self.state = "stopped"
        self.write_status()

    def fail(self, message: str) -> None:
        self.state, self.error = "error", message
        self.write_status()

    def status(self) -> dict:
        """Return the status record. It holds counts and times only, never an address."""
        lt = self.linktype
        return {
            "version": VERSION,
            "pid": os.getpid(),
            "state": self.state,
            "error": self.error,
            "started_at": self.started_at,
            "updated_at": time.time(),
            "interface": self.iface,
            "link_type": None if lt is None else LINK_NAMES.get(lt, f"unsupported ({lt})"),
            "packets_seen": self.packets,
            "packets_skipped": dict(self.skipped),
            "open_flows": len(self.table.flows),
            "waiting_flows": len(self.pending),
            "events_written": self.events,
            "late_flows": self.late,
            "last_event_at": self.last_event_at,
            "queue_drops": self.dropped,
            "kernel_drops": None,  # tcpdump prints these when it stops; the launcher shows them
        }

    def write_status(self) -> None:
        tmp = self.status_path.with_name(self.status_path.name + ".tmp")
        with open_private(tmp) as f:
            json.dump(self.status(), f)
        os.replace(tmp, self.status_path)


def error_status(path: Path, message: str) -> None:
    """Write a status record that says only why the sensor could not start."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open_private(tmp) as f:
        json.dump({"version": VERSION, "state": "error", "error": message,
                   "updated_at": time.time()}, f)  # fmt: skip
    os.replace(tmp, path)


def run_file(sensor: Sensor, path: Path) -> int:
    """Run the sensor over a capture file. No privileges and no dropped packets."""
    with path.open("rb") as f:
        try:
            frames, sensor.linktype = read_packets(f)
        except (IdscError, ValueError, dpkt.NeedData):
            sensor.fail("This is not a pcap or pcapng capture file.")
            return 1
        sensor.state = "running"
        try:
            for ts, buf in frames:
                sensor.packet(float(ts), buf)
        except (dpkt.NeedData, dpkt.UnpackError):
            sensor.skipped["cut-off last record"] += 1
    sensor.close()
    return 0


def run_stream(sensor: Sensor, f: BinaryIO) -> int:
    """Run the sensor on a live pcap stream until it ends or Ctrl+C."""
    sensor.write_status()
    try:
        frames, sensor.linktype = read_packets(f)
    except (IdscError, ValueError, dpkt.NeedData):
        sensor.fail("No capture data arrived. Read the message from tcpdump above: it usually "
                    "means sudo was refused or the interface name is wrong.")  # fmt: skip
        return 1
    sensor.state = "running"
    q: queue.Queue = queue.Queue(QUEUE_MAX)

    def reader() -> None:
        try:
            for item in frames:
                try:
                    q.put_nowait(item)
                except queue.Full:
                    sensor.dropped += 1  # shown on the status card, never silent
        except (dpkt.NeedData, dpkt.UnpackError, ValueError, OSError):
            pass  # the capture tool stopped in the middle of a record
        finally:
            q.put(None)

    threading.Thread(target=reader, name="idsc-capture-reader", daemon=True).start()
    next_status = 0.0
    try:
        while (item := _get(q, 0.25)) is not None:
            if item:
                sensor.packet(float(item[0]), item[1])
            now = time.time()
            if now >= next_status:
                sensor.tick()
                sensor.write_status()
                next_status = now + 1.0
    except KeyboardInterrupt:
        while (item := _get(q, 0.5)) not in (None, ()):  # take what was already read
            sensor.packet(float(item[0]), item[1])
    sensor.close()
    return 0


def _get(q: queue.Queue, timeout: float):
    try:
        return q.get(timeout=timeout)
    except queue.Empty:
        return ()


def _stop(*_) -> None:
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    """Command line entry point; returns a process exit code."""
    from idsc.capture import cmd

    ap = argparse.ArgumentParser(
        prog="python -m idsc.capture",
        description="Passive sensor: turns this computer's own packet headers into hashed "
        "connection summaries. It never sends, crafts, replays or scans traffic.",
    )
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stdin", action="store_true", help="read a pcap stream from tcpdump")
    mode.add_argument("--from-pcap", type=Path, metavar="FILE", help="read a capture file")
    mode.add_argument("--print-command", action="store_true",
                      help="print the capture command for this computer and exit")  # fmt: skip
    mode.add_argument("--find-iface", action="store_true",
                      help="print the checked interface name and exit (for the launchers)")  # fmt: skip
    mode.add_argument("--ask-password", action="store_true",
                      help="macOS: ask for the password in the system window, for tcpdump alone")  # fmt: skip
    mode.add_argument("--selftest", action="store_true",
                      help="make a few ordinary requests to a throwaway server on 127.0.0.1")  # fmt: skip
    ap.add_argument("--iface", help="interface name, for example en0; default: the active one")
    ap.add_argument("--out", type=Path, default=LIVE_DIR / "events.jsonl")
    ap.add_argument("--status", type=Path, default=STATUS_PATH)
    args = ap.parse_args(argv)

    try:
        if args.selftest:
            from idsc.capture.selftest import run

            return run()
        if args.print_command or args.find_iface or args.ask_password:
            iface = cmd.choose_interface(args.iface, cmd.list_interfaces(), cmd.default_interface())
            if args.ask_password:
                from idsc.capture import admin

                tcpdump = cmd.capture_tool()
                if not admin.available() or not tcpdump:
                    raise IdscError(
                        "The password window needs macOS with tcpdump. Use the launcher."
                    )
                admin.user_name()  # raises if the account name is unsafe on a command line
            else:
                print(iface if args.find_iface else cmd.pipeline_text(iface))
                return 0
        else:
            default = "file" if args.from_pcap else "unknown"
            iface = cmd.check_name(args.iface) if args.iface else default
    except IdscError as e:
        print(e, file=sys.stderr)
        if args.ask_password:  # started from the Live page: the card shows the reason
            error_status(args.status, str(e))
        return 2
    if args.stdin and sys.stdin.isatty():
        print("Nothing is piped in. Start capture with tools/live_capture.command, or run the "
              "command that --print-command shows.", file=sys.stderr)  # fmt: skip
        return 2
    LIVE_DIR.mkdir(mode=0o700, exist_ok=True)
    sensor = Sensor(args.out, args.status, load_key(KEY_PATH), iface)
    signal.signal(signal.SIGTERM, _stop)
    if args.from_pcap:
        if not args.from_pcap.is_file():
            sensor.fail(f"No capture file at {args.from_pcap}.")
            print(sensor.error, file=sys.stderr)
            return 1
        code = run_file(sensor, args.from_pcap)
    elif args.ask_password:
        code = admin.run(sensor, iface, tcpdump)
    else:
        print(f"Sensor running on {iface}. Connection summaries go to {args.out}. "
              "Press Ctrl+C to stop.", file=sys.stderr)  # fmt: skip
        code = run_stream(sensor, sys.stdin.buffer)
    s = sensor.status()
    print(f"Stopped: {s['packets_seen']:,} packets read, {s['events_written']:,} connection "
          f"summaries written, {s['queue_drops']:,} dropped because the parser fell behind.",
          file=sys.stderr)  # fmt: skip
    if sensor.error:
        print(sensor.error, file=sys.stderr)
    return code
