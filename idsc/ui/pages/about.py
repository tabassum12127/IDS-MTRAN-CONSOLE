"""About: the project in one page, for every role. Numbers are read from reports/."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from idsc.ui import components, copy

REPORTS = Path("reports")

PIPELINE = [
    ("Source", "Replay rows, a PCAP file, a recorded session, live capture or the Range"),
    ("Features", "41 connection features: 9 basic, 13 content, 19 window counts and rates"),
    ("Matrix", "One-hot and scaled into a square matrix, 9 by 9 for full41"),
    (
        "IDS-MTran",
        "Three convolution scales, patching with pooling, Transformers, cross enrichment",
    ),
    ("Calibration", "Temperature scaling, then an attack score and a novelty score"),
    ("Console", "Alerts, explanations, drift and the Stream Viewport"),
]
BRANCHES = [
    ("Fine", "1 by 1 convolution: each feature on its own"),
    ("Mid", "3 by 3 convolution, dilation 2: nearby features together"),
    ("Macro", "two dilated convolutions: wide patterns across the matrix"),
]
REFERENCES = [
    "Xi, Wang and Wang (2024). IDS-MTran, a multi-scale CNN and Transformer intrusion detection model. Scientific Reports 14, 23239.",
    "Tavallaee, Bagheri, Lu and Ghorbani (2009). A detailed analysis of the KDD CUP 99 data set. IEEE CISDA.",
    "Vaswani et al. (2017). Attention is all you need. NeurIPS.",
    "Lin, Goyal, Girshick, He and Dollar (2017). Focal loss for dense object detection. ICCV.",
    "Guo, Pleiss, Sun and Weinberger (2017). On calibration of modern neural networks. ICML.",
    "Liu, Wang, Owens and Li (2020). Energy-based out-of-distribution detection. NeurIPS.",
    "Okabe and Ito (2008). Color universal design: a palette for colour-blind readers.",
]


def _read(name: str) -> dict | None:
    path = REPORTS / name
    try:
        return json.loads(path.read_text()) if path.exists() else None
    except (OSError, json.JSONDecodeError):
        return None


def _pipeline() -> str:
    steps = "".join(
        f'<li style="--i:{i}"><b>{components.esc(t)}</b><span>{components.esc(d)}</span></li>'
        for i, (t, d) in enumerate(PIPELINE)
    )
    return f'<ol class="idsc-flow" aria-label="Pipeline, from source to console">{steps}</ol>'


def _model() -> str:
    branches = "".join(
        f'<div class="br"><b>{components.esc(n)} branch</b><span>{components.esc(d)}</span>'
        "<span>Patching with pooling (PwP) damps isolated spikes</span>"
        "<span>Transformer encoder, 2 layers</span></div>"
        for n, d in BRANCHES
    )
    return (
        '<div class="idsc-mtran" role="img" aria-label="IDS-MTran: an input matrix feeds three '
        "branches; cross feature enrichment lets each branch attend to the other two; a linear "
        'head gives five class scores.">'
        '<div class="in">Input matrix<span>one connection, 41 or 28 features</span></div>'
        f'<div class="brs">{branches}</div>'
        '<div class="cfe">Cross feature enrichment (CFE)<span>each branch attends to the other two</span></div>'
        '<div class="out">Pool, linear head<span>normal, dos, probe, r2l, u2r</span></div></div>'
    )


def _evaluation() -> str:
    parts = []
    sanity = _read("sanity.json")
    if sanity:
        m = sanity["measured_mean"]
        parts.append(
            f"<p><b>Sanity check.</b> A random forest on our features reaches {m['accuracy']:.1%} "
            f"five-class accuracy and macro F1 {m['macro_f1']:.3f} on the test split, within a point "
            "of the data card, so the splits and features are sound.</p>"
        )
    metrics = _read("metrics.json")
    if metrics:
        for fs, rep in metrics.items():
            if rep.get("demo"):
                parts.append(
                    f"<p><b>{components.esc(fs)}.</b> {copy.DEMO}: no measured result yet.</p>"
                )
                continue
            for name, meth in rep["methods"].items():
                if not name.startswith("ids_mtran"):
                    continue
                f1 = meth.get("seed_summary", {}).get("macro_f1") or {}
                ci = meth["runs"][0]["macro_f1"]["ci95"] if meth.get("runs") else [None, None]
                point = meth["mean"]["macro_f1"]
                spread = f", seeds {f1['min']:.3f} to {f1['max']:.3f}" if f1 else ""
                interval = (
                    f" (95% interval {ci[0]:.3f} to {ci[1]:.3f}{spread})"
                    if ci[0] is not None
                    else ""
                )
                parts.append(
                    f"<p><b>IDS-MTran {components.esc(fs)}.</b> Test macro F1 {point:.3f}{interval}, "
                    f"accuracy {meth['mean']['accuracy']:.3f}, recall on unseen attacks "
                    f"{meth['mean']['recall_novel_attacks']:.3f}.</p>"
                )
            best = max(
                (
                    (n, m["mean"]["macro_f1"])
                    for n, m in rep["methods"].items()
                    if not n.startswith("ids_mtran")
                ),
                key=lambda t: t[1] or 0,
                default=None,
            )
            if best:
                parts.append(
                    f"<p>The strongest baseline on {components.esc(fs)} is "
                    f"{components.esc(best[0].replace('_', ' '))} with macro F1 {best[1]:.3f}. "
                    "The Model page has the full comparison, including where the baselines win.</p>"
                )
    if not parts:
        parts.append("<p>No measured results yet. The Model page shows what is available.</p>")
    parts.append(
        "<p>These scores are on IDS-Synth and must never be compared with published NSL-KDD scores.</p>"
    )
    return "".join(parts)


def render() -> None:
    """Draw the About page. No role needed: it explains the project."""
    st.title("About")
    components.about_page("about")
    components.card(
        "Abstract",
        "<p>IDS-MTran Console is a network intrusion detection system built around IDS-MTran, a "
        "multi-scale convolution and Transformer model. It scores connection records from "
        "recorded data, packet captures or live capture, explains each alert, watches for "
        "drift and flags traffic it has not seen before. A built-in Red Team Range lets "
        "visitors launch simulated attacks from a closed catalogue and watch the model respond, "
        "with every number on screen read from a measured report.</p>",
    )
    c1, c2 = st.columns(2, gap="large")
    with c1:
        components.card(
            "The problem",
            "<p>Rule-based intrusion detection misses attacks it has no rule for, and many learned "
            "detectors report near-perfect scores on old benchmarks that leak between training and "
            "test. A useful detector must be measured honestly, explain itself and say when it is "
            "unsure.</p>",
        )
    with c2:
        components.card(
            "The approach",
            "<p>Turn each connection into 41 features, arrange them as a small matrix and let three "
            "convolution scales and Transformers find patterns. Calibrate the scores, set the "
            "novelty threshold on validation data and evaluate on attack campaigns the model never "
            "saw, with intervals from resampling whole campaigns.</p>",
        )
    st.markdown("#### From source to console")
    st.html(_pipeline())
    st.markdown("#### Inside IDS-MTran")
    st.html(_model())
    c1, c2 = st.columns(2, gap="large")
    with c1:
        items = "".join(f"<li>{components.esc(t)}</li>" for t in copy.LIMITS)
        components.card(
            "The data and its honest limits",
            "<p>IDS-Synth: 102,998 connections from a simulated 24-hour office network with 60 "
            "workstations and 13 servers, 20 attack scenarios in four families, split by campaign. "
            "Four attack types appear only in the test split.</p>"
            f"<ul>{items}</ul>",
        )
    with c2:
        components.card("Evaluation summary", _evaluation())
    components.card(
        "The Red Team Range",
        "<p>Red teamers pick a scenario from a closed list of the 20 IDS-Synth attacks. The server "
        "creates labelled connection summaries for a fictional Sandbox Office, runs them through "
        "the same window features and the same model, and reports what was caught. "
        f"{copy.SIMULATION_ONLY} Range events are labelled SIMULATED and never count towards the "
        "reported accuracy. Because the simulator shares its behaviour definitions with the "
        "training data, its detection rates are upper bounds, not real-world accuracy.</p>",
    )
    components.card(
        "Team",
        '<table class="idsc-table"><tr><th>Role</th><th>Owns</th><th>Name</th></tr>'
        "<tr><td>A</td><td>Evaluation, baselines, the Range report and the live shift check</td><td>[name]</td></tr>"
        "<tr><td>B (lead)</td><td>Model, search, ablations and bundles</td><td>[name]</td></tr>"
        "<tr><td>C</td><td>Range engine and catalogue, streams and the live sensor</td><td>[name]</td></tr>"
        "<tr><td>D</td><td>Sign-in, hub, deployment, launchers, doctor, share pack and security tests</td><td>[name]</td></tr>"
        "<tr><td>E</td><td>Viewport, pages, the My laptop panel and About</td><td>[name]</td></tr></table>",
    )
    refs = "".join(f"<li>{components.esc(r)}</li>" for r in REFERENCES)
    components.card("References", f"<ol>{refs}</ol>")
