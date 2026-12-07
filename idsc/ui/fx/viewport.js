// The Stream Viewport: a framed box where every scored event travels from its origin, along
// a lane for its destination, through the scoring band, into one of six outcome bins.
// The DOM and all state live here. Python renders an empty slot (.idsc-vp-slot); adopt()
// moves the root element into the newest slot, so state survives every rerun (ADR 0012).
//
// Whole-stream guarantee: every event is counted. Up to 60 events a second each get a
// particle; above that, events of one tick that share a lane, bin and origin merge into one
// cluster particle labelled with its count. Particles are pure functions of time, which is
// what makes Pause, the 10-second rewind and speed changes cheap.

function installViewport(core, grid) {
  const { doc, rgba, offscreen, easeOut, pointer, mqFine } = core;
  const BINS = ["normal", "dos", "probe", "r2l", "u2r", "unfamiliar"];
  const BIN_NAMES = ["Normal", "DoS", "Probe", "R2L", "U2R", "Unfamiliar"];
  const SINGLE_LIMIT = 60; // events a second drawn one by one
  const TRAVEL = 4200; // ms from origin to outcome at 1x
  const DELAY = 800; // display delay, so a tick's events spread into a continuous stream
  const KEEP = 10000; // rewind buffer
  const SPARK = 60; // seconds in each sparkline
  const F_UNF = 1, F_ALERT = 2;

  const root = doc.createElement("section");
  root.className = "idsc-vp";
  root.setAttribute("aria-label", "Stream Viewport");
  root.innerHTML = `
    <div class="vp-bar">
      <b class="vp-title">Stream</b><span class="vp-badge" hidden>UNVALIDATED</span><span class="vp-state" aria-live="polite"></span>
      <span class="vp-tools">
        <button type="button" class="vp-btn" data-act="pause" aria-pressed="false">Pause</button>
        <span class="vp-speed" role="group" aria-label="Speed">
          <button type="button" class="vp-btn" data-speed="0.5">0.5x</button><button type="button" class="vp-btn on" data-speed="1">1x</button><button type="button" class="vp-btn" data-speed="2">2x</button>
        </span>
        <button type="button" class="vp-btn" data-act="table" aria-pressed="false">Table</button>
        <button type="button" class="vp-btn" data-act="full">Fullscreen</button>
      </span>
    </div>
    <div class="vp-rewind" hidden>
      <label>Rewind <input type="range" min="-10" max="0" step="0.1" value="0" aria-label="Seconds before the pause"></label>
      <span class="vp-rewind-t">0.0 s</span>
    </div>
    <div class="vp-chips" aria-label="Filters"></div>
    <div class="vp-body">
      <div class="vp-stage">
        <canvas aria-hidden="true"></canvas>
        <div class="vp-origins" aria-label="Origins"></div>
        <div class="vp-lanes" aria-hidden="true"></div>
        <div class="vp-bandlabel" aria-hidden="true">scoring</div>
        <ol class="vp-bins" aria-label="Outcomes"></ol>
        <div class="vp-axis" aria-hidden="true"></div>
        <div class="vp-tip" role="tooltip" hidden></div>
        <div class="vp-empty">Waiting for events. Start a source or launch a scenario.</div>
      </div>
      <details class="vp-legend" open><summary>Legend</summary><div class="vp-legend-body"></div><p class="vp-l-note" hidden></p></details>
    </div>
    <div class="vp-card" hidden></div>
    <div class="vp-table" hidden><table><caption>The same events as the viewport, newest first</caption>
      <thead><tr><th>Time</th><th>Origin</th><th>Scenario</th><th>Target</th><th>Class</th><th>Score</th><th>Novelty</th><th>Flags</th></tr></thead><tbody></tbody></table></div>`;
  const $ = (s) => root.querySelector(s);
  const stage = $(".vp-stage"), cv = $(".vp-stage canvas"), ctx = cv.getContext("2d");
  const originsEl = $(".vp-origins"), lanesEl = $(".vp-lanes"), binsEl = $(".vp-bins");
  const tip = $(".vp-tip"), card = $(".vp-card"), chipsEl = $(".vp-chips"), stateEl = $(".vp-state");
  const tableBox = $(".vp-table"), tbody = $(".vp-table tbody"), axis = $(".vp-axis");
  const rewind = $(".vp-rewind"), rewindInput = $(".vp-rewind input"), rewindT = $(".vp-rewind-t");
  const legendBody = $(".vp-legend-body"), legend = $(".vp-legend"), empty = $(".vp-empty");
  const bandLabel = $(".vp-bandlabel");
  const badge = $(".vp-badge"), note = $(".vp-l-note");

  // ---------- State ----------
  let scope = null, component = null, raf = 0, last = 0, W = 0, H = 0, dpr = 1, portrait = false;
  let paused = false, pausedAt = 0, scrub = 0, speed = 1, tableOn = false, lastSeq = -1;
  let quality = 0, slow = 0, fast = 0, pinned = null, pendingPin = null;
  const parts = []; // particles, oldest first
  const recent = []; // the last 200 events, for the table
  const counts = new Float64Array(6), shown = new Float64Array(6), vel = new Float64Array(6);
  const spark = BINS.map(() => new Float32Array(SPARK));
  let sparkSec = Math.floor(Date.now() / 1000), total = 0;
  let lanes = [], laneHeat = new Float32Array(0), laneHot = new Float32Array(0);
  const origins = new Map(); // name -> {el, lastSeen, index}
  const hidden = { origin: new Set(), bin: new Set() };
  const frameMs = new Float32Array(30); let fi = 0;
  const stats = { particles: 0, clusters: 0, ms: 0, counted: 0, quality: 0, spawned: 0 };

  // ---------- Bins and legend ----------
  BINS.forEach((b, i) => {
    const li = doc.createElement("li");
    li.className = `vp-bin bin-${b}`;
    li.innerHTML = `<span class="sw"></span><b>${BIN_NAMES[i]}</b><span class="n">0</span>` +
      `<span class="share"><i></i></span><canvas class="spark" width="60" height="14" aria-hidden="true"></canvas>`;
    binsEl.append(li);
  });
  const binEls = [...binsEl.children];
  legendBody.innerHTML = `
    <p class="vp-l-lead">Each particle is a scored event.</p>
    <ul>
      <li><i class="lg dot normal"></i>Normal: small teal dot</li>
      <li><i class="lg dot attack" style="--c:var(--idsc-c-dos)"></i>Attack: dot with a ring, coloured by class (DoS, Probe, R2L, U2R)</li>
      <li><i class="lg halo"></i>Unfamiliar: a halo; the model was unsure</li>
      <li><i class="lg cluster"></i>Cluster: a large dot labelled x37 when more than ${SINGLE_LIMIT} events a second arrive</li>
      <li><i class="lg band"></i>Scoring band: grey before it, class colour after</li>
    </ul>
    <p>Lanes: destination host. Time on screen: about ${TRAVEL / 1000} s from origin to outcome at 1x. Outcome counters count every event, including clusters and filtered ones.</p>`;

  // ---------- Geometry ----------
  const geo = { ox: 0, l0: 0, l1: 0, band: 0, bx: 0, top: 0, bottom: 0, laneY: [], originY: new Map(), binY: [] };
  function layout() {
    const r = stage.getBoundingClientRect();
    if (!r.width || !r.height) return;
    dpr = Math.min(G.devicePixelRatio || 1, 2);
    W = r.width; H = r.height;
    portrait = W < 600;
    root.dataset.orient = portrait ? "portrait" : "landscape";
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    cv.style.width = `${W}px`; cv.style.height = `${H}px`;
    // Along the flow: origins, lanes, outcomes. Across the flow: one slot per lane.
    const L = portrait ? H : W, A = portrait ? W : H;
    const ob = portrait ? originsEl.offsetHeight + 8 : originsEl.offsetWidth + 10;
    const bb = portrait ? binsEl.offsetHeight + 8 : binsEl.offsetWidth + 10;
    geo.ox = ob; geo.l0 = ob + L * 0.04; geo.bx = L - bb; geo.l1 = geo.bx - L * 0.05;
    geo.band = geo.l0 + (geo.l1 - geo.l0) * 0.3;
    geo.top = 22; geo.bottom = A - 22;
    const n = Math.max(lanes.length, 1);
    geo.laneY = lanes.map((_, i) => geo.top + ((i + 0.5) / n) * (geo.bottom - geo.top));
    const sr = stage.getBoundingClientRect();
    geo.originY = new Map();
    for (const [name, o] of origins) {
      const c = o.el.getBoundingClientRect();
      geo.originY.set(name, portrait ? c.left + c.width / 2 - sr.left : c.top + c.height / 2 - sr.top);
    }
    geo.binY = binEls.map((b) => {
      const c = b.getBoundingClientRect();
      return portrait ? c.left + c.width / 2 - sr.left : c.top + c.height / 2 - sr.top;
    });
    // Lane labels sit at the lane start.
    const room = Math.max(geo.band - geo.l0 - 10, 24);
    const pitch = (geo.bottom - geo.top) / Math.max(lanes.length, 1);
    [...lanesEl.children].forEach((el, i) => {
      const y = geo.laneY[i];
      el.style.maxWidth = `${(portrait ? room : Math.max(geo.band - geo.l0 - 8, 40)).toFixed(0)}px`;
      el.style.display = !portrait && pitch < 12 ? "none" : "";
      el.style.transform = portrait ? `translate(${(y - 6).toFixed(0)}px, ${geo.l0.toFixed(0)}px) rotate(90deg)` : `translate(${geo.l0.toFixed(0)}px, ${(y - 14).toFixed(0)}px)`;
    });
    bandLabel.style.transform = portrait ? `translate(4px, ${(geo.band - 16).toFixed(0)}px)` : `translate(${(geo.band - 22).toFixed(0)}px, 2px)`;
    axis.textContent = portrait ? "Columns: destination host. Flow: top to bottom." : "Rows: destination host. Flow: left to right.";
  }
  const ro = "ResizeObserver" in G ? new ResizeObserver(() => { layout(); schedule(); }) : null;
  if (ro) ro.observe(stage);

  // Position along the path at progress s, for one particle. Returns [x, y] in stage pixels.
  function pos(p, s) {
    const oy = geo.originY.get(p.origin) ?? geo.top, ly = geo.laneY[p.lane] ?? geo.top, by = geo.binY[p.bin] ?? geo.top;
    let a, b; // along, across
    if (s < 0.12) { const u = s / 0.12, e = 1 - (1 - u) * (1 - u); a = geo.ox + (geo.l0 - geo.ox) * u; b = oy + (ly - oy) * e; }
    else if (s < 0.86) { const u = (s - 0.12) / 0.74; a = geo.l0 + (geo.l1 - geo.l0) * u; b = ly; }
    else { const u = easeOut((s - 0.86) / 0.14); a = geo.l1 + (geo.bx - geo.l1) * u; b = ly + (by - ly) * u * u; }
    b += p.jit;
    return portrait ? [b, a] : [a, b];
  }

  // ---------- Sprites ----------
  const sprites = {};
  function makeSprites() {
    const t = core.theme, S = 48;
    const dot = (colour, core_, ring, glowA) => {
      const c = offscreen(S, S), x = c.getContext("2d"), r = S / 2;
      if (glowA) {
        const g = x.createRadialGradient(r, r, 0, r, r, r);
        g.addColorStop(0, rgba(colour, glowA)); g.addColorStop(1, rgba(colour, 0));
        x.fillStyle = g; x.fillRect(0, 0, S, S);
      }
      x.fillStyle = rgba(colour, 1); x.beginPath(); x.arc(r, r, r * core_, 0, Math.PI * 2); x.fill();
      if (ring) { x.strokeStyle = rgba(colour, 0.9); x.lineWidth = S / 22; x.beginPath(); x.arc(r, r, r * ring, 0, Math.PI * 2); x.stroke(); }
      return c;
    };
    sprites.neutral = dot(t.muted, 0.18, 0, 0);
    sprites.glow = {};
    for (const k of CLASSES) {
      sprites[k] = dot(t.c[k], k === "normal" ? 0.18 : 0.16, k === "normal" ? 0 : 0.42, 0);
      sprites.glow[k] = dot(t.c[k], 0, 0, t.dark ? 0.5 : 0.3);
    }
    const h = offscreen(S, S), hx = h.getContext("2d");
    hx.strokeStyle = rgba(t.hl, 0.95); hx.lineWidth = S / 18; hx.setLineDash([S / 10, S / 14]);
    hx.beginPath(); hx.arc(S / 2, S / 2, S * 0.42, 0, Math.PI * 2); hx.stroke();
    sprites.halo = h;
  }

  // ---------- Data in ----------
  function setLanes(names) {
    if (names.join("|") === lanes.join("|")) return;
    if (names.length === lanes.length) {
      // Same lanes, new labels (live counts): keep the geometry and the lane heat.
      lanes = names.slice();
      [...lanesEl.children].forEach((el, i) => { el.textContent = names[i]; });
      return;
    }
    lanes = names.slice();
    laneHeat = new Float32Array(lanes.length); laneHot = new Float32Array(lanes.length);
    lanesEl.replaceChildren(...lanes.map((n) => { const s = doc.createElement("span"); s.textContent = n; return s; }));
    layout();
  }

  function originChip(name, kind) {
    let o = origins.get(name);
    const now = performance.now();
    if (!o) {
      const el = doc.createElement("button");
      el.type = "button";
      el.className = `vp-origin kind-${kind}`;
      el.textContent = name;
      el.title = `Origin: ${name}. Press to hide or show its events.`;
      el.addEventListener("click", () => toggle("origin", name, el));
      originsEl.append(el);
      o = { el, lastSeen: now, born: now };
      origins.set(name, o);
      if (!core.mqReduce.matches && core.mode !== "off") {
        // A launch: one pulse ring from the new chip, so the eye finds where the stream starts.
        el.animate([{ opacity: 0.9, transform: "scale(0.96)" }, { opacity: 0, transform: "scale(1.25)" }],
          { duration: 600, easing: "cubic-bezier(0.23, 1, 0.32, 1)", pseudoElement: "::after" });
      }
      layout();
    }
    o.lastSeen = now;
    o.el.classList.remove("idle");
    return o;
  }

  function toggle(kind, key, el) {
    const set = hidden[kind];
    if (set.has(key)) set.delete(key); else set.add(key);
    el.setAttribute("aria-pressed", set.has(key) ? "true" : "false");
    el.classList.toggle("off", set.has(key));
    renderTable();
  }

  function push(d) {
    const ev = d.events || [];
    const now = performance.now();
    const tick = Math.max(d.tick_s || 1, 0.25);
    if (d.origins) d.origins.forEach((n, i) => originChip(n, (d.origin_kinds || [])[i] || "source"));
    const fresh = [];
    for (const e of ev) {
      // [seq, class, score, unfamiliar, alert, lane, origin, t, novelty, time, scenario, target, id, label]
      if (e[0] <= lastSeq) continue;
      lastSeq = e[0];
      fresh.push(e);
    }
    if (!fresh.length) return;
    empty.hidden = true;
    const tMax = fresh[fresh.length - 1][7] || 0;
    const rate = fresh.length / tick;
    const groups = new Map();
    for (let i = 0; i < fresh.length; i++) {
      const e = fresh[i];
      const c = Math.max(0, CLASSES.indexOf(e[1]));
      const bin = e[3] ? 5 : c;
      counts[bin] += 1; total += 1; stats.counted += 1;
      const sec = Math.floor(Date.now() / 1000);
      rollSpark(sec);
      spark[bin][SPARK - 1] += 1;
      const origin = (d.origins || [])[e[6]] ?? "source";
      const item = { seq: e[0], cls: c, bin, score: e[2], nov: e[8], unf: !!e[3], alert: !!e[4], lane: Math.min(e[5], Math.max(lanes.length - 1, 0)),
        origin, time: e[9], scen: e[10], dst: e[11], id: e[12], label: e[13] };
      recent.unshift(item);
      const at = now + DELAY + (tMax > 0 ? e[7] / tMax : i / fresh.length) * tick * 1000;
      if (rate <= SINGLE_LIMIT) spawn(item, at, 1);
      else {
        const key = `${item.lane}|${bin}|${origin}`;
        const g = groups.get(key);
        if (g) { g.n += 1; if (item.alert) g.item.alert = true; } else groups.set(key, { item, at, n: 1 });
      }
    }
    for (const g of groups.values()) spawn(g.item, g.at, g.n);
    if (recent.length > 200) recent.length = 200;
    if (tableOn) renderTable();
    schedule();
  }

  function spawn(item, at, n) {
    parts.push({ ...item, born: at, n, depth: (Math.random() * 3) | 0, jit: (Math.random() - 0.5) * 8, crossed: false, landed: false });
    stats.spawned += n;
    if (n > 1) stats.clusters += 1;
  }

  function rollSpark(sec) {
    if (sec <= sparkSec) return;
    const k = Math.min(sec - sparkSec, SPARK);
    for (const s of spark) { s.copyWithin(0, k); s.fill(0, SPARK - k); }
    sparkSec = sec;
    drawSparks();
  }

  function drawSparks() {
    const t = core.theme;
    binEls.forEach((b, i) => {
      const c = b.querySelector(".spark"), x = c.getContext("2d"), s = spark[i];
      let m = 1; for (const v of s) if (v > m) m = v;
      x.clearRect(0, 0, c.width, c.height);
      x.strokeStyle = i === 5 ? t.hl : i === 0 ? t.teal : t.c[CLASSES[i]];
      x.lineWidth = 1; x.beginPath();
      for (let j = 0; j < SPARK; j++) { const y = c.height - 1 - (s[j] / m) * (c.height - 2); if (j) x.lineTo(j, y); else x.moveTo(j, y); }
      x.stroke();
    });
  }

  // ---------- Frame ----------
  function displayNow(now) { return paused ? pausedAt + scrub * 1000 : now; }

  function frame(now) {
    raf = 0;
    const t0 = performance.now();
    const dt = Math.min((now - (last || now)) / 1000, 0.05);
    last = now;
    const T = displayNow(now);
    const travel = TRAVEL / speed;
    const t = core.theme, full = core.mode === "full";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    // Lanes and the band: faint guides; a lane heats while a burst runs along it.
    const k = 1 - Math.exp(-dt / 1.2);
    for (let i = 0; i < lanes.length; i++) {
      laneHeat[i] += (0 - laneHeat[i]) * (paused ? 0 : k);
      laneHot[i] += (0 - laneHot[i]) * (paused ? 0 : k);
      const y = geo.laneY[i], heat = Math.min(laneHeat[i] / 8, 1);
      ctx.globalAlpha = 0.12 + 0.5 * heat;
      ctx.fillStyle = laneHot[i] > laneHeat[i] * 0.3 ? t.coral : t.teal;
      const th = 1 + 3 * heat;
      if (portrait) ctx.fillRect(y - th / 2, geo.l0, th, geo.l1 - geo.l0); else ctx.fillRect(geo.l0, y - th / 2, geo.l1 - geo.l0, th);
    }
    ctx.globalAlpha = 0.22;
    ctx.fillStyle = t.hl;
    if (portrait) ctx.fillRect(geo.top - 10, geo.band - 1, geo.bottom - geo.top + 20, 2); else ctx.fillRect(geo.band - 1, geo.top - 10, 2, geo.bottom - geo.top + 20);
    ctx.globalAlpha = 0.06;
    if (portrait) ctx.fillRect(0, geo.band - 14, W, 28); else ctx.fillRect(geo.band - 14, 0, 28, H);

    // Parallax for the three depths, fine pointers and Full mode only.
    const sr = stage.getBoundingClientRect();
    const fine = full && pointer.on && mqFine.matches && quality < 2;
    const px = fine ? Math.max(-1, Math.min(1, (pointer.x - sr.left) / W * 2 - 1)) : 0;
    const py = fine ? Math.max(-1, Math.min(1, (pointer.y - sr.top) / H * 2 - 1)) : 0;

    const lighter = t.dark ? "lighter" : "source-over";
    let n = 0;
    for (let i = 0; i < parts.length; i++) {
      const p = parts[i];
      const s = (T - p.born) / travel;
      if (s < 0) continue;
      if (s >= 1) {
        if (!p.landed && !paused) { p.landed = true; land(p); }
        continue;
      }
      if (hidden.origin.has(p.origin) || hidden.bin.has(p.bin)) continue;
      const [x0, y0] = pos(p, s);
      const along = portrait ? y0 : x0;
      const tint = Math.max(0, Math.min(1, (along - geo.band) / 30));
      if (tint > 0 && !p.crossed && !paused) { p.crossed = true; crossed(p, x0, y0, sr); }
      const off = (p.depth - 1) * 3;
      const x = x0 - px * off, y = y0 - py * off;
      const size = (p.cls ? 22 : 13) * (0.85 + p.depth * 0.15) * (p.n > 1 ? Math.min(1 + Math.sqrt(p.n) * 0.35, 3.2) : 1);
      const fade = Math.min(1, s / 0.04) * (s > 0.9 ? (1 - s) / 0.1 * 0.6 + 0.4 : 1);
      const alpha = (0.55 + p.depth * 0.2) * fade;
      // Velocity trail: two short ghosts behind the particle.
      if (full && quality === 0) {
        for (const [ds, a] of [[0.014, 0.28], [0.028, 0.12]]) {
          if (s - ds <= 0) continue;
          const [gx, gy] = pos(p, s - ds);
          ctx.globalAlpha = alpha * a;
          ctx.drawImage(tint > 0.5 ? sprites[CLASSES[p.cls]] : sprites.neutral, gx - size / 2, gy - size / 2, size, size);
        }
      }
      // Glow (at most one extra layer), then the core: grey before the band, class colour after.
      if (full && quality < 2 && tint > 0 && (p.cls || p.n > 1)) {
        ctx.globalCompositeOperation = lighter;
        ctx.globalAlpha = alpha * tint * 0.9;
        ctx.drawImage(sprites.glow[CLASSES[p.cls]], x - size, y - size, size * 2, size * 2);
        ctx.globalCompositeOperation = "source-over";
      }
      if (tint < 1) { ctx.globalAlpha = alpha * (1 - tint); ctx.drawImage(sprites.neutral, x - size / 2, y - size / 2, size, size); }
      if (tint > 0) { ctx.globalAlpha = alpha * tint; ctx.drawImage(sprites[CLASSES[p.cls]], x - size / 2, y - size / 2, size, size); }
      if (p.unf && tint > 0) {
        const b = Math.min(1, (along - geo.band) / ((geo.l1 - geo.band) * 0.6));
        const hs = size * (1.15 + 0.5 * easeOut(b));
        ctx.globalAlpha = alpha * (0.35 + 0.5 * Math.sin(Math.PI * Math.min(b, 1)));
        ctx.drawImage(sprites.halo, x - hs / 2, y - hs / 2, hs, hs);
      }
      if (p.n > 1) {
        ctx.globalAlpha = Math.min(1, alpha + 0.2);
        ctx.fillStyle = t.ink;
        ctx.font = "600 11px ui-monospace, SF Mono, Menlo, monospace";
        ctx.fillText(`x${p.n}`, x + size * 0.45, y - size * 0.35);
      }
      n++;
    }
    ctx.globalAlpha = 1;
    // Forget particles older than the rewind buffer.
    const cutoff = (paused ? pausedAt : now) - KEEP - travel;
    let drop = 0;
    while (drop < parts.length && parts[drop].born < cutoff) drop++;
    if (drop) parts.splice(0, drop);

    settleCounters(dt);
    for (const [, o] of origins) {
      if (now - o.lastSeen > 8000 && !o.el.classList.contains("idle")) o.el.classList.add("idle");
    }

    const work = performance.now() - t0;
    frameMs[fi] = work; fi = (fi + 1) % 30;
    if (fi === 0) {
      let a = 0; for (const v of frameMs) a += v; a /= 30;
      stats.ms = a;
      if (a > 3) { slow++; fast = 0; } else if (a < 1.5) { fast++; slow = 0; }
      if (slow >= 2 && quality < 2) { quality++; slow = 0; }
      if (fast >= 10 && quality > 0) { quality--; fast = 0; }
      stats.quality = quality;
    }
    stats.particles = n;
    schedule();
  }

  function crossed(p, x, y, sr) {
    const w = p.cls ? p.n : p.n * 0.15;
    laneHeat[p.lane] += w;
    if (p.cls) laneHot[p.lane] += w;
    if (p.alert && pageHasAlertsTile()) fly(p, sr.left + x, sr.top + y);
  }

  let lastBurst = new Float64Array(6), lastGlow = 0;
  function land(p) {
    const now = performance.now();
    const el = binEls[p.bin];
    if (core.mode === "full" && !core.mqReduce.matches && now - lastBurst[p.bin] > 600) {
      lastBurst[p.bin] = now;
      el.animate([{ transform: "scale(1)" }, { transform: "scale(1.02)", offset: 0.3 }, { transform: "scale(1)" }],
        { duration: 200, easing: "cubic-bezier(0.23, 1, 0.32, 1)" });
    }
    if (p.alert && now - lastGlow > 1000) { lastGlow = now; grid.glow(root.getBoundingClientRect()); }
  }

  // Alerts fly to the Alerts tile on the Live page: one small dot on an ease-out arc.
  let lastFlight = 0, flying = 0;
  const pageHasAlertsTile = () => !!doc.querySelector('[data-fx-id="kpi-alerts"]');
  function fly(p, x, y) {
    const now = performance.now();
    if (core.mode === "off" || core.mqReduce.matches || now - lastFlight < 150 || flying >= 6) return;
    const tile = doc.querySelector('[data-fx-id="kpi-alerts"]');
    const r = tile && tile.getBoundingClientRect();
    if (!r || r.bottom < 0 || r.top > G.innerHeight) return;
    lastFlight = now; flying++;
    const dot = doc.createElement("i");
    dot.className = "idsc-flight";
    dot.style.setProperty("--c", `var(--idsc-c-${CLASSES[p.cls]})`);
    doc.body.append(dot);
    const tx = r.left + r.width / 2, ty = r.top + r.height / 2, mx = (x + tx) / 2, my = Math.min(y, ty) - 80;
    const a = dot.animate([
      { transform: `translate(${x}px, ${y}px) scale(1)` },
      { transform: `translate(${mx}px, ${my}px) scale(0.9)`, offset: 0.5 },
      { transform: `translate(${tx}px, ${ty}px) scale(0.6)`, opacity: 0.4 },
    ], { duration: 600, easing: "cubic-bezier(0.23, 1, 0.32, 1)" });
    a.onfinish = () => {
      dot.remove(); flying--;
      const kpi = tile.closest(".idsc-kpi");
      if (kpi && kpi.animate) kpi.animate([{ opacity: 0 }, { opacity: 0.9, offset: 0.12 }, { opacity: 0 }],
        { duration: 600, easing: "cubic-bezier(0.23, 1, 0.32, 1)", pseudoElement: "::after" });
    };
  }

  // Counters follow the true count on a critically damped spring (no overshoot).
  function settleCounters(dt) {
    const w = 2 * Math.PI / 0.45;
    for (let i = 0; i < 6; i++) {
      if (core.mode === "off" || core.mqReduce.matches || dt === 0) { shown[i] = counts[i]; vel[i] = 0; }
      else {
        const x = shown[i] - counts[i];
        vel[i] += (-w * w * x - 2 * w * vel[i]) * dt;
        shown[i] += vel[i] * dt;
        if (Math.abs(shown[i] - counts[i]) < 0.5 && Math.abs(vel[i]) < 1) { shown[i] = counts[i]; vel[i] = 0; }
      }
      const el = binEls[i], v = Math.round(shown[i]);
      const nEl = el.querySelector(".n");
      if (nEl.textContent !== v.toLocaleString("en-GB")) nEl.textContent = v.toLocaleString("en-GB");
      const share = total ? counts[i] / total : 0;
      el.querySelector(".share i").style.transform = `scaleX(${share.toFixed(3)})`;
      el.title = `${BIN_NAMES[i]}: ${counts[i].toLocaleString("en-GB")} events, ${(share * 100).toFixed(1)}% of ${total.toLocaleString("en-GB")}`;
    }
  }

  function schedule() {
    if (!raf && core.visible && root.isConnected && core.mode !== "off" && onscreen) raf = G.requestAnimationFrame(frame);
  }
  function stop() { if (raf) G.cancelAnimationFrame(raf); raf = 0; last = 0; }
  let onscreen = true;
  if ("IntersectionObserver" in G) new IntersectionObserver((es) => { onscreen = es[es.length - 1].isIntersecting; if (onscreen) schedule(); else stop(); }).observe(root);

  // ---------- Inspector ----------
  function nearest(clientX, clientY) {
    const sr = stage.getBoundingClientRect(), x = clientX - sr.left, y = clientY - sr.top;
    const T = displayNow(performance.now()), travel = TRAVEL / speed;
    let best = null, bd = 16 * 16;
    for (const p of parts) {
      const s = (T - p.born) / travel;
      if (s < 0 || s >= 1 || hidden.origin.has(p.origin) || hidden.bin.has(p.bin)) continue;
      const [px_, py_] = pos(p, s), d = (px_ - x) ** 2 + (py_ - y) ** 2;
      if (d < bd) { bd = d; best = p; }
    }
    return best;
  }
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function describe(p) {
    const cls = BIN_NAMES[p.cls], flags = [p.alert ? "alert" : "", p.unf ? "unfamiliar" : ""].filter(Boolean).join(", ") || "none";
    return `<b>${esc(cls)}${p.n > 1 ? ` cluster of ${p.n}` : ""}</b>` +
      `<dl><dt>Attack score</dt><dd>${(+p.score).toFixed(2)}</dd><dt>Novelty</dt><dd>${(+p.nov).toFixed(2)}</dd>` +
      `<dt>Origin</dt><dd>${esc(p.origin)}</dd><dt>Scenario</dt><dd>${esc(p.scen || "none")}</dd>` +
      `<dt>Target</dt><dd>${esc(p.dst)}</dd><dt>Time</dt><dd>${esc(p.time)}</dd><dt>Flags</dt><dd>${esc(flags)}</dd></dl>`;
  }
  stage.addEventListener("pointermove", (e) => {
    if (e.pointerType !== "mouse") return;
    const p = nearest(e.clientX, e.clientY);
    if (!p) { tip.hidden = true; stage.style.cursor = ""; return; }
    stage.style.cursor = "pointer";
    tip.innerHTML = describe(p);
    const sr = stage.getBoundingClientRect();
    tip.style.transform = `translate(${Math.min(e.clientX - sr.left + 14, W - 220).toFixed(0)}px, ${Math.min(e.clientY - sr.top + 14, H - 150).toFixed(0)}px)`;
    tip.hidden = false;
  }, { passive: true });
  stage.addEventListener("pointerleave", () => { tip.hidden = true; });
  stage.addEventListener("click", (e) => {
    const p = nearest(e.clientX, e.clientY);
    if (!p) return;
    pin(p);
  });
  function pin(p) {
    pinned = p;
    card.hidden = false;
    card.innerHTML = `<button type="button" class="vp-btn vp-close" aria-label="Close the detail card">Close</button>${describe(p)}<div class="vp-why">Loading probabilities and top features</div>`;
    card.querySelector(".vp-close").addEventListener("click", () => { card.hidden = true; pinned = null; });
    pendingPin = p.id;
    if (component && component.setTriggerValue) component.setTriggerValue("pin", p.id);
  }
  function showDetail(d) {
    if (!d || !pinned || d.id !== pinned.id) return;
    const probs = Object.entries(d.probs || {}).map(([k, v]) => `<li><span>${esc(k)}</span><i style="--c:var(--idsc-c-${esc(k)});transform:scaleX(${(+v).toFixed(3)})"></i><b>${(+v).toFixed(2)}</b></li>`).join("");
    const top = (d.top || []).map(([n, v]) => `<li><span>${esc(n)}</span><b>${(+v).toFixed(3)}</b></li>`).join("");
    const why = card.querySelector(".vp-why");
    if (why) why.innerHTML = `<p>Probabilities</p><ul class="vp-probs">${probs}</ul><p>Top features (drop when hidden)</p><ul class="vp-top">${top}</ul><p>${esc(d.sentence || "")}</p>`;
  }

  // ---------- Controls ----------
  root.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b || !root.contains(b)) return;
    if (b.dataset.speed) {
      speed = +b.dataset.speed;
      for (const x of root.querySelectorAll("[data-speed]")) x.classList.toggle("on", x === b);
      writeState();
    } else if (b.dataset.act === "pause") setPaused(!paused);
    else if (b.dataset.act === "table") { tableOn = !tableOn; b.setAttribute("aria-pressed", String(tableOn)); tableBox.hidden = !tableOn; renderTable(); }
    else if (b.dataset.act === "full") {
      if (doc.fullscreenElement) doc.exitFullscreen(); else if (root.requestFullscreen) root.requestFullscreen().catch(() => {});
    }
  });
  rewindInput.addEventListener("input", () => { scrub = +rewindInput.value; rewindT.textContent = `${scrub.toFixed(1)} s`; schedule(); if (!raf) frame(performance.now()); });
  function setPaused(v) {
    paused = v;
    const b = root.querySelector('[data-act="pause"]');
    b.textContent = paused ? "Resume" : "Pause";
    b.setAttribute("aria-pressed", String(paused));
    rewind.hidden = !paused;
    if (paused) { pausedAt = performance.now(); scrub = 0; rewindInput.value = "0"; rewindT.textContent = "0.0 s"; }
    writeState();
    schedule();
  }
  function writeState() {
    const mode = core.mode === "off" ? "effects off, see the table" : `${speed}x`;
    stateEl.textContent = paused ? "paused, rewind up to 10 s" : `live, ${mode}`;
  }

  function classChips() {
    if (chipsEl.childElementCount) return;
    BINS.forEach((b, i) => {
      const el = doc.createElement("button");
      el.type = "button"; el.className = `vp-chip bin-${b}`; el.textContent = BIN_NAMES[i];
      el.setAttribute("aria-pressed", "false");
      el.title = `Hide or show ${BIN_NAMES[i]} particles. Counters still count them.`;
      el.addEventListener("click", () => toggle("bin", i, el));
      chipsEl.append(el);
    });
  }
  classChips();

  function renderTable() {
    if (!tableOn) return;
    const rows = recent.filter((p) => !hidden.origin.has(p.origin) && !hidden.bin.has(p.bin)).slice(0, 100);
    tbody.innerHTML = rows.map((p) => `<tr><td>${esc(p.time)}</td><td>${esc(p.origin)}</td><td>${esc(p.scen || "")}</td><td>${esc(p.dst)}</td>` +
      `<td><span class="idsc-pill" style="--c:var(--idsc-c-${CLASSES[p.cls]})">${esc(CLASSES[p.cls])}</span></td><td class="num">${(+p.score).toFixed(2)}</td>` +
      `<td class="num">${(+p.nov).toFixed(2)}</td><td>${[p.alert ? "alert" : "", p.unf ? "unfamiliar" : ""].filter(Boolean).join(", ")}</td></tr>`).join("");
  }

  function reset() {
    parts.length = 0; recent.length = 0; counts.fill(0); shown.fill(0); vel.fill(0); total = 0;
    stats.spawned = 0; stats.counted = 0; stats.clusters = 0;
    for (const s of spark) s.fill(0);
    for (const [, o] of origins) o.el.remove();
    origins.clear(); hidden.origin.clear(); lastSeq = -1;
    pinned = null; card.hidden = true; empty.hidden = false;
    tbody.innerHTML = "";
    note.hidden = true; badge.hidden = true;
    drawSparks();
  }

  // ---------- Slot pattern ----------
  function adopt() {
    const slot = doc.querySelector(".idsc-vp-slot[data-scope]");
    if (!slot) {
      if (root.isConnected) { root.remove(); stop(); }
      return;
    }
    if (root.parentNode !== slot) { slot.append(root); layout(); schedule(); }
    slot.classList.add("adopted");
  }

  core.onMode((m) => { if (m === "off") { stop(); if (!tableOn) root.querySelector('[data-act="table"]').click(); } writeState(); schedule(); });
  core.onVisible((v) => (v ? schedule() : stop()));
  const mqWide = G.matchMedia("(min-width: 900px)");
  legend.open = mqWide.matches;
  mqWide.addEventListener("change", () => { legend.open = mqWide.matches; layout(); });
  makeSprites();
  drawSparks();
  writeState();

  return {
    adopt,
    update(d, comp) {
      component = comp || component;
      if (d.scope !== undefined && d.scope !== scope) { scope = d.scope; reset(); }
      if (!scope) return;
      if (d.lanes) setLanes(d.lanes);
      if (d.note) { note.textContent = d.note; note.hidden = false; badge.hidden = false; }
      push(d);
      if (d.detail) showDetail(d.detail);
      adopt();
      layout();
      schedule();
    },
    retheme() { makeSprites(); drawSparks(); },
    stats,
    get state() { return { scope, paused, speed, tableOn, total, counts: [...counts], parts: parts.length, lanes: lanes.slice(), quality, recent: recent.length }; },
    setPaused,
  };
}
