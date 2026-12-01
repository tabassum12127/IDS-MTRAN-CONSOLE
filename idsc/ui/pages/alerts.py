"""Alerts page: filter alerts, open one, see why the model flagged it and record a verdict."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from idsc.auth.roles import ADMIN, VIEWER, require_role
from idsc.core.bundle import Bundle
from idsc.core.explain import occlusion, sentence
from idsc.core.schema import CLASSES
from idsc.ui import access, charts, components, copy

VERDICT_LABELS = {None: "Open", "confirmed": "Confirmed", "false_positive": "False positive"}


def _bundle_for(model_id: str) -> Bundle:
    current: Bundle = st.session_state.bundle
    if model_id == current.id:
        return current
    path = st.session_state.bundle_paths.get(model_id)
    return components.cached_bundle(str(path)) if path else current


def _detail(row: dict, index: int) -> None:
    store = st.session_state.store
    bundle = _bundle_for(row["model"])
    probs = json.loads(row["probs"])
    features = components.features_of(row)
    st.markdown(f"**{row['pred']}** with attack score {row['attack_score']:.2f}")
    flags = []
    if row["alert"]:
        flags.append("alert")
    if row["unfamiliar"]:
        flags.append(
            f"unfamiliar (novelty {row['novelty_score']:.2f} above {bundle.calibration['novelty_threshold']:.2f})"
        )
    st.caption(
        f"{row['source_kind'].upper()} event at {row['ts'][:19].replace('T', ' ')}. Flags: {', '.join(flags)}. Hashed {row['src']} to {row['dst']}."
    )
    if row["source_kind"] != "replay":
        st.caption(f"{copy.UNVALIDATED}: no true label exists for this event.")
    st.altair_chart(
        charts.class_bars({c: probs.get(c, 0.0) for c in CLASSES}, "Calibrated probability"),
        width="stretch",
    )
    ranking = occlusion(bundle, features, top=5)
    st.markdown("**Why**", help=components.term("occlusion"))
    st.write(sentence(row["pred"], ranking))
    st.caption(f"Drop in {row['pred']} probability when each feature is hidden")
    top = max((d for _, d in ranking), default=0.0) * 1.1 or 1.0
    components.hbars(
        [(name, [("drop", drop, "var(--idsc-teal)")], f"{drop:.3f}") for name, drop in ranking],
        top,
        group="occlusion",
        attrs=f' data-fx-detail="{components.esc(row["event_id"])}" data-fx-index="{index}"',
    )
    st.caption(f"Current verdict: {VERDICT_LABELS[row['verdict']]}")
    c1, c2 = st.columns(2)
    ro = access.read_only()
    if c1.button(
        "Confirm",
        icon=":material/check:",
        width="stretch",
        key=f"ok-{row['event_id']}",
        disabled=ro,
    ):
        store.set_verdict(row["event_id"], "confirmed")
        st.rerun()
    if c2.button(
        "False positive",
        icon=":material/close:",
        width="stretch",
        key=f"fp-{row['event_id']}",
        disabled=ro,
    ):
        store.set_verdict(row["event_id"], "false_positive")
        st.rerun()


def render() -> None:
    """Draw the Alerts page."""
    require_role(ADMIN, VIEWER)
    store = st.session_state.store
    st.title("Alerts")
    components.about_page("alerts")
    rows = store.alerts()
    if not rows:
        components.empty(copy.ALERTS_EMPTY)
        return

    f1, f2, f3, f4 = st.columns([3, 2, 2, 2], vertical_alignment="bottom")
    classes = f1.multiselect(
        "Class",
        CLASSES,
        default=[c for c in CLASSES if c != "normal"] + ["normal"],
        key="alert_classes",
    )
    only_unfamiliar = f2.toggle("Unfamiliar only", key="alert_unfamiliar")
    verdict = f3.selectbox("Verdict", ["Any", *VERDICT_LABELS.values()], key="alert_verdict")
    f4.button("Refresh", icon=":material/refresh:")
    keep = [
        r for r in rows
        if r["pred"] in classes and (r["unfamiliar"] or not only_unfamiliar)
        and (verdict == "Any" or VERDICT_LABELS[r["verdict"]] == verdict)
    ]  # fmt: skip
    st.caption(f"{len(keep):,} of {len(rows):,} flagged events. Select a row to see why.")

    left, right = st.columns([3, 2], gap="large")
    with left:
        table = pd.DataFrame({
            "Time": [r["ts"][11:19] for r in keep],
            "Class": [r["pred"] for r in keep],
            "Attack score": [r["attack_score"] for r in keep],
            "Unfamiliar": [bool(r["unfamiliar"]) for r in keep],
            "Source": [r["source_kind"] for r in keep],
            "Verdict": [VERDICT_LABELS[r["verdict"]] for r in keep],
        })  # fmt: skip
        event = st.dataframe(
            table, hide_index=True, on_select="rerun", selection_mode="single-row", key="alert_table", height=520,
            column_config={"Attack score": st.column_config.ProgressColumn("Attack score", min_value=0.0, max_value=1.0, format="%.2f")},
        )  # fmt: skip
        csv = store.feedback_csv()
        st.download_button(
            "Export verdicts (analyst_feedback.csv)",
            csv or "",
            "analyst_feedback.csv",
            "text/csv",
            disabled=not csv,
            icon=":material/download:",
        )
    with right:
        if not keep:
            components.empty(("Nothing matches", "Widen the filters on the left."))
            return
        picked = event.selection.rows if event is not None else []
        index = picked[0] if picked and picked[0] < len(keep) else 0
        with st.container(key="idsc-detail"):
            _detail(keep[index], index)
