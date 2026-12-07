"""Benchmark event-to-store latency and throughput at a steady rate, and the app's memory.

python -m tools.bench --rate 50 --seconds 30
python -m tools.bench --capture

Writes reports/bench.json. Target: p95 event-to-store latency under 2 seconds at 50 events
per second, and peak memory under 512 MB (the Render free tier). --capture instead runs a
generated benign capture of 200,000 packets through the live sensor and adds a "capture" entry:
target at least 10,000 packets per second and under 1 second from a flow's closing packet to
its line in the events file. The file is written to a temporary folder and never sent.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import platform
import resource
import sys
import time
import uuid
from pathlib import Path

import numpy as np

from idsc.core.bundle import list_bundles, load_bundle
from idsc.core.schema import Event
from idsc.service.pipeline import Pipeline, replay_source
from idsc.service.runner import Runner
from idsc.service.settings import Settings
from idsc.store.sqlite import Store


class RateSource:
    """Hand out copies of template events at a fixed real-time rate."""

    paced = False

    def __init__(self, templates: list[Event], rate: float, seconds: float) -> None:
        self.templates, self.rate, self.total = templates, rate, int(rate * seconds)
        self.sent, self.start = 0, time.monotonic()

    def poll(self, vclock: float) -> list[Event]:
        due = min(int((time.monotonic() - self.start) * self.rate), self.total)
        out = []
        while self.sent < due:
            t = self.templates[self.sent % len(self.templates)]
            out.append(dataclasses.replace(t, event_id=str(uuid.uuid4())))
            self.sent += 1
        return out

    @property
    def done(self) -> bool:
        return self.sent >= self.total


def peak_rss_mb() -> float:
    """Return this process's peak resident memory in MB."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 2**20 if sys.platform == "darwin" else peak / 1024  # bytes on macOS, KB on Linux


def benign_capture(path: Path, packets: int = 200_000) -> int:
    """Write a benign pcap: overlapping HTTPS fetches with a name lookup before every tenth."""
    import socket
    import struct

    import dpkt

    def frame(src, dst, sport, dport, proto, flags=0, size=0):
        l4 = (dpkt.tcp.TCP(sport=sport, dport=dport, flags=flags, data=b"\x00" * size)
              if proto == 6 else dpkt.udp.UDP(sport=sport, dport=dport, data=b"\x00" * size))  # fmt: skip
        ip = dpkt.ip.IP(src=socket.inet_aton(src), dst=socket.inet_aton(dst), p=proto, data=l4)
        ip.len = len(ip)
        return (b"\x04" * 6 + b"\x02" * 6 + b"\x08\x00" + bytes(ip))[:128]

    S, A, F = dpkt.tcp.TH_SYN, dpkt.tcp.TH_ACK, dpkt.tcp.TH_FIN
    records, n, i, t0 = [struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 128, 1)], 0, 0, 1.7e9
    while n < packets:
        c, s = f"10.2.{i % 200 // 50}.{i % 50 + 10}", f"10.3.0.{i % 20 + 1}"
        port, t = 40000 + i % 20000, t0 + i * 0.005  # a new fetch every 5 ms, about four open
        steps = [(c, s, port, 443, S, 0), (s, c, 443, port, S | A, 0), (c, s, port, 443, A, 0),
                 (c, s, port, 443, A, 300), (s, c, 443, port, A, 1200), (s, c, 443, port, A, 1200),
                 (s, c, 443, port, A, 900), (c, s, port, 443, F | A, 0), (s, c, 443, port, F | A, 0),
                 (c, s, port, 443, A, 0)]  # fmt: skip
        pkts = [(t + k * 0.002, frame(*st[:4], 6, st[4], st[5])) for k, st in enumerate(steps)]
        if i % 10 == 0:
            pkts[:0] = [(t - 0.004, frame(c, "10.3.0.53", port, 53, 17, size=30)),
                        (t - 0.003, frame("10.3.0.53", c, 53, port, 17, size=46))]  # fmt: skip
        for ts, buf in pkts:
            records.append(
                struct.pack("<IIII", int(ts), round(ts % 1 * 1e6), len(buf), len(buf)) + buf
            )
        n, i = n + len(pkts), i + 1
    path.write_bytes(b"".join(records))
    return n


def capture_bench(packets: int = 200_000) -> dict:
    """Time the live sensor over a generated benign capture."""
    import tempfile

    from idsc.capture.sensor import Sensor, run_file

    class Timed(Sensor):
        def packet(self, ts, buf):
            before, start = self.events, time.perf_counter()
            super().packet(ts, buf)
            if self.events > before:  # this packet closed a flow and its line was written
                self.lags.append(time.perf_counter() - start)

        def _write(self, flows):
            if self.last_ts is not None:
                self.holds += [self.last_ts - f.last for f in flows]
            super()._write(flows)

    with tempfile.TemporaryDirectory() as tmp:
        pcap = Path(tmp) / "benign.pcap"
        total = benign_capture(pcap, packets)
        sensor = Timed(Path(tmp) / "events.jsonl", Path(tmp) / "sensor.json", b"k" * 32)
        sensor.lags, sensor.holds = [], []
        started = time.perf_counter()
        run_file(sensor, pcap)
        elapsed = time.perf_counter() - started
    lags, holds = np.array(sensor.lags), np.array(sensor.holds)
    pps = total / elapsed
    return {
        "packets": total,
        "events": sensor.events,
        "seconds": elapsed,
        "packets_per_second": pps,
        "packets_per_second_target": 10_000,
        "close_to_line_lag_s": {
            "p50": float(np.percentile(lags, 50)),
            "p99": float(np.percentile(lags, 99)),
            "max": float(lags.max()),
        },  # fmt: skip
        "lag_target_s": 1.0,
        "reorder_hold_s": {
            "p50": float(np.percentile(holds, 50)),
            "p95": float(np.percentile(holds, 95)),
            "max": float(holds.max()),
        },  # fmt: skip
        "reorder_hold_note": "capture time a finished flow waited for an earlier flow that was still open; at most the 30 s idle timeout",
        "met": bool(pps >= 10_000 and lags.max() < 1.0),
        "machine": f"{platform.system()} {platform.machine()}, Python {platform.python_version()}",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def main(argv: list[str] | None = None) -> dict:
    """Run the benchmark and write reports/bench.json."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rate", type=float, default=50.0)
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--out", type=Path, default=Path("reports/bench.json"))
    ap.add_argument("--capture", action="store_true", help="benchmark the live sensor instead")
    args = ap.parse_args(argv)
    if args.capture:
        report = json.loads(args.out.read_text()) if args.out.exists() else {}
        report["capture"] = capture_bench()
        args.out.write_text(json.dumps(report, indent=1) + "\n")
        print(json.dumps(report["capture"], indent=1))
        return report

    settings = Settings.from_env()
    paths = [p for p in list_bundles(settings.models_dir) if p.name.startswith("lite28")]
    path = sorted(paths, key=lambda p: (p.name.endswith("-demo"), p.name))[0]
    bundle = load_bundle(path)
    store = Store(store_max=settings.store_max)
    runner = Runner(Pipeline(bundle, store), settings)
    templates = [e for _, e in replay_source(settings, "live28").items[:2000]]
    source = RateSource(templates, args.rate, args.seconds)
    started = time.monotonic()
    runner.start(source, "bench")
    runner.thread.join(timeout=args.seconds + 30)
    elapsed = time.monotonic() - started
    lat = np.array(store.latencies(n=10**9))

    # Memory of the whole app: render every page through Streamlit in this same process.
    from tools.smoke import PAGES, run_page

    for page in PAGES:
        run_page(page, fill=True)

    report = {
        "bundle": bundle.id,
        "demo": bundle.demo,
        "target_rate_eps": args.rate,
        "seconds": args.seconds,
        "events_scored": runner.scored,
        "events_skipped": runner.skipped,
        "throughput_eps": runner.scored / elapsed,
        "event_to_store_latency_s": {
            "p50": float(np.percentile(lat, 50)),
            "p95": float(np.percentile(lat, 95)),
            "max": float(lat.max()),
        },
        "p95_target_s": 2.0,
        "p95_met": bool(np.percentile(lat, 95) < 2.0),
        "median_model_latency_ms": runner.median_latency_ms(),
        "peak_memory_mb": peak_rss_mb(),
        "memory_target_mb": 512,
        "memory_method": "peak resident memory of one process that ran the benchmark and rendered every page with Streamlit AppTest",
        "machine": f"{platform.system()} {platform.machine()}, Python {platform.python_version()}",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    report["memory_met"] = report["peak_memory_mb"] < 512
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))
    return report


if __name__ == "__main__":
    main()
