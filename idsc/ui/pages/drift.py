"""Drift page: which features have moved away from training, and from the recorded baseline."""

from __future__ import annotations

import streamlit as st

from idsc.auth.roles import ADMIN, VIEWER, require_role
from idsc.core.drift import MAJOR, STABLE, band
from idsc.service.pipeline import DriftWatch, drift_rows
from idsc.ui import access, components, copy

MIN_EVENTS = 200


def render() -> None:
    """Draw the Drift page."""
    require_role(ADMIN, VIEWER)
    store, bundle, runner = st.session_state.store, st.session_state.bundle, st.session_state.runner
    settings = st.session_state.settings
    st.title("Drift")
    components.about_page("drift")
    left, right = st.columns([2, 1], gap="large")
    with right:
        components.card("What drift means", f"<p>{copy.DRIFT_CARD}</p>")
        sustain = st.number_input(
            "Warn after a major change lasts (minutes)",
            1.0,
            240.0,
            settings.drift_sustain_min,
            1.0,
            key="drift_sustain",
            disabled=access.read_only(),
            help="Use 1 minute for a demonstration. " + components.term("PSI"),
        )
    watch: DriftWatch = st.session_state.setdefault("drift_watch", DriftWatch(sustain * 60))
    watch.sustain_s = sustain * 60

    with left:

        @st.fragment(run_every=5.0)
        def drift_view() -> None:
            recent = store.recent_features(2000)
            if len(recent) < MIN_EVENTS:
                components.empty(copy.DRIFT_EMPTY)
                return
            rows = drift_rows(bundle, recent, runner.pipeline.baseline)
            largest = max(max(r["psi_training"], r["psi_baseline"] or 0) for r in rows)
            if watch.update(largest):
                minutes = (watch.history[-1][0] - watch.above_since) / 60
                components.banner(
                    f"Major drift: the largest PSI has stayed above 0.25 for {minutes:.0f} minutes. Treat scores with caution and consider recording a new baseline.",
                    fx="drift-banner",
                )
            ref = (
                "training data and the recorded baseline"
                if runner.pipeline.baseline
                else "training data (record a baseline on the Live page to compare with your own network too)"
            )
            st.caption(
                f"Top 10 features by PSI over the newest {len(recent):,} events, against {ref}. Largest PSI {largest:.2f} ({band(largest)})."
            )
            refs = [
                ("training", "psi_training", "var(--idsc-teal)"),
                ("baseline", "psi_baseline", "var(--idsc-muted)"),
            ]
            components.hbars(
                [
                    (
                        r["feature"],
                        [(ref, r[key], colour) for ref, key, colour in refs if r[key] is not None],
                        f"{max(r['psi_training'], r['psi_baseline'] or 0):.2f}",
                    )
                    for r in rows
                ],
                max(0.3, largest * 1.1),
                group="psi",
                ticks=((STABLE, "0.1, stable below"), (MAJOR, "0.25, major change above")),
                legend=tuple(
                    (ref, colour)
                    for ref, key, colour in refs
                    if any(r[key] is not None for r in rows)
                )
                + (("Dashed lines: 0.1 stable, 0.25 major", ""),),
            )

        drift_view()
