"""The Range hub: one per server process, shared by every browser session (docs/adr/0009).

It holds the red teamers who are online, their campaigns, the caps, the audit log and a
ring buffer of scored Range events. One scheduler thread ticks about ten times a second:
it advances every campaign and the office background on the simulated clock, runs the
summaries through the shared window engine, scores them in batches of 64 and stores them.
The thread never calls Streamlit; pages read the buffer with a cursor.

Every action starts by checking the caller's role (auth.require). Nothing here opens a
network connection: the Range creates labelled connection summaries inside this process.
"""

from __future__ import annotations

import heapq
import hmac
import itertools
import os
import secrets
import statistics
import threading
import time
import uuid
from collections import Counter, deque
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

import numpy as np

from idsc.auth.roles import ADMIN, REDTEAM, VIEWER, Actor, require, valid_codename
from idsc.auth.throttle import RateCap
from idsc.core.bundle import Bundle
from idsc.core.schema import Event, get_logger
from idsc.core.scoring import DEFAULT_ALERT_THRESHOLD, score
from idsc.range import catalogue, learn  # re-exported for the pages
from idsc.range.engine import BACKGROUND_NATURAL_RATE, Background, Summary, behaviour
from idsc.range.sandbox import SERVER_NAMES, TARGET_ROLES, WORKSTATIONS
from idsc.store.sqlite import Store
from idsc.streams.windows import HOST_WINDOW, TIME_WINDOW_S, Conn, WindowEngine

__all__ = ["RangeHub", "catalogue", "learn"]
log = get_logger("range")
MODES = ("closed", "invite", "open")
SENSORS = {"network": "lite28", "network_host": "full41"}
TICK_S = 0.1
BATCH = 64
RING = 20_000
IDLE_ATTACKER_S = 600
COOLDOWN_S = 5.0
WATCH_S = 15.0  # an admin page that polled within this time keeps the background running
WARM_SIM_S = 8 * 3600.0  # simulated seconds of normal traffic that fill the windows at start
SIM_EPOCH = datetime(2026, 1, 5, 10, 0, tzinfo=UTC).timestamp()  # a Monday, 10:00
PENDING_MAX = 20_000
PRIME_SIM_S = 120.0


def _ceiling(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


# Environment ceilings: the admin can lower or raise settings only within these.
CEILINGS = {
    "max_attackers": int(_ceiling("IDSC_RANGE_MAX_ATTACKERS", 50)),
    "max_campaigns": int(_ceiling("IDSC_RANGE_MAX_CAMPAIGNS", 4)),
    "global_eps": int(_ceiling("IDSC_RANGE_MAX_EPS", 400)),
    "background_eps": 30.0,
    "scale": 30.0,
}


@dataclass
class RangeConfig:
    """Settings the admin changes on Range Control."""

    mode: str = "invite"
    code: str = field(default_factory=lambda: secrets.token_hex(3).upper())
    max_attackers: int = 25
    max_campaigns: int = 2
    global_eps: int = 200
    background_eps: float = 8.0
    scale: float = 10.0
    sensor: str = "network"
    paused: bool = False


@dataclass
class Attacker:
    codename: str
    token: str
    joined: float
    last_seen: float
    last_launch: float = -1e9


@dataclass
class Campaign:
    """One running or finished launch and its live statistics."""

    id: str
    codename: str
    token: str
    request: catalogue.Request
    host: str
    started: float  # monotonic
    started_at: str  # wall clock, for the audit log
    ends: float
    behaviour: Any
    acc: float = 0.0
    sent: int = 0
    detected: int = 0
    unfamiliar: int = 0
    skipped: float = 0.0
    first_detection_s: float | None = None
    classes: Counter = field(default_factory=Counter)
    sample_event: str | None = None
    missed_event: str | None = None
    state: str = "running"
    model: str = ""
    history: deque = field(default_factory=lambda: deque(maxlen=HOST_WINDOW))

    def stats(self, now: float) -> dict[str, Any]:
        s = catalogue.CATALOGUE[self.request.scenario]
        return {
            "id": self.id,
            "codename": self.codename,
            "scenario": self.request.scenario,
            "title": s.title,
            "family": s.family,
            "unseen": s.unseen,
            "target": self.request.target,
            "host": self.host,
            "intensity": self.request.intensity,
            "duration_s": self.request.duration_s,
            "stealth": self.request.stealth,
            "started_at": self.started_at,
            "elapsed_s": round(min(now, self.ends) - self.started, 1),
            "progress": min(max((now - self.started) / self.request.duration_s, 0.0), 1.0),
            "sent": self.sent,
            "detected": self.detected,
            "evaded": self.sent - self.detected,
            "unfamiliar": self.unfamiliar,
            "skipped": int(self.skipped),
            "detected_share": self.detected / self.sent if self.sent else None,
            "first_detection_s": self.first_detection_s,
            "classes": dict(self.classes),
            "sample_event": self.sample_event,
            "missed_event": self.missed_event,
            "state": self.state,
            "model": self.model,
        }


@dataclass(order=True)
class _Pending:
    ts: float
    seq: int
    summary: Summary = field(compare=False)
    keep: bool = field(compare=False)
    session: int = field(compare=False)


# Viewport lanes for Range events: each named server, then the workstations, then outside.
RANGE_LANES = [*SERVER_NAMES, "workstations", "outside hosts"]
_LANE = {name: i for i, name in enumerate(SERVER_NAMES)} | dict.fromkeys(
    WORKSTATIONS, len(SERVER_NAMES)
)


def lane_of(dst: str) -> int:
    """Return the viewport lane of a Sandbox Office destination."""
    return _LANE.get(dst, len(RANGE_LANES) - 1)


def iso(sim_t: float) -> str:
    """Return a simulated timestamp as UTC ISO 8601 with milliseconds."""
    return (
        datetime.fromtimestamp(SIM_EPOCH + sim_t, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    )


class RangeHub:
    """The process-wide Range. Create one with st.cache_resource; close() stops its thread."""

    def __init__(
        self,
        bundles: dict[str, Bundle],
        seed: int | None = None,
        threaded: bool = True,
        warm_s: float = WARM_SIM_S,
    ) -> None:
        self.warm_s = warm_s
        self.bundles = bundles  # sensor name -> bundle
        self.threaded = threaded  # tests drive tick() themselves
        self.rng = np.random.default_rng(seed)
        self.lock = threading.RLock()
        self.config = RangeConfig()
        self.admin_configured = False
        self.attackers: dict[str, Attacker] = {}
        self.campaigns: dict[str, Campaign] = {}
        self.finished: deque[Campaign] = deque(maxlen=500)
        self.audit: deque[dict[str, Any]] = deque(maxlen=5000)
        self.signups = RateCap(limit=30, window_s=60)
        self.store = Store(":memory:", RING)
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.last_watch = -1e9
        self.rate_log: deque[tuple[float, int]] = deque(maxlen=400)
        self.busy_until = 0.0
        self.skipped_total = 0.0
        self.tick_ms: deque[float] = deque(maxlen=200)
        self._reset_world()

    # ------------------------------------------------------------ world state
    def _reset_world(self) -> None:
        self.engine = WindowEngine()
        self.background = Background(self.rng)
        self.pending: list[_Pending] = []
        self.ghosts: dict[int, list[Conn]] = {}
        self.ghost_left: dict[int, int] = {}
        self.counter = itertools.count()
        self.bg_acc = 0.0
        self.primed = False
        self.sim_t = 0.0
        self.last_tick = time.monotonic()
        # Fill the windows with normal traffic at its natural rate, so the first events see
        # host histories like the training data's. Nothing here is scored or shown.
        t = 0.0
        while t < self.warm_s:
            t += float(self.rng.exponential(self.background.mean_size / BACKGROUND_NATURAL_RATE))
            for s in self.background.session():
                heapq.heappush(self.pending, _Pending(t + s.rel_t, next(self.counter), s, True, 0))
        while self.pending and self.pending[0].ts < self.warm_s:
            p = heapq.heappop(self.pending)
            f = p.summary.features()
            self.engine.add(
                Conn(p.ts, p.summary.dst, f["service"], f["flag"], p.summary.sport, p.summary.src)
            )
        self.sim_t = self.warm_s

    # ------------------------------------------------------------ thread
    def _ensure_thread(self) -> None:
        if not self.threaded:
            return
        if self.thread is None or not self.thread.is_alive():
            self.stop_event.clear()
            self.last_tick = time.monotonic()
            self.thread = threading.Thread(target=self._loop, name="idsc-range", daemon=True)
            self.thread.start()

    def _active(self, now: float) -> bool:
        return bool(self.campaigns) or now - self.last_watch < WATCH_S

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            started = time.monotonic()
            try:
                with self.lock:
                    awake = not self.config.paused and self._active(started)
                if awake:
                    self.tick()
                else:
                    self.last_tick = time.monotonic()  # no catch-up burst after a sleep
            except Exception:  # keep the Range alive; the page shows the error count
                log.exception("range tick failed")
            self.stop_event.wait(max(TICK_S - (time.monotonic() - started), 0.01))

    def close(self) -> None:
        """Stop the scheduler thread (tests and shutdown)."""
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join(timeout=2)

    # ------------------------------------------------------------ the tick
    def tick(self, now: float | None = None) -> int:
        """Advance the simulation by the wall time since the last tick; return events stored."""
        with self.lock:
            clock = time.monotonic()
            now = clock if now is None else now
            dt = min(max(now - self.last_tick, 0.0), 0.5)
            self.last_tick = now
            cfg = self.config
            if cfg.paused or dt <= 0:
                return 0
            self._reap(now)
            sim_dt = dt / cfg.scale
            t0, t1 = self.sim_t, self.sim_t + sim_dt
            running = [c for c in self.campaigns.values() if c.state == "running"]
            asked = cfg.background_eps + sum(
                catalogue.INTENSITY_EPS[c.request.intensity] for c in running
            )
            factor = min(1.0, cfg.global_eps / asked) if asked else 1.0
            if factor < 1.0:
                self.busy_until = now + 2.0

            # Normal office sessions; each is remembered by the windows with the chance that
            # keeps the remembered stream at its natural rate (docs/adr/0011).
            bg_eps = cfg.background_eps * factor if self._active(now) else 0.0
            if bg_eps > 0:
                keep_p = min(1.0, BACKGROUND_NATURAL_RATE / (bg_eps * cfg.scale))
                if not self.primed:
                    # Start in steady state: sessions that began in the last two simulated
                    # minutes still have connections to come.
                    self.primed = True
                    sessions = PRIME_SIM_S * bg_eps * cfg.scale / self.background.mean_size
                    for _ in range(int(sessions)):
                        self._spawn(t0 - float(self.rng.random()) * PRIME_SIM_S, keep_p, t0)
                self.bg_acc += dt * bg_eps / self.background.mean_size
                while self.bg_acc >= 1.0:
                    self.bg_acc -= 1.0
                    self._spawn(t0 + float(self.rng.random()) * sim_dt, keep_p, t0)
                if len(self.pending) > PENDING_MAX:
                    self.pending = heapq.nsmallest(PENDING_MAX, self.pending)
                    heapq.heapify(self.pending)

            due: list[tuple[float, int, Summary, bool, int, Campaign | None]] = []
            while self.pending and self.pending[0].ts < t1:
                p = heapq.heappop(self.pending)
                due.append((max(p.ts, t0), p.seq, p.summary, p.keep, p.session, None))

            for c in running:
                eps = catalogue.INTENSITY_EPS[c.request.intensity]
                allowed = eps * factor
                c.skipped += (eps - allowed) * dt
                self.skipped_total += (eps - allowed) * dt
                c.acc += allowed * dt
                n = int(c.acc)
                c.acc -= n
                # A campaign shown no faster than its natural rate is remembered whole. One
                # shown faster is scored as if it had run at its natural rate all along: its
                # own recent connections, re-timed, stand in for its history (ADR 0011).
                keep = c.behaviour.natural_rate >= allowed * cfg.scale
                for i in range(n):
                    ts = t0 + (i + float(self.rng.random())) / n * sim_dt
                    due.append((ts, next(self.counter), c.behaviour.next(), keep, 0, c))
            due.sort(key=lambda d: (d[0], d[1]))

            events, owners = [], []
            wall = time.time()
            for ts, _, s, keep, sid, camp in due:
                f = s.features()
                conn = Conn(ts, s.dst, f["service"], f["flag"], s.sport, s.src)
                if keep:
                    window = self.engine.add(conn)
                elif camp is not None:
                    gap = 1.0 / camp.behaviour.natural_rate
                    past = [
                        replace(h, ts=ts - (j + 1) * gap)
                        for j, h in enumerate(reversed(camp.history))
                        if (j + 1) * gap <= TIME_WINDOW_S or h.dst == conn.dst
                    ]
                    window = self.engine.peek(conn, past[::-1])
                    camp.history.append(conn)
                else:
                    window = self.engine.peek(conn, self.ghosts.get(sid))
                    if sid in self.ghosts:
                        self.ghosts[sid].append(conn)
                        self.ghost_left[sid] -= 1
                        if self.ghost_left[sid] <= 0:
                            self.ghosts.pop(sid, None)
                            self.ghost_left.pop(sid, None)
                if camp is None:
                    meta = {"attacker": "background", "scenario": "normal_office",
                            "target": s.dst, "sim_scale": cfg.scale}  # fmt: skip
                    label, novel, source_id = "normal", False, "background"
                else:
                    scen = catalogue.CATALOGUE[camp.request.scenario]
                    meta = {"attacker": camp.codename, "scenario": scen.id,
                            "target": camp.request.target, "sim_scale": cfg.scale}  # fmt: skip
                    label, novel, source_id = scen.family, scen.unseen, camp.codename
                events.append(
                    Event(
                        source_kind="range", source_id=source_id, ts_start=iso(ts),
                        feature_set="full41", features=f | window, src=s.src, dst=s.dst,
                        src_port=s.sport, dst_port=s.dport, label=label, novel=novel,
                        meta=meta, received_at=wall,
                    )
                )  # fmt: skip
                owners.append(camp)
            self.sim_t = t1

            bundle = self.bundles.get(cfg.sensor) or next(iter(self.bundles.values()))
            for i in range(0, len(events), BATCH):
                batch = events[i : i + BATCH]
                preds = score(bundle, batch, DEFAULT_ALERT_THRESHOLD)
                self.store.add(batch, preds)
                for camp, e, p in zip(owners[i : i + BATCH], batch, preds, strict=True):
                    if camp is None:
                        continue
                    camp.sent += 1
                    camp.model = p.model
                    camp.classes[p.pred] += 1
                    caught = "alert" in p.flags
                    camp.detected += caught
                    camp.unfamiliar += "novel" in p.flags
                    if caught and camp.first_detection_s is None:
                        camp.first_detection_s = round(now - camp.started, 2)
                        camp.sample_event = e.event_id
                    if not caught and camp.missed_event is None:
                        camp.missed_event = e.event_id
            self.rate_log.append((now, len(events)))
            for c in running:
                if now >= c.ends:
                    self._finish(c, "finished")
            self.tick_ms.append((time.monotonic() - clock) * 1000)
            return len(events)

    def _spawn(self, start: float, keep_p: float, not_before: float) -> None:
        """Queue one normal session; connections before not_before are dropped."""
        keep = bool(self.rng.random() < keep_p)
        sid = next(self.counter) + 1
        conns = [s for s in self.background.session() if start + s.rel_t >= not_before]
        if not conns:
            return
        if not keep:
            self.ghosts[sid], self.ghost_left[sid] = [], len(conns)
        for s in conns:
            heapq.heappush(
                self.pending, _Pending(start + s.rel_t, next(self.counter), s, keep, sid)
            )

    def _finish(self, c: Campaign, state: str) -> None:
        c.state = state
        self.campaigns.pop(c.id, None)
        self.finished.append(c)

    def _reap(self, now: float) -> None:
        for token, a in list(self.attackers.items()):
            if now - a.last_seen > IDLE_ATTACKER_S:
                self._remove(token, "timed out")

    def _remove(self, token: str, why: str) -> None:
        a = self.attackers.pop(token, None)
        if a is None:
            return
        for c in list(self.campaigns.values()):
            if c.token == token:
                self._finish(c, "stopped")
        self._audit(a.codename, why)

    def _audit(self, who: str, action: str, **params: Any) -> None:
        self.audit.append(
            {
                "time": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
                "who": who,
                "action": action,
                **params,
            }  # fmt: skip
        )

    # ------------------------------------------------------------ red team actions
    def join(self, token: str, codename: str, code: str = "") -> Actor:
        """Admit a red teamer, or raise PermissionError or ValueError with a plain reason."""
        with self.lock:
            cfg = self.config
            if not self.admin_configured or cfg.mode == "closed":
                raise PermissionError("The Range is closed right now.")
            if cfg.paused:
                raise PermissionError("The Range is paused by the organisers.")
            if cfg.mode == "invite" and not hmac.compare_digest(
                (code or "").strip().upper().encode(), cfg.code.encode()
            ):
                raise PermissionError("That range code is not right.")
            if not valid_codename(codename):
                raise ValueError("Codenames use 3 to 16 letters, digits, _ or -.")
            now = time.monotonic()
            self._reap(now)
            taken = {a.codename.lower(): t for t, a in self.attackers.items()}
            if taken.get(codename.lower(), token) != token:
                raise ValueError("That codename is in use. Pick another.")
            if token not in self.attackers and len(self.attackers) >= cfg.max_attackers:
                raise PermissionError("The Range is full. Try again in a few minutes.")
            if not self.signups.allow(now):
                raise PermissionError("Too many people are joining at once. Try again in a minute.")
            if token in self.attackers and self.attackers[token].codename != codename:
                self._remove(token, "left")
            self.attackers.setdefault(token, Attacker(codename, token, now, now))
            self._audit(codename, "joined")
            return Actor(REDTEAM, codename, token)

    def leave(self, actor: Actor) -> None:
        require(actor, REDTEAM)
        with self.lock:
            self._remove(actor.token, "left")

    def _me(self, actor: Actor) -> Attacker:
        a = self.attackers.get(actor.token)
        if a is None or a.codename != actor.name:
            raise PermissionError("You are no longer in the Range. Join again.")
        a.last_seen = time.monotonic()
        return a

    def launch(self, actor: Actor, raw: dict[str, Any]) -> str:
        """Validate a request against the catalogue and start a campaign; return its id."""
        require(actor, REDTEAM)
        request = catalogue.validate(raw)
        with self.lock:
            if self.config.paused:
                raise PermissionError("The Range is paused by the organisers.")
            me = self._me(actor)
            now = time.monotonic()
            mine = [c for c in self.campaigns.values() if c.token == actor.token]
            if len(mine) >= self.config.max_campaigns:
                raise PermissionError(f"You can run {self.config.max_campaigns} campaigns at once.")
            wait = me.last_launch + COOLDOWN_S - now
            if wait > 0:
                raise PermissionError(f"Cooling down. Launch again in {wait:.0f} s.")
            hosts = TARGET_ROLES[request.target]
            host = hosts[int(self.rng.integers(len(hosts)))]
            cid = uuid.uuid4().hex[:10]
            camp = Campaign(
                cid, actor.name, actor.token, request, host, now,
                datetime.now(UTC).strftime("%H:%M:%S"), now + request.duration_s,
                behaviour(request.scenario, np.random.default_rng(self.rng.integers(2**32)),
                          host, request.stealth),
            )  # fmt: skip
            self.campaigns[cid] = camp
            me.last_launch = now
            self._audit(actor.name, "launched", **request.as_dict())
            self._ensure_thread()
            return cid

    def stop_campaign(self, actor: Actor, cid: str) -> None:
        require(actor, REDTEAM, ADMIN)
        with self.lock:
            c = self.campaigns.get(cid)
            if c is None:
                return
            if actor.role == REDTEAM and c.token != actor.token:
                raise PermissionError("You can stop only your own campaigns.")
            self._finish(c, "stopped")
            self._audit(actor.name, "stopped", scenario=c.request.scenario)

    def my_campaigns(self, actor: Actor) -> list[dict[str, Any]]:
        """Return this red teamer's running and recent campaigns, newest first."""
        require(actor, REDTEAM)
        with self.lock:
            self._me(actor)
            now = time.monotonic()
            rows = [c for c in self.campaigns.values() if c.token == actor.token]
            rows += [c for c in self.finished if c.token == actor.token][-10:]
            return [c.stats(now) for c in sorted(rows, key=lambda c: -c.started)]

    # ------------------------------------------------------------ reading
    def events_since(
        self, actor: Actor, seq: int, limit: int = 600, attacker: str | None = None
    ) -> list[dict[str, Any]]:
        """Return new Range events. A red teamer only ever receives their own."""
        require(actor, REDTEAM, ADMIN, VIEWER)
        if actor.role == REDTEAM:
            with self.lock:
                self._me(actor)
            attacker = actor.name
        else:
            self.watch(actor)
        return self.store.since(seq, limit, attacker)

    def event(self, actor: Actor, event_id: str) -> dict[str, Any] | None:
        """Return one stored event; red teamers only their own."""
        require(actor, REDTEAM, ADMIN, VIEWER)
        row = self.store.get(event_id)
        if row and actor.role == REDTEAM and row["source_id"] != actor.name:
            return None
        return row

    def watch(self, actor: Actor) -> None:
        """Keep the background running while an admin page is open."""
        require(actor, ADMIN, VIEWER)
        with self.lock:
            self.last_watch = time.monotonic()
            self._ensure_thread()

    def status(self, actor: Actor) -> dict[str, Any]:
        """Return the Range status. The range code is shown to admins only."""
        require(actor, REDTEAM, ADMIN, VIEWER)
        with self.lock:
            now = time.monotonic()
            cfg = self.config
            cutoff = now - 5.0
            eps = sum(n for t, n in self.rate_log if t >= cutoff) / 5.0
            running = list(self.campaigns.values())
            asked = cfg.background_eps + sum(
                catalogue.INTENSITY_EPS[c.request.intensity] for c in running
            )
            lat = self.store.latencies(1000)
            out = {
                "open": self.admin_configured and cfg.mode != "closed" and not cfg.paused,
                "mode": cfg.mode,
                "paused": cfg.paused,
                "attackers": len(self.attackers),
                "max_attackers": cfg.max_attackers,
                "campaigns": len(running),
                "eps": eps,
                "capacity": min(asked / cfg.global_eps, 1.0) if cfg.global_eps else 1.0,
                "busy": now < self.busy_until,
                "skipped": int(self.skipped_total),
                "p95_latency_s": float(np.percentile(lat, 95)) if lat else None,
                "tick_ms": statistics.median(self.tick_ms) if self.tick_ms else None,
                "sensor": cfg.sensor,
                "model": (self.bundles.get(cfg.sensor) or next(iter(self.bundles.values()))).id,
                "scale": cfg.scale,
                "background_eps": cfg.background_eps,
                "global_eps": cfg.global_eps,
                "max_campaigns": cfg.max_campaigns,
                "stored": self.store.count(),
            }
            if actor.role == ADMIN:
                out["code"] = cfg.code
            return out

    # ------------------------------------------------------------ admin actions
    def set_config(self, actor: Actor, **changes: Any) -> None:
        """Change settings within the environment ceilings; raise ValueError otherwise."""
        require(actor, ADMIN)
        with self.lock:
            cfg = self.config
            for key, value in changes.items():
                if key == "mode":
                    if value not in MODES:
                        raise ValueError("Mode must be closed, invite or open.")
                elif key == "sensor":
                    if value not in SENSORS:
                        raise ValueError("Sensor must be network or network_host.")
                elif key in CEILINGS:
                    low = 0 if key == "background_eps" else 1
                    if isinstance(value, bool) or not low <= float(value) <= CEILINGS[key]:
                        raise ValueError(f"{key} must be between {low} and {CEILINGS[key]}.")
                    value = type(getattr(cfg, key))(value)
                else:
                    raise ValueError(f"Unknown setting {key}.")
                if getattr(cfg, key) != value:
                    setattr(cfg, key, value)
                    self._audit(f"admin:{actor.name}", "set", setting=key, value=str(value))

    def rotate_code(self, actor: Actor) -> str:
        require(actor, ADMIN)
        with self.lock:
            self.config.code = secrets.token_hex(3).upper()
            self._audit(f"admin:{actor.name}", "rotated the range code")
            return self.config.code

    def pause(self, actor: Actor, paused: bool = True) -> None:
        """The kill switch: stop every campaign and the background at once."""
        require(actor, ADMIN)
        with self.lock:
            self.config.paused = paused
            if paused:
                for c in list(self.campaigns.values()):
                    self._finish(c, "stopped")
                self.pending.clear()
                self.primed = False
                self.ghosts.clear()
                self.ghost_left.clear()
            self._audit(f"admin:{actor.name}", "paused" if paused else "resumed")

    def kick(self, actor: Actor, codename: str) -> None:
        require(actor, ADMIN)
        with self.lock:
            for token, a in list(self.attackers.items()):
                if a.codename == codename:
                    self._remove(token, f"removed by admin:{actor.name}")

    def clear(self, actor: Actor) -> None:
        """Delete stored Range events and finished reports; settings stay."""
        require(actor, ADMIN)
        with self.lock:
            self.store.clear()
            self.finished.clear()
            self.skipped_total = 0.0
            self._audit(f"admin:{actor.name}", "cleared data")

    def attacker_table(self, actor: Actor) -> list[dict[str, Any]]:
        """Return one row per campaign, running first, for Range Control."""
        require(actor, ADMIN, VIEWER)
        with self.lock:
            now = time.monotonic()
            rows = [c.stats(now) for c in self.campaigns.values()]
            rows += [c.stats(now) for c in list(self.finished)[-50:]][::-1]
            online = {a.codename for a in self.attackers.values()}
            idle = [
                n
                for n in online
                if n not in {r["codename"] for r in rows if r["state"] == "running"}
            ]
            return rows + [{"codename": n, "state": "online, idle"} for n in sorted(idle)]

    def audit_rows(self, actor: Actor) -> list[dict[str, Any]]:
        require(actor, ADMIN, VIEWER)
        with self.lock:
            return list(self.audit)
