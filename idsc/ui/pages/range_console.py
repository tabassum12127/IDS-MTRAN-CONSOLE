"""Red Team Console: pick a scenario from the closed catalogue, launch it, read the report.

Simulation only. The console sends a request (scenario, target role, intensity, duration,
stealth); the server validates it and creates labelled connection summaries in-process.
"""

from __future__ import annotations

import json

import streamlit as st

from idsc.auth.roles import REDTEAM, require_role, sign_out
from idsc.core.explain import occlusion, sentence
from idsc.service.range_hub import catalogue, learn
from idsc.ui import access, components, copy
from idsc.ui.theme import CLASS_COLOURS

SHORT = {"dos": "DoS", "probe": "Probe", "r2l": "R2L", "u2r": "U2R"}


def _pick(sid: str) -> None:
    st.session_state.rc_pick = sid


def _grid() -> None:
    for family, scenarios in catalogue.by_family().items():
        st.markdown(f"**{catalogue.FAMILY_TITLES[family]}** ({SHORT[family]})")
        row = st.container(horizontal=True, gap="small", key=f"idsc-attacks-{family}")
        for s in scenarios:
            label = s.title + (" (unseen by the model)" if s.unseen else "")
            row.button(
                label,
                key=f"pick-{s.id}",
                on_click=_pick,
                args=(s.id,),
                type="primary" if st.session_state.get("rc_pick") == s.id else "secondary",
                help=s.summary,
            )


def _launcher(actor, hub) -> None:
    sid = st.session_state.get("rc_pick")
    if not sid:
        components.empty(
            ("Pick an attack", "Choose one of the 20 scenarios on the left to see its card.")
        )
        return
    s = catalogue.CATALOGUE[sid]
    card = learn.CARDS[sid]
    unseen = (
        '<p class="idsc-unseen">Unseen by the model: it never appeared in training.</p>'
        if s.unseen
        else ""
    )
    components.card(
        s.title,
        f"{unseen}<p>{components.esc(s.summary)}</p>"
        f"<p><b>In the data.</b> {components.esc(s.footprint)}</p>"
        f"<p><b>Detection.</b> {components.esc(card.detection)}</p>",
    )
    with st.form(f"launch-{sid}", border=False):
        target = st.selectbox("Target", s.targets, help="Hosts of the fictional Sandbox Office.")
        intensity = st.select_slider(
            "Intensity",
            list(catalogue.INTENSITY),
            value=3,
            format_func=lambda i: f"{i} (about {catalogue.INTENSITY_EPS[i]} events a second)",
        )
        duration = st.slider("Duration (seconds)", 10, 60, 20, 5)
        stealth = "low"
        if s.stealth:
            stealth = st.segmented_control(
                "Stealth", list(catalogue.STEALTH), default="low", required=True,
                help="Higher stealth slows the attack and quietens its footprint.",
            )  # fmt: skip
        launched = st.form_submit_button("Launch", type="primary", icon=":material/rocket_launch:")
    if launched:
        try:
            hub.launch(
                actor,
                {"scenario": sid, "target": target, "intensity": int(intensity),
                 "duration_s": int(duration), "stealth": stealth},
            )  # fmt: skip
            st.toast(f"{s.title} launched against the {target}.")
        except ValueError as e:
            st.error(str(e))
        except PermissionError as e:
            st.warning(str(e))


def _ring(progress: float, label: str) -> str:
    return (
        f'<div class="idsc-ring" style="--p:{progress:.3f}" role="img" '
        f'aria-label="{components.esc(label)}"><span>{progress:.0%}</span></div>'
    )


def _bundle_for(hub, model_id: str):
    for b in hub.bundles.values():
        if b.id == model_id:
            return b
    return next(iter(hub.bundles.values()))


def _report(actor, hub, c: dict) -> None:
    share = c["detected_share"]
    first = "never" if c["first_detection_s"] is None else f"{c['first_detection_s']:.1f} s"
    header_only = c["model"].startswith("lite28")
    total = max(sum(c["classes"].values()), 1)
    bars = [
        (name, [("share", n / total, CLASS_COLOURS.get(name, "#888"))], f"{n:,}")
        for name, n in sorted(c["classes"].items(), key=lambda kv: -kv[1])
    ]
    st.markdown(
        f"**{components.esc(c['title'])}** against the {components.esc(c['target'])} "
        f"({components.esc(c['host'])}), intensity {c['intensity']}, stealth {c['stealth']}"
    )
    components.kpis([
        ("Detection rate", "n/a" if share is None else f"{share:.0%}", "", False, ""),
        ("First detection", first, "", False, ""),
        ("Events", f"{c['sent']:,}", "", False, ""),
        ("Unfamiliar", f"{c['unfamiliar']:,}", "", False, ""),
    ])  # fmt: skip
    st.caption("Class the model gave your events")
    components.hbars(bars, 1.0, group=f"classes-{c['id']}")
    st.write(learn.reason(c["family"], share, header_only))
    event_id = c["sample_event"] or c["missed_event"]
    row = hub.event(actor, event_id) if event_id else None
    if row:
        bundle = _bundle_for(hub, row["model"])
        ranking = occlusion(bundle, json.loads(row["features"]), top=5)
        st.caption(
            f"Why one sample event was called {row['pred']} (drop when each feature is hidden)",
            help=components.term("occlusion"),
        )
        top = max((d for _, d in ranking), default=0.0) * 1.1 or 1.0
        components.hbars(
            [(n, [("drop", d, "var(--idsc-teal)")], f"{d:.3f}") for n, d in ranking],
            top,
            group=f"why-{c['id']}",
        )
        st.write(sentence(row["pred"], ranking))
    st.info("Try this next: " + learn.try_next(c["scenario"], c["stealth"], c["intensity"], share))


def render() -> None:
    """Draw the Red Team Console."""
    actor = require_role(REDTEAM)
    hub = access.hub()
    st.title("Range Console")
    components.banner(copy.SIMULATION_ONLY)
    components.about_page("range_console")

    @st.fragment(run_every=2.0)
    def header() -> None:
        try:
            s = hub.status(actor)
            hub.my_campaigns(actor)  # also marks this player as active
        except PermissionError as e:
            sign_out()
            st.warning(f"{e}")
            st.rerun()
        state = "Paused" if s["paused"] else "Open" if s["open"] else "Closed"
        components.kpis([
            ("Codename", actor.name, "", False, ""),
            ("Range", state, "", s["paused"], ""),
            ("Players online", f"{s['attackers']} of {s['max_attackers']}", "", False, ""),
            ("Capacity used", f"{s['capacity']:.0%}", "", s["busy"], ""),
            ("Sensor", "header only" if s["sensor"] == "network" else "network and host", "", False, ""),
        ])  # fmt: skip
        if s["busy"]:
            components.banner(
                f"Range busy: intensity reduced. {s['skipped']:,} events skipped so far."
            )

    header()
    components.viewport_slot("console")

    left, right = st.columns([3, 2], gap="large")
    with left:
        _grid()
    with right:
        _launcher(actor, hub)

    @st.fragment(run_every=1.0)
    def runs() -> None:
        try:
            mine = hub.my_campaigns(actor)
        except PermissionError:
            return
        running = [c for c in mine if c["state"] == "running"]
        done = [c for c in mine if c["state"] != "running"]
        if running:
            st.markdown("#### Running")
            for c in running:
                cols = st.columns([1, 4], vertical_alignment="center")
                cols[0].html(_ring(c["progress"], f"{c['title']} {c['progress']:.0%} done"))
                with cols[1]:
                    components.kpis([
                        ("Sent", f"{c['sent']:,}", "", False, "tween"),
                        ("Detected", f"{c['detected']:,}", "", c["detected"] > 0, "tween"),
                        ("Evaded", f"{c['evaded']:,}", "", False, "tween"),
                        ("Flagged unfamiliar", f"{c['unfamiliar']:,}", "", False, "tween"),
                    ])  # fmt: skip
                    if st.button("Stop", key=f"stop-{c['id']}", icon=":material/stop:"):
                        hub.stop_campaign(actor, c["id"])
                        st.rerun()
        if done:
            st.markdown("#### Reports")
            for i, c in enumerate(done[:5]):
                with st.expander(f"{c['title']}, started {c['started_at']}", expanded=i == 0):
                    _report(actor, hub, c)

    runs()
    components.card(
        "Rules and privacy",
        "<ul>" + "".join(f"<li>{components.esc(r)}</li>" for r in learn.RULES) + "</ul>",
    )
