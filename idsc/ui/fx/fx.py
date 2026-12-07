"""The effects bridge: turn newly scored events into a payload for the Stream Viewport.

Python never animates. Once per fragment tick it reads the events this browser has not been
sent yet and hands all of them to the client module (core.js, grid.js, viewport.js,
motion.js and main.js, joined here into one ES module). The viewport counts every event and
clusters only how they are drawn. A pinned event comes back as a trigger; its probabilities
and top features go out with the next tick.
"""

from __future__ import annotations

import json
import time
import zlib
from collections import Counter
from pathlib import Path
from typing import Any

import streamlit as st

from idsc.auth.roles import ADMIN, REDTEAM, VIEWER, Actor
from idsc.core.explain import occlusion, sentence
from idsc.core.schema import CLASSES
from idsc.service.range_hub import RANGE_LANES, RangeHub, lane_of
from idsc.ui import copy

FILES = ("core.js", "grid.js", "viewport.js", "motion.js", "main.js")
LANES = 12
READ_LIMIT = 4000
LANE_WINDOW = 2000  # live lane labels describe the newest 2,000 live connections
SCOPES = {"live": "live", "range-control": "range", "console": "console"}
LIVE_NOTE = "My laptop: UNVALIDATED. Addresses are hashed on this computer; lanes group hashed destinations, labelled with their main service and connection count; What each lane carries, below, has more."
SOURCE_NAMES = {"replay": "Replay", "pcap": "PCAP", "recorded": "Recorded", "live": "My laptop"}

try:
    _js = "\n".join((Path(__file__).parent / f).read_text() for f in FILES)
    _component = st.components.v2.component("idsc_fx", js=_js, isolate_styles=False)
except Exception:  # an older or locked-down Streamlit: the CSS grid stays and the chip says limited
    _component = None


def lane(dst: str | None) -> int:
    """Return the destination bucket: the same hashed host always lands in the same lane."""
    return zlib.crc32((dst or "").encode()) % LANES


def lane_labels(rows: list[dict[str, Any]]) -> list[str]:
    """Return live lane labels such as "lane 03 · https · 42": the main service and count.

    Built from hashed destinations and port-based services, so a label never names a host.
    """
    counts: list[Counter[str]] = [Counter() for _ in range(LANES)]
    for r in rows:
        counts[lane(r["dst"])][r["service"] or "other"] += 1
    out = []
    for i, c in enumerate(counts):
        name = f"lane {i + 1:02d}"
        if c:
            top = c.most_common(1)[0][0]
            name += f" · {copy.SERVICE_NAMES.get(top, top).split(' (')[0]} · {sum(c.values()):,}"
        out.append(name)
    return out


def payload(rows: list[dict[str, Any]], scope: str, tick_s: float) -> dict[str, Any]:
    """Build the viewport payload from new rows, oldest first. Nothing is sampled.

    Each event is [seq, class, attack score, unfamiliar, alert, lane, origin index, seconds
    after the first event of this batch, novelty, time, scenario, target, event id, label].
    """
    ranged = scope in ("range", "console")
    origins: list[str] = []
    kinds: list[str] = []
    index: dict[str, int] = {}
    events = []
    t0 = None
    for r in rows:
        meta = json.loads(r["meta"]) if r.get("meta") else {}
        if ranged:
            name = meta.get("attacker", "background")
            origin = "Background" if name == "background" else name
            kind = "background" if name == "background" else "attacker"
            ln = lane_of(r["dst"])
            target = r["dst"]
            scen = "" if name == "background" else meta.get("scenario", "")
        else:
            origin = SOURCE_NAMES.get(r["source_kind"], r["source_kind"])
            kind = r["source_kind"]
            ln = lane(r["dst"])
            target = f"lane {ln + 1:02d}"
            scen = ""
        if origin not in index:
            index[origin] = len(origins)
            origins.append(origin)
            kinds.append(kind)
        ts = r["ts"] or ""
        secs = _seconds(ts)
        t0 = secs if t0 is None else t0
        events.append([
            r["seq"], r["pred"], round(r["attack_score"], 3), int(r["unfamiliar"]), int(r["alert"]),
            ln, index[origin], round(max(secs - t0, 0.0), 3), round(r.get("novelty_score") or 0.0, 3),
            ts[11:19], scen, target, r["event_id"], r.get("label") or "",
        ])  # fmt: skip
    lanes = RANGE_LANES if ranged else [f"lane {i + 1:02d}" for i in range(LANES)]
    out = {"scope": scope, "events": events, "origins": origins, "origin_kinds": kinds,
           "lanes": lanes, "tick_s": round(tick_s, 3)}  # fmt: skip
    if "live" in kinds:
        out["note"] = LIVE_NOTE
    return out


def _seconds(ts: str) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0.0


def _rows(scope: str | None, actor: Actor | None, hub: RangeHub, seq: int) -> list[dict[str, Any]]:
    if scope == "live" and actor and actor.role in (ADMIN, VIEWER):
        return st.session_state.store.since(seq, READ_LIMIT)
    if scope == "range" and actor and actor.role in (ADMIN, VIEWER):
        return hub.events_since(actor, seq, READ_LIMIT)
    if scope == "console" and actor and actor.role == REDTEAM:
        return hub.events_since(actor, seq, READ_LIMIT)
    return []


def _latest(scope: str | None, actor: Actor | None, hub: RangeHub) -> int:
    """Return the newest stored seq, so a viewport starts with what arrives next."""
    rows = []
    if scope == "live" and "store" in st.session_state:
        rows = st.session_state.store.recent(1)
    elif scope in ("range", "console"):
        rows = hub.store.recent(1)
    return rows[0]["seq"] if rows else 0


def _detail(event_id: str, actor: Actor | None, hub: RangeHub) -> dict[str, Any] | None:
    """Probabilities and the top occlusion features of one pinned event."""
    if actor is None:
        return None
    if actor.role in (ADMIN, VIEWER) and "store" in st.session_state:
        row = st.session_state.store.get(event_id)
        bundle = st.session_state.get("bundle")
    else:
        row, bundle = None, None
    if row is None:
        row = hub.event(actor, event_id)
        bundle = next((b for b in hub.bundles.values() if row and b.id == row["model"]), None)
    if row is None or bundle is None:
        return None
    ranking = occlusion(bundle, json.loads(row["features"]), top=5)
    probs = json.loads(row["probs"])
    return {
        "id": event_id,
        "probs": {c: round(probs.get(c, 0.0), 4) for c in CLASSES},
        "top": [[n, round(d, 4)] for n, d in ranking],
        "sentence": sentence(row["pred"], ranking),
    }


def mount(page: str, actor: Actor | None, hub: RangeHub) -> None:
    """Send this tick's new events to the browser. Never raises: effects are optional."""
    if _component is None:
        return
    try:
        ss = st.session_state
        scope = SCOPES.get(page)
        if scope != ss.get("vp_scope"):
            ss.vp_scope = scope
            ss.fx_seq = _latest(scope, actor, hub)
        now = time.monotonic()
        tick = now - ss.get("fx_time", now - 1.0)
        ss.fx_time = now
        rows = _rows(scope, actor, hub, ss.get("fx_seq", 0)) if scope else []
        if rows:
            ss.fx_seq = rows[-1]["seq"]
        data = payload(rows, scope, tick) if scope else {"scope": None}
        if scope == "live" and "store" in ss:
            live = ss.store.live_lanes(LANE_WINDOW)
            if live:
                data["lanes"] = lane_labels(live)
        data["page"] = page
        if ss.get("vp_detail"):
            data["detail"] = ss.pop("vp_detail")
        result = _component(data=data, key="idsc-fx-mount", on_pin_change=lambda: None)
        pin = getattr(result, "pin", None)
        if pin and pin != ss.get("vp_pinned"):
            ss.vp_pinned = pin
            ss.vp_detail = _detail(str(pin), actor, hub)
    except Exception:  # effects never break a page; the chip then says limited
        return
