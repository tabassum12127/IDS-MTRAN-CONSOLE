// Interface motion: tweens on the DOM that Streamlit re-renders (KPI numbers, feed rows, the
// pulse strip, the alert detail, drift bars and banner, model charts, segmented thumbs and
// page changes). Moved here unchanged in behaviour from the first effects layer.

function installMotion(core) {
  const { doc } = core;
  const easeOut = core.easeOut;
  const dpr = Math.min(G.devicePixelRatio || 1, 2);
  // ---------- Interface motion: tweens on the DOM that Streamlit re-renders ----------
  // Streamlit replaces nodes on every rerun, so nothing here is keyed on new elements in CSS.
  // Each handler remembers the last value per data-fx id and animates from it on the new node.
  const DUR = { fast: 120, base: 220, slow: 340 };
  const EASE_OUT = "cubic-bezier(0.23, 1, 0.32, 1)";
  const EASE_IN_OUT = "cubic-bezier(0.77, 0, 0.175, 1)";
  const SPRING = core.css("--idsc-spring") || EASE_OUT;
  const FADE = [{ opacity: 0 }, { opacity: 1 }];
  const DONE = "__idscDone"; // marks a node already handled
  const reduce = () => core.mqReduce.matches;
  // Keyboard-initiated changes are never animated: remember which input came last.
  let lastKey = 0;
  doc.addEventListener("keydown", () => { lastKey = performance.now(); }, { capture: true, passive: true });
  doc.addEventListener("pointerdown", () => { lastKey = 0; }, { capture: true, passive: true });
  const keyboard = () => lastKey > 0 && performance.now() - lastKey < 1500;
  const kpiLast = new Map(), barLast = new Map(), thumbs = new Map(), drawn = new Set();
  let lastPath = location.pathname, feedMax = -1, feedAt = 0, detailId = null;
  let bannerEl = null, bannerRect = null;

  function fmt(v, like) {
    const dec = (like.split(".")[1] || "").length;
    return v.toLocaleString("en-GB", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }

  // Count from the previous value: one short ease-out, nothing else.
  function tween(node, from, to, text) {
    const t0 = performance.now();
    node.nodeValue = fmt(from, text);
    const step = (now) => {
      const s = Math.min(1, (now - t0) / DUR.base);
      node.nodeValue = s >= 1 ? text : fmt(from + (to - from) * easeOut(s), text);
      if (s < 1 && node.isConnected) G.requestAnimationFrame(step);
    };
    G.requestAnimationFrame(step);
  }

  // Odometer for the Alerts counter: only the digits that changed roll up, right to left.
  function roll(node, before, after) {
    const n = Math.max(before.length, after.length);
    const a = before.padStart(n, " "), b = after.padStart(n, " ");
    const frag = doc.createDocumentFragment();
    let k = 0;
    for (let i = 0; i < n; i++) {
      if (b[i] === " ") continue;
      if (a[i] === b[i] || !/\d/.test(b[i])) { frag.append(b[i]); continue; }
      const win = doc.createElement("span"), col = doc.createElement("span");
      const was = doc.createElement("span"), now = doc.createElement("span");
      win.className = "idsc-odo"; col.className = "col";
      was.textContent = /\d/.test(a[i]) ? a[i] : " ";
      now.textContent = b[i];
      col.append(was, now); win.append(col); frag.append(win);
      col.animate([{ transform: "translateY(0)" }, { transform: "translateY(-50%)" }],
        { duration: DUR.base, delay: (n - 1 - i) * 30, easing: EASE_OUT, fill: "backwards" });
      k++;
    }
    if (k) node.replaceWith(frag);
  }

  function kpis() {
    for (const el of doc.querySelectorAll("[data-fx-kpi]")) {
      if (el[DONE]) continue;
      el[DONE] = 1;
      const node = el.firstChild;
      if (!node || node.nodeType !== 3) continue;
      const text = node.nodeValue, value = parseFloat(text.replace(/,/g, ""));
      const key = el.dataset.fxKpi, motion = el.dataset.fxMotion, prev = kpiLast.get(key);
      kpiLast.set(key, { text, value });
      if (!prev || !motion || reduce() || !isFinite(value) || !isFinite(prev.value) || prev.value === value) continue;
      if (motion === "roll") roll(node, prev.text, text);
      else tween(node, prev.value, value, text);
    }
  }

  // Feed rows rise in only while fewer than 10 arrive a second; above that they just update.
  function feed() {
    const list = doc.querySelector(".idsc-feed");
    if (!list || list[DONE]) return;
    list[DONE] = 1;
    const now = performance.now(), fresh = [];
    let top = -1;
    for (const li of list.querySelectorAll("li[data-fx-row]")) {
      const s = +li.dataset.fxRow;
      if (s > top) top = s;
      if (feedMax >= 0 && s > feedMax) fresh.push(li);
    }
    const rate = fresh.length / Math.max((now - feedAt) / 1000, 0.5);
    if (top > feedMax) { feedMax = top; feedAt = now; }
    if (!fresh.length) return;
    if (fresh.length < 10 && rate < 10) {
      const frames = reduce() ? FADE : [{ opacity: 0, transform: "translateY(-6px)" }, { opacity: 1, transform: "none" }];
      fresh.forEach((li, i) => li.animate(frames,
        { duration: DUR.base, delay: Math.round(34 * Math.sqrt(i)), easing: EASE_OUT, fill: "backwards" }));
    }
    const alerts = fresh.filter((li) => li.hasAttribute("data-fx-alert"));
    if (alerts.length && alerts.length <= 3) {
      // One bloom and a 1 px border glow that fades: the row says "this one needs a look".
      for (const li of alerts) {
        li.animate([{ opacity: 0 }, { opacity: 1, offset: 0.15 }, { opacity: 0 }],
          { duration: 600, easing: EASE_OUT, pseudoElement: "::after" });
      }
    }
  }

  // ---------- Pulse strip: a monotone curve that scrolls with the events ----------
  const RING = 1024;
  const pRing = new Float32Array(RING), pX = new Float32Array(RING), pY = new Float32Array(RING);
  const pM = new Float32Array(RING), pD = new Float32Array(RING);
  const DASH = [3, 3], NO_DASH = [];
  const pulseCv = doc.createElement("canvas");
  pulseCv.setAttribute("aria-hidden", "true");
  const pctx = pulseCv.getContext("2d");
  let pHead = 0, pValidFrom = 0, pShown = 0, pFrom = 0, pT0 = 0, pThr = 0.5, pRaf = 0, pW = 0, pH = 0;

  function pulseStrip() {
    const strip = doc.querySelector(".idsc-pulse .strip[data-fx-scores]");
    if (!strip || strip[DONE]) return;
    strip[DONE] = 1;
    strip.append(pulseCv);
    strip.classList.add("fx-ready");
    const raw = strip.dataset.fxScores, head = +strip.dataset.fxHead || 0;
    const vals = raw ? raw.split(",") : [];
    pThr = +strip.dataset.fxThreshold || 0.5;
    const contiguous = head >= pHead && head - vals.length <= pHead && pHead > 0;
    if (!contiguous) pValidFrom = head - vals.length;
    for (let i = 0; i < vals.length; i++) pRing[(head - vals.length + i) & (RING - 1)] = +vals[i];
    const w = strip.clientWidth, h = strip.clientHeight;
    if (w !== pW || h !== pH) {
      pW = w; pH = h;
      pulseCv.width = Math.round(w * dpr); pulseCv.height = Math.round(h * dpr);
    }
    // Scroll across the next tick at a steady rate; jump when the gap is too large to read.
    if (!contiguous || head - pShown > 150 || reduce()) { pShown = head; pFrom = head; }
    else { pFrom = pShown; pT0 = performance.now(); }
    pHead = head;
    drawPulse();
    if (pShown < pHead && !pRaf) pRaf = G.requestAnimationFrame(pulseFrame);
  }

  function pulseFrame(now) {
    pRaf = 0;
    const s = Math.min(1, (now - pT0) / 1000);
    pShown = pFrom + (pHead - pFrom) * s; // linear: continuous motion, one event per step
    drawPulse();
    if (s < 1 && pulseCv.isConnected && core.visible) pRaf = G.requestAnimationFrame(pulseFrame);
    else pShown = pHead;
  }

  let pN = 0;
  function trace() {
    pctx.beginPath();
    pctx.moveTo(pX[0], pY[0]);
    for (let i = 0; i < pN - 1; i++) {
      const h = (pX[i + 1] - pX[i]) / 3;
      pctx.bezierCurveTo(pX[i] + h, pY[i] + pM[i] * h, pX[i + 1] - h, pY[i + 1] - pM[i + 1] * h, pX[i + 1], pY[i + 1]);
    }
  }

  // Teal below the threshold, coral above it: the same curve, clipped twice.
  function band(colour, y0, y1) {
    const x = pctx;
    x.save();
    x.beginPath(); x.rect(0, y0, pW, y1 - y0); x.clip();
    trace();
    x.lineTo(pX[pN - 1], pH); x.lineTo(pX[0], pH); x.closePath();
    x.globalAlpha = core.theme.dark ? 0.28 : 0.22; x.fillStyle = colour; x.fill();
    trace();
    x.globalAlpha = 0.95; x.strokeStyle = colour; x.lineWidth = 1.25; x.stroke();
    x.restore();
  }

  function drawPulse() {
    const theme = core.theme;
    if (!pW || !theme) return;
    const x = pctx, W2 = pW, H2 = pH, pad = 3, dx = W2 / 300;
    x.setTransform(dpr, 0, 0, dpr, 0, 0);
    x.clearRect(0, 0, W2, H2);
    // Points from the left edge to the playhead, oldest first.
    const first = Math.max(pValidFrom, Math.floor(pShown - 300) - 1), last = Math.min(pHead - 1, Math.ceil(pShown));
    let n = 0;
    for (let g = first; g <= last; g++) {
      pX[n] = W2 - (pShown - g) * dx; pY[n] = H2 - pad - pRing[g & (RING - 1)] * (H2 - pad * 2); n++;
    }
    const thrY = H2 - pad - pThr * (H2 - pad * 2);
    if (n >= 2) {
      // Fritsch and Carlson tangents keep the curve monotone between points: no false peaks.
      for (let i = 0; i < n - 1; i++) pD[i] = (pY[i + 1] - pY[i]) / (pX[i + 1] - pX[i]);
      pM[0] = pD[0]; pM[n - 1] = pD[n - 2];
      for (let i = 1; i < n - 1; i++) pM[i] = pD[i - 1] * pD[i] <= 0 ? 0 : (pD[i - 1] + pD[i]) / 2;
      for (let i = 0; i < n - 1; i++) {
        if (pD[i] === 0) { pM[i] = pM[i + 1] = 0; continue; }
        const a = pM[i] / pD[i], b = pM[i + 1] / pD[i], h = a * a + b * b;
        if (h > 9) { const t = 3 / Math.sqrt(h); pM[i] = t * a * pD[i]; pM[i + 1] = t * b * pD[i]; }
      }
      pN = n;
      band(theme.teal, thrY, H2);
      band(theme.coral, 0, thrY);
    }
    x.globalAlpha = 0.7; x.strokeStyle = theme.muted; x.lineWidth = 1; x.setLineDash(DASH);
    x.beginPath(); x.moveTo(0, Math.round(thrY) + 0.5); x.lineTo(W2, Math.round(thrY) + 0.5); x.stroke();
    x.setLineDash(NO_DASH);
    if (n) {
      // The playhead: where new events enter, with a dot at the newest score shown.
      x.globalAlpha = 0.9; x.fillStyle = theme.hl;
      x.fillRect(W2 - 1.5, 2, 1.5, H2 - 4);
      x.beginPath(); x.arc(Math.min(pX[n - 1], W2 - 1), pY[n - 1], 2.5, 0, Math.PI * 2); x.fill();
    }
    x.globalAlpha = 1;
  }

  // ---------- Alert detail: opens from the selected row, bars grow with a 30 ms stagger ----------
  function detail() {
    const det = doc.querySelector("[data-fx-detail]");
    if (!det || det[DONE]) return;
    det[DONE] = 1;
    const id = det.dataset.fxDetail, box = det.closest(".st-key-idsc-detail");
    if (detailId !== null && id !== detailId && box && !keyboard()) {
      const table = doc.querySelector(".st-key-alert_table");
      const br = box.getBoundingClientRect();
      const rowY = table ? table.getBoundingClientRect().top + 35 * (+det.dataset.fxIndex + 1) + 17 : br.top;
      box.style.transformOrigin = `0px ${Math.max(0, Math.min(br.height, rowY - br.top)).toFixed(0)}px`;
      box.animate(reduce() ? FADE : [{ opacity: 0, transform: "translateX(-12px) scale(0.97)" }, { opacity: 1, transform: "none" }],
        { duration: 260, easing: EASE_OUT });
      if (!reduce()) {
        det.querySelectorAll(".track i").forEach((b, i) => b.animate(
          [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0% 0 0)" }],
          { duration: DUR.base, delay: 60 + i * 30, easing: EASE_OUT, fill: "backwards" }));
      }
    }
    detailId = id;
  }

  // ---------- Drift: bars settle on the spring, the warning banner enters and leaves ----------
  function drift() {
    for (const g of doc.querySelectorAll('.idsc-hbars[data-fx-group="psi"]')) {
      if (g[DONE]) continue;
      g[DONE] = 1;
      for (const b of g.querySelectorAll("i[data-fx-bar]")) {
        const m = /scaleX\(([\d.]+)\)/.exec(b.style.transform);
        if (!m) continue;
        const v = +m[1], key = b.dataset.fxBar, p = barLast.get(key);
        barLast.set(key, v);
        if (p === undefined || Math.abs(p - v) < 0.002 || reduce()) continue;
        b.animate([{ transform: `scaleX(${p})` }, { transform: `scaleX(${v})` }], { duration: 400, easing: SPRING });
      }
    }
    const ban = doc.querySelector('[data-fx-id="drift-banner"]');
    if (ban && !ban[DONE]) {
      ban[DONE] = 1;
      if (!bannerEl) ban.animate(reduce() ? FADE : [{ opacity: 0, transform: "translateY(-6px)" }, { opacity: 1, transform: "none" }],
        { duration: DUR.base, easing: EASE_OUT });
      bannerEl = ban;
    }
    if (ban) bannerRect = ban.getBoundingClientRect();
    else if (bannerEl && bannerRect) {
      // The node is gone; a short-lived copy fades out where it stood, faster than it came in.
      const ghost = bannerEl.cloneNode(true);
      ghost.removeAttribute("role");
      ghost.setAttribute("aria-hidden", "true");
      Object.assign(ghost.style, { position: "fixed", left: `${bannerRect.left}px`, top: `${bannerRect.top}px`,
        width: `${bannerRect.width}px`, margin: "0", zIndex: "30", pointerEvents: "none" });
      doc.body.append(ghost);
      ghost.animate(reduce() ? [{ opacity: 1 }, { opacity: 0 }] : [{ opacity: 1 }, { opacity: 0, transform: "translateY(-6px)" }],
        { duration: 160, easing: EASE_OUT }).onfinish = () => ghost.remove();
      bannerEl = bannerRect = null;
    }
  }

  // ---------- Model: the reliability diagram and recall bars draw on once per visit ----------
  function model() {
    for (const key of ["recall", "reliability"]) {
      if (drawn.has(key)) continue;
      const box = doc.querySelector(`.st-key-idsc-draw-${key}`);
      if (!box || !box.querySelector("canvas, svg")) continue;
      drawn.add(key);
      box.animate(reduce() ? FADE : [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0% 0 0)" }],
        { duration: DUR.slow, easing: EASE_OUT });
    }
  }

  // ---------- Segmented controls: one thumb slides to the chosen option ----------
  function thumb(grp) {
    const host = grp.closest("[class*='st-key-']");
    const key = host ? (/st-key-([\w-]+)/.exec(host.className) || [])[1] : "group";
    let t = thumbs.get(key);
    if (!t) {
      t = { el: doc.createElement("span"), x: null, w: 0, h: 0, anim: null };
      t.el.className = "idsc-thumb";
      t.el.setAttribute("aria-hidden", "true");
      thumbs.set(key, t);
    }
    if (t.el.parentNode !== grp) { grp.classList.add("idsc-thumb-host"); grp.prepend(t.el); t.x = null; }
    const sel = grp.querySelector('button[data-selected="true"]');
    if (!sel) { t.el.style.opacity = "0"; t.x = null; return; }
    const x = sel.offsetLeft + 2, y = sel.offsetTop + 2, w = sel.offsetWidth - 4, h = sel.offsetHeight - 4;
    if (x === t.x && w === t.w && h === t.h) return;
    let fromX = t.x, fromW = t.w;
    if (t.anim && t.anim.playState === "running") {
      // Interrupted: start from where the thumb is on screen, not from where it was going.
      const r = t.el.getBoundingClientRect(), g = grp.getBoundingClientRect();
      fromX = r.left - g.left - grp.clientLeft; fromW = r.width;
      t.anim.cancel();
    }
    Object.assign(t.el.style, { opacity: "1", left: `${x}px`, top: `${y}px`, width: `${w}px`, height: `${h}px` });
    t.x = x; t.w = w; t.h = h;
    if (fromX === null || reduce() || keyboard()) return;
    t.anim = t.el.animate([{ transform: `translateX(${fromX - x}px) scaleX(${fromW / w})` }, { transform: "none" }],
      { duration: DUR.base, easing: EASE_IN_OUT });
  }

  function scan() {
    const path = location.pathname;
    if (path !== lastPath) {
      lastPath = path;
      kpiLast.clear(); barLast.clear(); drawn.clear();
      feedMax = -1; detailId = null; bannerEl = bannerRect = null;
      const main = doc.querySelector('[data-testid="stMainBlockContainer"]');
      if (main && !keyboard()) main.animate(reduce() ? FADE : [{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }],
        { duration: 240, easing: EASE_OUT });
    }
    kpis();
    feed();
    pulseStrip();
    detail();
    drift();
    model();
    for (const grp of doc.querySelectorAll('[data-testid="stButtonGroup"] [role="radiogroup"]')) thumb(grp);
  }
  return { scan };
}
