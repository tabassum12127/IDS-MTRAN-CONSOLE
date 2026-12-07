"""Model page: the bundle's card, test metrics with intervals, calibration, novelty and limits.

Every number here is read from a file under models/ or reports/.
"""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from idsc.auth.roles import ADMIN, VIEWER, require_role
from idsc.core.bundle import Bundle
from idsc.ui import access, charts, components, copy

REPORTS = Path("reports")
METRIC_NAMES = {
    "accuracy": "Accuracy",
    "macro_f1": "Macro F1",
    "far_at_95_detection": "False alarm rate at 95% detection",
    "recall_known_attacks": "Recall on known attacks",
    "recall_novel_attacks": "Recall on novel attacks",
}


def _fmt(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.3f}"


def _metrics_table(m: dict) -> str:
    rows = "".join(
        f'<tr><td>{name}</td><td class="num">{_fmt(m[k]["value"])}</td>'
        f'<td class="num">{_fmt(m[k]["ci95"][0])} to {_fmt(m[k]["ci95"][1])}</td></tr>'
        for k, name in METRIC_NAMES.items() if k in m
    )  # fmt: skip
    head = '<tr><th>Metric</th><th style="text-align:right">Value</th><th style="text-align:right">95% interval</th></tr>'
    return f'<table class="idsc-table">{head}{rows}</table>'


def _comparison(feature_set: str) -> str | None:
    path = REPORTS / "metrics.json"
    if not path.exists():
        return None
    report = json.loads(path.read_text()).get(feature_set)
    if not report:
        return None
    rows = "".join(
        f"<tr><td>{components.esc(name.replace('_', ' '))}</td>"
        + "".join(f'<td class="num">{_fmt(m["mean"].get(k))}</td>' for k in METRIC_NAMES)
        + "</tr>"
        for name, m in report["methods"].items()
    )
    head = (
        "<tr><th>Method</th>"
        + "".join(f'<th style="text-align:right">{n}</th>' for n in METRIC_NAMES.values())
        + "</tr>"
    )
    note = f"<p>Mean over runs, {report['test_records']:,} test records, generated {report['generated_at']}. {components.esc(report['note'])}</p>"
    return f'<table class="idsc-table">{head}{rows}</table>{note}'


def _on_select() -> None:
    st.session_state.bundle_name = st.session_state.model_select


def render() -> None:
    """Draw the Model page."""
    require_role(ADMIN, VIEWER)
    bundle: Bundle = st.session_state.bundle
    names = list(st.session_state.bundle_paths)
    st.title("Model")
    components.about_page("model")
    st.selectbox(
        "Bundle",
        names,
        index=names.index(bundle.path.name) if bundle.path.name in names else 0,
        key="model_select",
        on_change=_on_select,
        disabled=st.session_state.runner.running or access.read_only(),
        help="Stop the running source to switch bundles.",
    )
    if bundle.demo:
        components.banner(copy.DEMO_LIMIT)
    m, card = bundle.metrics, bundle.card

    c1, c2 = st.columns([3, 2], gap="large")
    with c1:
        st.markdown("#### Test metrics")
        st.html(_metrics_table(m))
        st.caption(
            f"Test split only, {m['records']:,} records. Intervals from resampling whole campaigns."
        )
    with c2:
        parity = card["parity"]
        components.card("Model card", (
            f'<table class="idsc-table"><tr><td>Model</td><td>{components.esc(card["model"])}</td></tr>'
            f'<tr><td>Feature set</td><td>{card["feature_set"]} ({len(bundle.preprocess["features"])} features, {bundle.preprocess["side"]}x{bundle.preprocess["side"]} matrix)</td></tr>'
            f'<tr><td>Training data</td><td>{components.esc(card["training_data"])}</td></tr>'
            f'<tr><td>Trained</td><td>{card["trained_at"]}, seed {card["seed"]}, {card["epochs_run"]} epochs</td></tr>'
            f'<tr><td>Parameters</td><td class="num">{card["parameters"]:,}</td></tr>'
            f'<tr><td>Export parity</td><td>max difference {parity["max_abs_diff"]:.1e} over {parity["records"]:,} records, classes agree on {parity["class_agreement"]:.1%}</td></tr></table>'
        ))  # fmt: skip

    c1, c2, c3 = st.columns(3, gap="large")
    with c1:
        st.markdown("#### Recall per class")
        with st.container(key="idsc-draw-recall"):
            st.altair_chart(charts.class_bars(m["recall_per_class"], "Recall"), width="stretch")
    with c2:
        st.markdown("#### Confusion matrix")
        st.altair_chart(charts.confusion(m["confusion"], bundle.classes), width="stretch")
    with c3:
        st.markdown("#### Reliability", help=components.term("calibration"))
        with st.container(key="idsc-draw-reliability"):
            st.altair_chart(charts.reliability(m["reliability"]), width="stretch")
        st.caption(
            f"Temperature {bundle.calibration['temperature']:.3f}. Points on the dashed line mean confidence matches accuracy."
        )

    c1, c2 = st.columns(2, gap="large")
    with c1:
        nov = m["novelty"]
        components.card("Novelty threshold", (
            f"<p>An event is flagged unfamiliar when its novelty score (1 minus the top class probability) "
            f"is above <b>{nov['threshold']:.3f}</b>. That flags <b>{nov['validation_known_flagged_share']:.1%}</b> "
            "of known validation records; the rule allows at most 5%.</p>"
        ))  # fmt: skip
        fid = REPORTS / "explanation_fidelity.json"
        if fid.exists():
            f = json.loads(fid.read_text())
            if f["bundle"] == bundle.id:
                verdict = "passes" if f["passed"] else "does not pass"
                components.card(
                    "Explanation fidelity",
                    f"<p>Hiding the top 3 occlusion features lowers the prediction {f['ratio']:.1f} times as much as hiding 3 random features, over {f['records']} test records. The check needs 2.0, so it {verdict}.</p>",
                )
    with c2:
        items = "".join(f"<li>{components.esc(t)}</li>" for t in copy.LIMITS)
        components.card("Honest limits", f"<ul>{items}</ul>")

    table = _comparison(card["feature_set"])
    if table:
        st.markdown("#### Against baselines")
        st.html(table)
    _live_check()
    render_extra(bundle)


def _live_check() -> None:
    """Live traffic check: shift of a real recording against training, never accuracy."""
    st.markdown("#### Live traffic check")
    path = REPORTS / "live_shift.json"
    if not path.exists():
        st.caption(
            "No real recording has been measured yet. Record one with the live sensor into "
            "sample_data/recorded_session.jsonl, then run python -m evaluation.live_shift."
        )
        return
    r = json.loads(path.read_text())
    top = sorted(r["psi_training"].items(), key=lambda kv: -kv[1])[:5]
    psi = ", ".join(f"{components.esc(k)} {v:.2f}" for k, v in top)
    services = ", ".join(f"{components.esc(k)} {v:.0%}" for k, v in r["top_services"].items())
    components.card(
        f"Recorded session, {r['events']:,} connections, scored by {components.esc(r['bundle'])}",
        f"<p><b>{components.esc(r['caveat'])}</b></p>"
        f"<p>Largest PSI against the training data: {psi}. Above 0.25 is a major change.</p>"
        f"<p>Flagged unfamiliar: {r['share_unfamiliar']:.1%}. At or above the default alert "
        f"threshold of {r['default_threshold']:.2f}: {r['share_above_default_threshold']:.1%}. "
        f"Service other: {r['share_other_service']:.1%}. Top services: {services}.</p>",
    )


def _seed_spread(feature_set: str) -> str | None:
    path = REPORTS / "metrics.json"
    if not path.exists():
        return None
    m = (
        json.loads(path.read_text())
        .get(feature_set, {})
        .get("methods", {})
        .get(f"ids_mtran_{feature_set}")
    )
    if not m or "seed_summary" not in m:
        return None
    rows = "".join(
        f'<tr><td>{name}</td><td class="num">{_fmt(s["mean"])}</td><td class="num">{_fmt(s["sd"])}</td>'
        f'<td class="num">{_fmt(s["min"])} to {_fmt(s["max"])}</td></tr>'
        for k, name in METRIC_NAMES.items() if (s := m["seed_summary"].get(k))
    )  # fmt: skip
    head = '<tr><th>Metric</th><th style="text-align:right">Mean</th><th style="text-align:right">SD</th><th style="text-align:right">Range</th></tr>'
    return (
        f'<table class="idsc-table">{head}{rows}</table><p>Over seeds {m["seeds"]}; the shipped '
        f"bundle is seed {m['shipped_seed']}, the median by validation macro F1.</p>"
    )


def _ablations() -> str | None:
    path = REPORTS / "ablations.json"
    if not path.exists():
        return None
    rows = ""
    for rep in json.loads(path.read_text()).values():
        for name, v in rep["variants"].items():
            t = v.get("test", {})
            rows += (
                f'<tr><td>{components.esc(name.replace("_", " "))}</td><td class="num">{v["parameters"]:,}</td>'
                f'<td class="num">{_fmt(v["macro_f1"])}</td><td class="num">{_fmt(t.get("macro_f1"))}</td>'
                f'<td class="num">{_fmt(t.get("recall_r2l"))}</td><td class="num">{_fmt(t.get("recall_u2r"))}</td></tr>'
            )
    head = (
        '<tr><th>Variant</th><th style="text-align:right">Parameters</th><th style="text-align:right">'
        'Validation macro F1</th><th style="text-align:right">Test macro F1</th><th style="text-align:right">'
        'Test r2l recall</th><th style="text-align:right">Test u2r recall</th></tr>'
    )
    return f'<table class="idsc-table">{head}{rows}</table><p>full41, 3 seeds each, on the search budget.</p>'


def render_extra(bundle: Bundle) -> None:
    """Sections read from reports/: seed spread, ablations and the simulator check."""
    from idsc.ui.pages.range_control import simulator_check

    spread = _seed_spread(bundle.card["feature_set"])
    if spread:
        st.markdown("#### Across training seeds")
        st.html(spread)
    abl = _ablations()
    if abl:
        st.markdown("#### Ablations", help="Each row removes one part of IDS-MTran and retrains.")
        st.html(abl)
    st.markdown("#### Simulator check", help=components.term("held-out attack"))
    simulator_check(compact=True)
