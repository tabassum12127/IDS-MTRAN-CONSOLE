"""Live page: choose a source, start it and watch scored events arrive."""

from __future__ import annotations

import streamlit as st

from idsc.auth.roles import ADMIN, VIEWER, require_role
from idsc.core.schema import IdscError
from idsc.service import pipeline as sources
from idsc.service.baseline import BaselineRecorder
from idsc.service.runner import Runner
from idsc.ui import access, components, copy, laptop

SPEEDS = [1, 2, 5, 10, 20, 50, 100]


def _pick_bundle(feature_set: str) -> None:
    """Switch to a bundle of a feature set, preferring trained bundles to demo ones."""
    name = access.preferred_bundle(st.session_state.bundle_paths, feature_set)
    if name:
        st.session_state.bundle_name = name


def _on_model_toggle() -> None:
    _pick_bundle(st.session_state.model_toggle or "lite28")


def _on_source_change() -> None:
    if st.session_state.source_kind != "replay":
        _pick_bundle("lite28")  # captures only have the 28 header features


def _start(runner: Runner, kind: str, upload) -> None:
    settings, bundle = st.session_state.settings, st.session_state.bundle
    try:
        if kind == "replay":
            src = sources.replay_source(settings, bundle.preprocess["feature_set"])
        elif kind == "recorded":
            src = sources.recorded_source(settings)
        elif kind == "live":
            src = sources.live_source(settings)
        else:
            bar = st.progress(0.0, text="Reading capture headers")
            src, summary = sources.pcap_source(
                settings,
                bundle,
                upload.getvalue(),
                upload.name,
                lambda f: bar.progress(f, text="Reading capture headers"),
            )
            bar.empty()
            note = " Stopped at the packet limit." if summary.truncated else ""
            st.toast(
                f"{summary.packets:,} packets read, {len(src.items):,} connections found.{note}"
            )
        runner.start(src, kind, st.session_state.get("speed", 10))
    except IdscError as e:
        st.error(str(e))


def _settings_drawer(runner: Runner, ro: bool = False) -> None:
    settings = st.session_state.settings
    p = runner.pipeline
    with st.popover("Settings", icon=":material/tune:"):
        p.threshold = st.slider(
            "Alert threshold (attack score)",
            0.05,
            0.99,
            float(round(p.threshold, 3)),
            0.01,
            disabled=ro,
            help="Events at or above this attack score raise an alert. A recorded baseline sets it for you.",
        )
        st.divider()
        st.markdown("**Baseline**")
        st.caption(
            "Record normal traffic for a while. The threshold then becomes the 99.9th percentile of the attack scores seen."
        )
        if p.recorder is None:
            minutes = st.number_input(
                "Recording length (minutes)", 1.0, 120.0, settings.baseline_min, 1.0, disabled=ro
            )
            if st.button("Start baseline recording", disabled=not runner.running or ro):
                p.recorder = BaselineRecorder(minutes, settings.baseline_min_records, p.threshold)
                st.rerun()
            if not runner.running:
                st.caption("Start a source first; the baseline records what it scores.")
        else:
            done = p.recorder.progress()
            st.progress(done, text=f"{len(p.recorder.scores):,} records, {done:.0%} done")
            c1, c2 = st.columns(2)
            if c1.button("Finish baseline", disabled=done < 1.0 or ro, type="primary"):
                p.finish_baseline()
                st.rerun()
            if c2.button("Cancel", disabled=ro):
                p.recorder = None
                st.rerun()
        if p.baseline:
            b = p.baseline
            st.caption(f"Baseline of {b.records:,} records set the threshold to {b.threshold:.3f}.")
            if b.alerts_at_old_threshold:
                st.warning(
                    f"{b.alerts_at_old_threshold:,} baseline records were alerts at the old threshold. If that traffic was not normal, record the baseline again."
                )


def render() -> None:
    """Draw the Live page."""
    require_role(ADMIN, VIEWER)
    ro = access.read_only()
    runner: Runner = st.session_state.runner
    store, settings, bundle = (
        st.session_state.store,
        st.session_state.settings,
        st.session_state.bundle,
    )
    st.title("Live")
    components.about_page("live")
    actor = access.actor()
    blocked = access.live_capture_block(settings, actor)
    # Red team never reaches this page; the viewer role never sees the My laptop source.
    options = [k for k in copy.SOURCES if k != "live" or (actor and actor.role == ADMIN)]

    c1, c2, c3 = st.columns([4, 3, 2], vertical_alignment="bottom")
    kind = c1.segmented_control(
        "Source",
        options,
        format_func=copy.SOURCES.get,
        default="replay",
        required=True,
        key="source_kind",
        on_change=_on_source_change,
        disabled=ro,
    )
    if kind == "replay":
        current = bundle.card["name"]
        c2.segmented_control(
            "Model",
            ["lite28", "full41"],
            default=current if current in ("lite28", "full41") else None,
            key="model_toggle",
            on_change=_on_model_toggle,
            disabled=runner.running or ro,
            help="full41 uses all 41 features; lite28 only the 28 that packet headers can give.",
        )
    speed = c3.select_slider(
        "Speed",
        SPEEDS,
        value=10,
        format_func=lambda s: f"{s}x",
        key="speed",
        disabled=kind in ("live",) or ro,
    )
    runner.speed = float(speed)
    st.caption(copy.SOURCE_HELP[kind])

    upload, can_start, laptop_on = None, True, False
    if kind == "pcap":
        upload = st.file_uploader(
            "Capture file",
            type=["pcap", "pcapng", "cap"],
            max_upload_size=settings.pcap_max_mb,
            disabled=ro,
        )
        can_start = upload is not None
    elif kind == "recorded" and not settings.recorded_path.exists():
        st.info(copy.NO_RECORDING)
        can_start = False
    elif kind == "live":
        if blocked:
            st.info(blocked)
            can_start = False
        else:
            laptop_on = can_start = st.checkbox(copy.CONSENT, key="live_consent", disabled=ro)
            if laptop_on:
                laptop.steps(laptop.one_button())

    row = st.container(horizontal=True, vertical_alignment="center")
    if row.button(
        "Start",
        type="primary",
        key="idsc-start",
        disabled=runner.running or not can_start or ro,
        icon=":material/play_arrow:",
    ):
        if kind == "live" and laptop.one_button():
            laptop.start_sensor(settings)  # opens the macOS password window
        _start(runner, kind, upload)
        st.rerun()
    if row.button("Stop", disabled=not runner.running or ro, icon=":material/stop:"):
        runner.stop()
        laptop.stop_sensor()
        st.rerun()
    with row:
        _settings_drawer(runner, ro)
    if laptop_on:
        with row:
            laptop.clear_button(settings, runner, laptop.connected(settings), ro)
    if runner.error:
        st.error(f"The runner stopped: {runner.error}")

    components.viewport_slot("live")

    @st.fragment(run_every=1.0)
    def live_view() -> None:
        if laptop_on:
            c1, c2 = st.columns([3, 2])
            with c1:
                laptop.sensor_card(settings)
            with c2:
                laptop.baseline_guide(runner, settings, ro)
            laptop.lane_table(store)
        if runner.source_name == "live" and laptop.shift_detected(store, runner.pipeline.bundle):
            laptop.shift_banner()
        latency = runner.median_latency_ms()
        components.kpis([
            ("Events scored", f"{runner.scored:,}", "", False, "tween"),
            ("Events per second", f"{runner.events_per_second():.1f}", "", False, ""),
            ("Alerts", f"{runner.alerts:,}", "", runner.alerts > 0, "roll"),
            ("Unfamiliar flags", f"{runner.unfamiliar:,}", "", False, "tween"),
            ("Median latency", "n/a" if latency is None else f"{latency:.2f}", "" if latency is None else "ms", False, ""),
            ("Events skipped", f"{runner.skipped:,}", "", runner.skipped > 0, "tween"),
        ])  # fmt: skip
        components.pulse(list(runner.score_log), runner.pipeline.threshold, runner.scored)
        rows = store.recent(50)
        if runner.labelled and runner.source_name == "replay":
            st.caption(
                f"Agreement with true labels so far: {runner.correct / runner.labelled:.1%} of {runner.labelled:,} labelled events."
            )
        if not rows:
            components.empty(copy.FEED_EMPTY)
        else:
            components.feed(rows, runner.pipeline.threshold)

    live_view()
