"""Small HTML building blocks shared by the pages: status bar, KPIs, pulse strip, feed."""

from __future__ import annotations

import html
import json
from typing import Any

import streamlit as st

from idsc.core.bundle import Bundle, load_bundle
from idsc.ui import copy
from idsc.ui.theme import CLASS_COLOURS


@st.cache_resource(show_spinner="Loading model bundle")
def cached_bundle(path: str) -> Bundle:
    """Load a bundle once per server process; sessions share the read-only ONNX session."""
    return load_bundle(path)


def esc(value: Any) -> str:
    """Escape any value for safe use inside HTML."""
    return html.escape(str(value))


def pill(cls: str, hint: str = "") -> str:
    """Return a class label with its colour swatch; colour never appears without the name."""
    lead = f"<small>{esc(hint)}</small> " if hint else ""
    return f'<span class="idsc-pill" style="--c:{CLASS_COLOURS.get(cls, "#888")}">{lead}{esc(cls)}</span>'


def empty(title_and_text: tuple[str, str]) -> None:
    """Draw an empty state that names the next action."""
    title, text = title_and_text
    st.html(f'<div class="idsc-empty"><b>{esc(title)}</b>{esc(text)}</div>')


def banner(text: str, fx: str = "") -> None:
    """Draw a coral-edged banner for warnings that need attention; fx names it for fx.js."""
    attr = f' data-fx-id="{esc(fx)}"' if fx else ""
    st.html(f'<div class="idsc-banner" role="alert"{attr}>{esc(text)}</div>')


def _who(actor) -> str:
    if actor is None:
        return ""
    role = {"admin": "admin", "viewer": "viewer, read only", "redteam": "red team"}[actor.role]
    return f'<span class="idsc-who">{esc(actor.name)} <small>{esc(role)}</small></span>'


def status_bar(source: str, bundle: Bundle, state: str, actor=None) -> None:
    """Draw the status bar contents: source, bundle, run state and the demo tag."""
    demo = f'<span class="idsc-demo">{copy.DEMO}</span>' if bundle.demo else ""
    st.html(
        f'<div class="idsc-status" role="status"><span class="brand">IDS-MTran Console</span>{_who(actor)}'
        f"<span>Source <b>{esc(source)}</b></span>"
        f"<span>Model <b>{esc(bundle.card['name'])}</b> version <b>{esc(bundle.card['version'])}</b></span>"
        f'<span><span class="idsc-dot {esc(state)}"></span><b>{esc(state.capitalize())}</b></span>'
        f'<span class="idsc-fx-slot"><span class="fallback">{copy.FX_LIMITED}</span></span>{demo}</div>'
    )


def range_status_bar(actor, note: str) -> None:
    """Status bar for red teamers: who they are and the simulation notice."""
    st.html(
        f'<div class="idsc-status" role="status"><span class="brand">IDS-MTran Range</span>{_who(actor)}'
        f'<span class="idsc-sim">{esc(note)}</span>'
        f'<span class="idsc-fx-slot"><span class="fallback">{copy.FX_LIMITED}</span></span></div>'
    )


def public_status_bar() -> None:
    st.html(
        '<div class="idsc-status" role="status"><span class="brand">IDS-MTran Console</span>'
        "<span>Not signed in</span>"
        f'<span class="idsc-fx-slot"><span class="fallback">{copy.FX_LIMITED}</span></span></div>'
    )


def kpis(items: list[tuple[str, str, str, bool, str]]) -> None:
    """Draw the KPI strip from (label, value, unit, warn, motion) tuples.

    motion tells fx.js how the number changes: "tween" counts from the previous value, "roll"
    rolls changed digits like an odometer and "" changes in place.
    """
    cells = "".join(
        f'<div class="idsc-kpi{" warn" if warn else ""}" data-fx-id="kpi-{esc(label.lower().replace(" ", "-"))}">'
        f'<div class="label">{esc(label)}</div>'
        f'<div class="value" data-fx-kpi="{esc(label)}" data-fx-motion="{esc(motion)}">{esc(value)}'
        f"{f' <small>{esc(unit)}</small>' if unit else ''}</div></div>"
        for label, value, unit, warn, motion in items
    )
    st.html(f'<div class="idsc-kpis">{cells}</div>')


def pulse(scores: list[float], threshold: float, head: int, capacity: int = 300) -> None:
    """Draw the pulse strip: one bar per recent event, coral where it crossed the threshold.

    head is the number of events scored so far; fx.js uses it to scroll its curve in step.
    """
    # st.html strips inline SVG, so the strip is plain divs: a flex row of thin bars.
    pad = '<i style="height:0"></i>' * (capacity - len(scores))
    bars = "".join(
        f'<i class="{"hot" if s >= threshold else ""}" style="height:{max(s * 100, 2):.0f}%"></i>'
        for s in scores
    )
    above = sum(s >= threshold for s in scores)
    label = (
        f"Attack score of the last {len(scores)} events; {above} at or above the alert "
        f"threshold of {threshold:.2f}."
    )
    data = ",".join(f"{s:.2f}" for s in scores)
    st.html(
        f'<div class="idsc-pulse"><div class="strip" role="img" aria-label="{esc(label)}" '
        f'data-fx-scores="{data}" data-fx-threshold="{threshold:.4f}" data-fx-head="{head}">{pad}{bars}'
        f'<b style="bottom:{threshold * 100:.0f}%"></b></div>'
        f'<div class="cap"><span>Attack score, last {capacity} events</span>'
        f"<span>{above} of {len(scores)} above threshold {threshold:.2f}</span></div></div>"
    )


def feed(rows: list[dict[str, Any]], threshold: float) -> None:
    """Draw the newest events. fx.js eases new rows in while fewer than 10 arrive a second."""
    items = []
    for r in rows:
        labelled = r["source_kind"] == "replay" and r["label"]
        badge = esc(r["source_kind"].upper())
        if not labelled:
            badge += f'</span><span class="idsc-badge unvalidated">{copy.UNVALIDATED}'
            truth = ""
        else:
            ok = r["label"] == r["pred"]
            mark = "✓" if ok else "✗"
            truth = f'<span class="idsc-truth {"ok" if ok else "miss"}" title="True label">{mark} {esc(r["label"])}</span>'
        score = r["attack_score"]
        live = r["source_kind"] == "live"  # real traffic: a hint, never a finding
        word = copy.LIVE_UNUSUAL if live else "unfamiliar"
        tag = f'<span class="idsc-tag">{word}</span>' if r["unfamiliar"] else "<span></span>"
        hint = copy.LIVE_HINT if live else ""
        items.append(
            f'<li data-fx-row="{r["seq"]}"{" data-fx-alert" if r["alert"] else ""}>'
            f'<time>{esc(r["ts"][11:19])}</time><span class="idsc-badge">{badge}</span>{pill(r["pred"], hint)}'
            f'<span class="idsc-bar" aria-hidden="true"><i class="{"hot" if score >= threshold else ""}" style="width:{score * 100:.0f}%"></i></span>'
            f'<span class="idsc-score">{score:.2f}</span>{tag}{truth}</li>'
        )
    st.html(f'<ul class="idsc-feed" aria-label="Newest events, newest first">{"".join(items)}</ul>')


def hbars(
    rows: list[tuple[str, list[tuple[str, float, str]], str]],
    top: float,
    *,
    group: str,
    ticks: tuple[tuple[float, str], ...] = (),
    legend: tuple[tuple[str, str], ...] = (),
    attrs: str = "",
) -> None:
    """Draw horizontal bars as HTML: rows of (name, [(key, value, colour)], value text).

    Each bar is full width and scaled with a transform, so fx.js can settle it on the compositor.
    """
    marks = "".join(f'<u style="left:{t / top * 100:.2f}%" title="{esc(n)}"></u>' for t, n in ticks)
    out = []
    for name, bars, text in rows:
        b = "".join(
            f'<i style="--c:{c};transform:scaleX({min(max(v, 0) / top, 1):.4f})" '
            f'data-fx-bar="{esc(group)}:{esc(name)}:{esc(k)}"></i>'
            for k, v, c in bars
        )
        out.append(
            f'<div class="row"><span class="name" title="{esc(name)}">{esc(name)}</span>'
            f'<span class="track" aria-hidden="true">{b}{marks}</span><span class="num">{esc(text)}</span></div>'
        )
    keys = "".join(
        f'<span style="--c:{c}">{esc(n)}</span>' if c else f'<span class="note">{esc(n)}</span>'
        for n, c in legend
    )
    axis = f'<div class="axis">{keys}</div>' if keys else ""
    st.html(
        f'<div class="idsc-hbars" data-fx-group="{esc(group)}"{attrs}>{"".join(out)}{axis}</div>'
    )


def card(title: str, body_html: str) -> None:
    """Draw a bordered card with a heading and trusted HTML body."""
    st.html(f'<div class="idsc-card"><h4>{esc(title)}</h4>{body_html}</div>')


def features_of(row: dict[str, Any]) -> dict[str, Any]:
    """Return the feature dictionary stored with an event row."""
    return json.loads(row["features"])


def is_phone() -> bool:
    """Guess a phone from the browser's user agent; only used to collapse cards."""
    try:
        return "Mobi" in (st.context.headers.get("User-Agent") or "")
    except Exception:
        return False


def about_page(key: str) -> None:
    """Draw the About this page card: open on the first visit, collapsed on phones."""
    purpose, how, legend, example = copy.ABOUT[key]
    seen = st.session_state.setdefault("_about_seen", set())
    visit = st.session_state.get("_about_visit")
    if not visit or visit[0] != key:
        visit = (key, key not in seen and not is_phone())
        st.session_state._about_visit = visit
    seen.add(key)
    with st.expander("About this page", expanded=visit[1], icon=":material/info:"):
        st.html(
            f'<div class="idsc-about"><p><b>Purpose.</b> {esc(purpose)}</p>'
            f"<p><b>How to read it.</b> {esc(how)}</p><p><b>Legend.</b> {esc(legend)}</p>"
            f"<p><b>Example.</b> {esc(example)}</p></div>"
        )


def term(name: str) -> str:
    """Return the glossary help text for a technical term."""
    return copy.GLOSSARY[name]


def viewport_slot(scope: str) -> None:
    """Draw the empty slot the Stream Viewport moves into (ADR 0012)."""
    st.html(
        f'<div class="idsc-vp-slot" data-scope="{esc(scope)}">'
        '<p class="idsc-vp-fallback">The Stream Viewport needs JavaScript. The feed and tables '
        "on this page list the same events.</p></div>"
    )
