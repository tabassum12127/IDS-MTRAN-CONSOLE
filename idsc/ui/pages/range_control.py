"""Range Control: the admin's view of the Red Team Range. Viewers see it read-only."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from idsc.auth.roles import ADMIN, VIEWER, require_role
from idsc.service.range_hub import CEILINGS, MODES, SENSORS, catalogue
from idsc.ui import access, components

REPORT = Path("reports/range_detection.json")
MODE_LABELS = {"closed": "Closed", "invite": "Invite code", "open": "Open"}
SENSOR_LABELS = {"network": "Network (lite28)", "network_host": "Network and host (full41)"}


def simulator_check(compact: bool = False) -> None:
    """Show reports/range_detection.json with its caveat (also used on the Model page)."""
    if not REPORT.exists():
        st.caption("No simulator check yet. Run: python -m evaluation.range_report")
        return
    r = json.loads(REPORT.read_text())
    st.caption(r["caveat"])
    rows = []
    for sid, per in r["scenarios"].items():
        s = catalogue.CATALOGUE[sid]
        row = {"Scenario": s.title + (" (unseen)" if s.unseen else ""), "Family": s.family}
        for sensor, m in per.items():
            short = "lite28" if sensor == "network" else "full41"
            row[f"Detected, {short}"] = m["detection_rate"]
            row[f"First detection s, {short}"] = m["time_to_first_detection_s"]
            if s.unseen:
                row[f"Unfamiliar, {short}"] = m["unfamiliar_rate"]
        rows.append(row)
    table = pd.DataFrame(rows)
    cfg = {c: st.column_config.ProgressColumn(c, min_value=0.0, max_value=1.0, format="%.2f")
           for c in table.columns if c.startswith(("Detected", "Unfamiliar"))}  # fmt: skip
    st.dataframe(table, hide_index=True, column_config=cfg, height=300 if compact else 740)
    st.caption(
        f"{r['runs_per_scenario']} runs per scenario at default settings, generated {r['generated_at']}."
    )


def _settings(actor, hub, ro: bool) -> None:
    cfg = hub.config
    with st.form("range-settings", border=False):
        mode = st.segmented_control(
            "Who may join", list(MODES), default=cfg.mode, format_func=MODE_LABELS.get,
            required=True, disabled=ro,
        )  # fmt: skip
        c1, c2, c3 = st.columns(3)
        max_attackers = c1.number_input(
            "Players online, at most", 1, CEILINGS["max_attackers"], cfg.max_attackers, disabled=ro
        )
        max_campaigns = c2.number_input(
            "Campaigns per player", 1, CEILINGS["max_campaigns"], cfg.max_campaigns, disabled=ro
        )
        global_eps = c3.number_input(
            "Scored events a second, all players",
            10,
            CEILINGS["global_eps"],
            cfg.global_eps,
            10,
            disabled=ro,
        )
        c1, c2, c3 = st.columns(3)
        background = c1.number_input(
            "Office background, events a second",
            0.0,
            CEILINGS["background_eps"],
            float(cfg.background_eps),
            1.0,
            disabled=ro,
        )
        scale = c2.number_input(
            "Simulated clock (slow motion)", 1.0, CEILINGS["scale"], float(cfg.scale), 1.0, disabled=ro,
            help="One simulated second lasts this many real seconds, so modest real rates give realistic 2-second windows.",
        )  # fmt: skip
        sensor = c3.selectbox(
            "Sensor",
            list(SENSORS),
            index=list(SENSORS).index(cfg.sensor),
            format_func=SENSOR_LABELS.get,
            disabled=ro,
        )
        if st.form_submit_button("Apply settings", type="primary", disabled=ro):
            try:
                hub.set_config(
                    actor, mode=mode, max_attackers=int(max_attackers), max_campaigns=int(max_campaigns),
                    global_eps=int(global_eps), background_eps=float(background), scale=float(scale),
                    sensor=sensor,
                )  # fmt: skip
                st.toast("Range settings saved.")
            except ValueError as e:
                st.error(str(e))


def render() -> None:
    """Draw Range Control."""
    actor = require_role(ADMIN, VIEWER)
    ro = access.read_only()
    hub = access.hub()
    st.title("Range Control")
    components.about_page("range_control")
    if not hub.admin_configured:
        components.banner(
            "No admin account is configured, so the Range stays closed. See HOW_TO_SETUP.md."
        )

    @st.fragment(run_every=2.0)
    def status() -> None:
        s = hub.status(actor)
        p95 = "n/a" if s["p95_latency_s"] is None else f"{s['p95_latency_s']:.2f}"
        state = "Paused" if s["paused"] else MODE_LABELS[s["mode"]]
        components.kpis([
            ("Range", state, "", s["paused"], ""),
            ("Players online", f"{s['attackers']}", "", False, "tween"),
            ("Campaigns", f"{s['campaigns']}", "", False, "tween"),
            ("Events per second", f"{s['eps']:.0f}", "", False, ""),
            ("Capacity used", f"{s['capacity']:.0%}", "", s["busy"], ""),
            ("p95 latency", p95, "" if s["p95_latency_s"] is None else "s", False, ""),
        ])  # fmt: skip
        st.html(
            f'<div class="idsc-capacity" role="img" aria-label="Capacity used {s["capacity"]:.0%}">'
            f'<i style="transform:scaleX({s["capacity"]:.3f})"></i></div>'
        )
        if s["busy"]:
            components.banner(
                f"Range busy: intensity reduced. {s['skipped']:,} events skipped so far."
            )
        code = s.get("code")
        if code and s["mode"] == "invite":
            st.html(f'<p class="idsc-code">Range code <b>{components.esc(code)}</b></p>')
        st.caption(
            f"Model in use: {s['model']}. Simulated clock {s['scale']:g}x slow motion. {s['stored']:,} Range events kept."
        )

    status()

    row = st.container(horizontal=True, vertical_alignment="center")
    paused = hub.config.paused
    if row.button(
        "Resume range" if paused else "Pause range",
        type="primary",
        icon=":material/play_arrow:" if paused else ":material/pan_tool:",
        disabled=ro,
        help="The kill switch: stops every campaign and the background at once.",
    ):
        hub.pause(actor, not paused)
        st.rerun()
    if row.button("New range code", icon=":material/key:", disabled=ro):
        hub.rotate_code(actor)
        st.rerun()
    if row.button("Clear data", icon=":material/delete_sweep:", disabled=ro):
        hub.clear(actor)
        st.rerun()

    with st.expander("Settings", icon=":material/tune:"):
        _settings(actor, hub, ro)

    components.viewport_slot("range")

    @st.fragment(run_every=2.0)
    def tables() -> None:
        rows = hub.attacker_table(actor)
        st.markdown("#### Players and campaigns")
        if not rows:
            components.empty(
                (
                    "Nobody here yet",
                    "Share the Range address and code. Players appear here when they join.",
                )
            )
        else:
            table = pd.DataFrame([
                {"Codename": r["codename"], "Scenario": r.get("title", ""), "Target": r.get("target", ""),
                 "Started": r.get("started_at", ""), "Events": r.get("sent", 0),
                 "Detected share": r.get("detected_share"), "State": r["state"]}
                for r in rows
            ])  # fmt: skip
            st.dataframe(
                table, hide_index=True, height=260,
                column_config={"Detected share": st.column_config.ProgressColumn("Detected share", min_value=0.0, max_value=1.0, format="%.2f")},
            )  # fmt: skip
        online = sorted({r["codename"] for r in rows if r["state"] != "finished"})
        if online:
            c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
            who = c1.selectbox("Remove a player", online, disabled=ro, key="kick_who")
            if c2.button("Remove", disabled=ro, icon=":material/person_remove:"):
                hub.kick(actor, who)
                st.rerun()

    tables()

    st.markdown("#### Audit log")
    audit = hub.audit_rows(actor)
    st.caption("Codenames, scenarios, settings and times only. No addresses are stored.")
    if audit:
        st.dataframe(pd.DataFrame(audit[::-1]), hide_index=True, height=220)
        out = io.StringIO()
        keys = sorted({k for r in audit for k in r})
        w = csv.DictWriter(out, fieldnames=keys)
        w.writeheader()
        w.writerows(audit)
        st.download_button("Export audit log (CSV)", out.getvalue(), "range_audit.csv", "text/csv",
                           icon=":material/download:", disabled=ro)  # fmt: skip

    st.markdown("#### Simulator check", help="Detection rates of every scenario, run headless.")
    simulator_check()
