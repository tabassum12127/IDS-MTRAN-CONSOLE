"""The My laptop source on the Live page: steps, sensor card, shift banner, baseline guide, clear.

On macOS, Start runs the sensor as a child process (python -m idsc.capture --ask-password):
macOS asks for the password in its own window, for tcpdump alone. Elsewhere the sensor runs in
its own terminal from the launcher. This module never imports the capture code.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import streamlit as st

from idsc.core.bundle import Bundle
from idsc.core.drift import MAJOR
from idsc.service.baseline import BaselineRecorder
from idsc.service.pipeline import drift_rows
from idsc.service.runner import Runner
from idsc.service.settings import Settings
from idsc.store.sqlite import Store
from idsc.ui import copy
from idsc.ui.components import esc
from idsc.ui.fx.fx import lane

STALL_S = 5.0  # no heartbeat for this long: the sensor is stalled
SHIFT_WINDOW, SHIFT_MIN, SHIFT_UNFAMILIAR = 500, 50, 0.20
LEARN_MINUTES = 10.0
LIVE_FILES = ("events.jsonl", "events.jsonl.1", "sensor.json", "sensor.json.tmp", ".key")


_children: dict[str, subprocess.Popen] = {}  # the sensor this server started, if any


def one_button(system: str | None = None) -> bool:
    """True when Start can open the macOS password window itself."""
    return (system or platform.system()) == "Darwin" and shutil.which("osascript") is not None


def sensor_args(settings: Settings) -> list[str]:
    """Return the fixed command that starts the sensor with the macOS password window."""
    return [sys.executable, "-m", "idsc.capture", "--ask-password",
            "--out", str(settings.live_path.resolve()),
            "--status", str(status_path(settings).resolve())]  # fmt: skip


def start_sensor(settings: Settings, popen=subprocess.Popen) -> None:
    """Start the sensor unless one is already running; it shows the password window."""
    if child_running() or connected(settings):
        return
    root = settings.live_path.resolve().parent.parent  # live/ sits in the project folder
    _children["sensor"] = popen(sensor_args(settings), cwd=root, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip


def child_running() -> bool:
    p = _children.get("sensor")
    return p is not None and p.poll() is None


def stop_sensor(timeout: float = 5.0) -> None:
    """Stop the sensor this server started; tcpdump ends with it."""
    p = _children.pop("sensor", None)
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout)
    except subprocess.TimeoutExpired:
        p.kill()


def status_path(settings: Settings) -> Path:
    return settings.live_path.parent / "sensor.json"


def read_status(path: Path) -> dict[str, Any] | None:
    """Return the sensor's status record, or None if there is none or it is half written."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def sensor_state(status: dict[str, Any] | None, now: float) -> tuple[str, str, str]:
    """Return (label, plain reason, dot class) for the sensor card."""
    if not status:
        return "Not started", "No sensor has run yet. Tick the box and press Start.", "idle"
    if status.get("state") == "error":
        return "Error", status.get("error") or "The sensor stopped with an error.", "error"
    if status.get("state") == "stopped":
        return "Not started", "The last run has stopped. Press Start to run it again.", "idle"
    if status.get("state") == "starting":
        return ("Waiting", "Waiting for capture to start. If macOS shows a password window, type "
                "your password there: it applies to tcpdump only.", "idle")  # fmt: skip
    age = now - float(status.get("updated_at") or 0)
    if age > STALL_S:
        return ("Stalled", f"No heartbeat for {age:.0f} s. Check the capture window: it may have "
                "stopped, or the network may have changed.", "stopped")  # fmt: skip
    return "Connected", f"Reading {status.get('interface')} ({status.get('link_type')}).", "running"


def connected(settings: Settings) -> bool:
    return sensor_state(read_status(status_path(settings)), time.time())[0] == "Connected"


def sensor_card(settings: Settings) -> str:
    """Draw the sensor card and return its state label."""
    status, now = read_status(status_path(settings)), time.time()
    label, reason, dot = sensor_state(status, now)
    s = status or {}
    prev = st.session_state.get("_sensor_prev")
    pps = 0.0
    if prev and s.get("updated_at", 0) > prev[0] and label == "Connected":
        pps = (s["packets_seen"] - prev[1]) / (s["updated_at"] - prev[0])
    if s:
        st.session_state._sensor_prev = (s.get("updated_at", 0), s.get("packets_seen", 0))
    drops = int(s.get("queue_drops") or 0) + int(s.get("kernel_drops") or 0)
    skipped = sum((s.get("packets_skipped") or {}).values())
    cells = [
        ("Packets a second", f"{max(pps, 0):,.0f}"),
        ("Connections open", f"{s.get('open_flows', 0) + s.get('waiting_flows', 0):,}"),
        ("Summaries written", f"{s.get('events_written', 0):,}"),
        ("Dropped", f"{drops:,}"),
    ]
    dl = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k, v in cells)
    note = f"<p>{skipped:,} packets skipped (not TCP, UDP or ICMP).</p>" if skipped else ""
    st.html(
        f'<div class="idsc-card idsc-sensor" role="status" aria-label="Sensor {esc(label)}">'
        f'<h4><span class="idsc-dot {esc(dot)}"></span>Sensor: {esc(label)}</h4>'
        f"<p>{esc(reason)}</p><dl>{dl}</dl>{note}</div>"
    )
    return label


LANE_WINDOW = 2000  # the newest live connections the lane table describes


def lane_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return one row per busy lane: connections, top services, alerts and unfamiliar flags.

    Built from hashed destinations and port-based services only, so it never names a host.
    """
    lanes: dict[int, dict[str, Any]] = {}
    for r in rows:
        x = lanes.setdefault(lane(r["dst"]), {"n": 0, "alerts": 0, "unfamiliar": 0,
                                               "services": Counter()})  # fmt: skip
        x["n"] += 1
        x["alerts"] += int(r["alert"])
        x["unfamiliar"] += int(r["unfamiliar"])
        x["services"][r["service"] or "other"] += 1
    out = []
    for ln, x in sorted(lanes.items()):
        top = ", ".join(f"{copy.SERVICE_NAMES.get(k, k)} {v / x['n']:.0%}"
                        for k, v in x["services"].most_common(3))  # fmt: skip
        out.append({"Lane": f"lane {ln + 1:02d}", "Connections": x["n"], "Main services": top,
                    "Alerts": x["alerts"], "Unfamiliar": x["unfamiliar"]})  # fmt: skip
    return out


def lane_table(store: Store) -> None:
    """What each lane carries, without saying who it talks to."""
    rows = lane_summary(store.live_lanes(LANE_WINDOW))
    with st.expander("What each lane carries"):
        st.caption(copy.LANES_HELP)
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
        else:
            st.caption("No live connections yet.")


def shift_detected(store: Store, bundle: Bundle) -> bool:
    """True when recent live traffic looks unlike the training data (unfamiliar share or PSI)."""
    rows = [r for r in store.recent(SHIFT_WINDOW) if r["source_kind"] == "live"]
    if len(rows) < SHIFT_MIN:
        return False
    if sum(r["unfamiliar"] for r in rows) / len(rows) > SHIFT_UNFAMILIAR:
        return True
    top = drift_rows(bundle, [json.loads(r["features"]) for r in rows], None, top=1)
    return bool(top) and top[0]["psi_training"] > MAJOR


def shift_banner() -> None:
    st.html(
        f'<div class="idsc-banner" role="alert">{esc(copy.SHIFT)} '
        '<a href="./model" target="_self">Read the honest limits on the Model page.</a></div>'
    )


def _shares(ref: dict[str, Any], top: int = 3) -> str:
    items = sorted(ref.get("shares", {}).items(), key=lambda kv: -kv[1])[:top]
    return ", ".join(f"{esc(k)} {v:.0%}" for k, v in items)


def baseline_guide(runner: Runner, settings: Settings, ro: bool) -> None:
    """Guide a 10-minute recording of ordinary use; show what was learned."""
    p = runner.pipeline
    live = runner.running and runner.source_name == "live"
    st.markdown("**Learn this laptop's normal**")
    if p.recorder is not None:
        done = p.recorder.progress()
        st.progress(done, text=f"{len(p.recorder.scores):,} connections, {done:.0%} of "
                    f"{p.recorder.minutes:.0f} minutes or {settings.baseline_min_records} connections")  # fmt: skip
        c1, c2 = st.columns(2)
        if c1.button("Finish", disabled=done < 1.0 or ro, type="primary", key="learn-finish"):
            p.finish_baseline()
            st.rerun()
        if c2.button("Cancel", disabled=ro, key="learn-cancel"):
            p.recorder = None
            st.rerun()
        return
    if p.baseline is not None:
        b, ref = p.baseline, p.baseline.reference
        other = ref.get("service", {}).get("shares", {}).get("other", 0.0)
        st.html(
            f"<p>Learned from {b.records:,} connections. Top services: {_shares(ref.get('service', {}))}. "
            f"Share of other: {other:.0%}. Flags: {_shares(ref.get('flag', {}))}. "
            f"The alert threshold is now {b.threshold:.3f}, the 99.9th percentile of these scores.</p>"
        )
    st.caption(
        f"Use the computer normally for about {LEARN_MINUTES:.0f} minutes (at least "
        f"{settings.baseline_min_records} connections). Alerts then mean unusual for this computer."
    )
    if st.button("Start learning", disabled=not live or ro, key="learn-start",
                 icon=":material/school:"):  # fmt: skip
        p.recorder = BaselineRecorder(LEARN_MINUTES, settings.baseline_min_records, p.threshold)
        st.rerun()


def delete_live_files(folder: Path) -> int:
    """Delete the sensor's own files in folder, and nothing else; return how many went."""
    removed = 0
    for name in LIVE_FILES:
        f = folder / name
        if f.is_file():
            f.unlink()
            removed += 1
    return removed


def clear_button(settings: Settings, runner: Runner, connected: bool, ro: bool) -> None:
    with st.popover("Clear live data", icon=":material/delete:", disabled=ro):
        st.write(copy.CLEAR_LIVE)
        if connected:
            st.caption("Stop capture first: press Stop, or Ctrl+C in the launcher window.")
        if st.button("Delete live data", type="primary", disabled=connected, key="clear-live"):
            if runner.source_name == "live":
                runner.stop()
            n = delete_live_files(settings.live_path.parent)
            st.session_state.pop("_sensor_prev", None)
            st.toast(f"Deleted {n} live data files.")


def steps(button: bool) -> None:
    """The first-run panel: what to do, with the exact command to copy."""
    items = copy.LIVE_STEPS_BUTTON if button else copy.LIVE_STEPS
    st.html("<ol class='idsc-steps'>" + "".join(f"<li>{esc(s)}</li>" for s in items) + "</ol>")
    if not button:
        st.code(copy.LIVE_LAUNCHER, language="bash")
    with st.expander("Or start it from a Terminal" if button else "Or type the command yourself"):
        if button:
            st.caption(copy.LIVE_LAUNCHER_NOTE)
            st.code(copy.LIVE_LAUNCHER, language="bash")
        st.code(copy.LIVE_PIPELINE, language="bash")
        st.caption(copy.LIVE_PIPELINE_NOTE)
    st.caption(copy.LIVE_DELAY)
