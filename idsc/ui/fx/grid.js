// The page background: a quiet grid with slow luminance waves from low-frequency noise, soft
// pointer parallax and a gentle glow near the Stream Viewport when alerts land. No particles.
// The waves change slowly, so the canvas is redrawn at most 15 times a second (8 in Calm),
// at device pixel ratio 1: the lines are one pixel wide anyway.

function installGrid(core) {
  const { doc, rgba, offscreen, pointer, mqFine } = core;
  const CELL = 48, OVER = 8, NX = 40, NY = 24;
  const cv = doc.createElement("canvas");
  cv.setAttribute("aria-hidden", "true");
  cv.dataset.idscFx = "grid";
  cv.style.cssText = `position:fixed;left:${-OVER}px;top:${-OVER}px;z-index:-1;pointer-events:none;contain:strict;`;
  doc.body.prepend(cv);
  const ctx = cv.getContext("2d");
  if (!ctx) throw new Error("no 2D canvas");
  const base = offscreen(1, 1), bright = offscreen(1, 1), lit = offscreen(1, 1);
  const noise = offscreen(NX, NY), nctx = noise.getContext("2d");
  const img = nctx.createImageData(NX, NY);
  let W = 0, H = 0, raf = 0, lastDraw = 0, clock = 0, last = 0;
  let parX = 0, parY = 0, parSet = "";
  const glows = []; // [x, y, w, h, born]

  function lines(c, lineA, dotA) {
    const x = c.getContext("2d"), w = c.width, h = c.height, t = core.theme;
    x.clearRect(0, 0, w, h);
    x.strokeStyle = rgba(t.grid, lineA);
    x.lineWidth = 1;
    x.beginPath();
    for (let gx = OVER % CELL + 0.5; gx <= w; gx += CELL) { x.moveTo(gx, 0); x.lineTo(gx, h); }
    for (let gy = OVER % CELL + 0.5; gy <= h; gy += CELL) { x.moveTo(0, gy); x.lineTo(w, gy); }
    x.stroke();
    x.fillStyle = rgba(t.grid, dotA);
    for (let gx = OVER % CELL; gx <= w; gx += CELL)
      for (let gy = OVER % CELL; gy <= h; gy += CELL) x.fillRect(gx - 0.5, gy - 0.5, 2, 2);
  }

  function resize() {
    W = G.innerWidth; H = G.innerHeight;
    const w = W + OVER * 2, h = H + OVER * 2;
    for (const c of [cv, base, bright, lit]) { c.width = w; c.height = h; }
    cv.style.width = `${w}px`; cv.style.height = `${h}px`;
    const dark = core.theme.dark;
    lines(base, dark ? 0.05 : 0.055, dark ? 0.15 : 0.13);
    lines(bright, 0.5, 0.9);
    draw(performance.now(), true);
  }

  // Smooth value noise in three dimensions (x, y, time), two octaves.
  const P = new Uint8Array(512);
  (() => { const p = [...Array(256).keys()]; for (let i = 255; i > 0; i--) { const j = (Math.random() * (i + 1)) | 0; [p[i], p[j]] = [p[j], p[i]]; } for (let i = 0; i < 512; i++) P[i] = p[i & 255]; })();
  const fade = (t) => t * t * (3 - 2 * t);
  const h3 = (x, y, z) => P[P[P[x & 255] + (y & 255)] + (z & 255)] / 255;
  function vnoise(x, y, z) {
    const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z);
    const u = fade(x - xi), v = fade(y - yi), w = fade(z - zi);
    const l = (a, b, t) => a + (b - a) * t;
    return l(l(l(h3(xi, yi, zi), h3(xi + 1, yi, zi), u), l(h3(xi, yi + 1, zi), h3(xi + 1, yi + 1, zi), u), v),
      l(l(h3(xi, yi, zi + 1), h3(xi + 1, yi, zi + 1), u), l(h3(xi, yi + 1, zi + 1), h3(xi + 1, yi + 1, zi + 1), u), v), w);
  }

  function draw(now, force) {
    const mode = core.mode;
    const t = clock;
    ctx.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, cv.width, cv.height);
    ctx.drawImage(base, 0, 0);
    if (mode === "off" && !glows.length) return;
    // The mask: noise waves plus any glows, then keep the bright grid only where it is lit.
    const amp = mode === "calm" ? 0.35 : mode === "off" ? 0 : 0.6;
    const d = img.data;
    for (let j = 0; j < NY; j++) {
      for (let i = 0; i < NX; i++) {
        const n = vnoise(i * 0.16, j * 0.2, t * 0.07) * 0.7 + vnoise(i * 0.4 + 9, j * 0.45, t * 0.13) * 0.3;
        const a = Math.max(0, n - 0.42) / 0.58; // only the crests light up
        d[(j * NX + i) * 4 + 3] = Math.round(255 * amp * a * a);
      }
    }
    nctx.putImageData(img, 0, 0);
    const lx = lit.getContext("2d");
    lx.globalCompositeOperation = "source-over";
    lx.clearRect(0, 0, lit.width, lit.height);
    lx.imageSmoothingEnabled = true;
    lx.drawImage(noise, 0, 0, lit.width, lit.height);
    for (let g = glows.length - 1; g >= 0; g--) {
      const [x, y, w, h, born] = glows[g];
      const age = (now - born) / 1400;
      if (age >= 1) { glows.splice(g, 1); continue; }
      const a = Math.sin(Math.PI * Math.min(age * 3, 1)) * (1 - age) * 0.9;
      const grd = lx.createRadialGradient(x + w / 2 + OVER, y + h / 2 + OVER, Math.min(w, h) * 0.45,
        x + w / 2 + OVER, y + h / 2 + OVER, Math.max(w, h) * 0.75);
      grd.addColorStop(0, "rgba(255,255,255,0)");
      grd.addColorStop(0.35, `rgba(255,255,255,${a.toFixed(3)})`);
      grd.addColorStop(1, "rgba(255,255,255,0)");
      lx.fillStyle = grd;
      lx.fillRect(0, 0, lit.width, lit.height);
    }
    lx.globalCompositeOperation = "destination-in";
    lx.drawImage(bright, 0, 0);
    ctx.globalAlpha = core.theme.dark ? 0.55 : 0.4;
    ctx.drawImage(lit, 0, 0);
    ctx.globalAlpha = 1;
  }

  function frame(now) {
    raf = 0;
    const dt = Math.min((now - (last || now)) / 1000, 0.1);
    last = now;
    clock += dt;
    const mode = core.mode;
    // Parallax: at most 6 px, eased, fine pointers and Full mode only, on the compositor.
    const fine = pointer.on && mqFine.matches && mode === "full";
    const tx = fine ? Math.max(-6, Math.min(6, (0.5 - pointer.x / W) * 12)) : 0;
    const ty = fine ? Math.max(-6, Math.min(6, (0.5 - pointer.y / H) * 12)) : 0;
    const k = 1 - Math.exp(-dt / 0.3);
    parX += (tx - parX) * k; parY += (ty - parY) * k;
    const set = `translate3d(${parX.toFixed(1)}px,${parY.toFixed(1)}px,0)`;
    if (set !== parSet) { parSet = set; cv.style.transform = set; }
    const every = mode === "calm" ? 125 : 66;
    if (now - lastDraw >= every) { lastDraw = now; draw(now); }
    schedule();
  }

  function schedule() {
    if (!raf && core.visible && (core.mode !== "off" || glows.length)) raf = G.requestAnimationFrame(frame);
  }
  function stop() { if (raf) G.cancelAnimationFrame(raf); raf = 0; last = 0; }

  core.onMode((m) => { if (m === "off") { stop(); cv.style.transform = ""; parX = parY = 0; parSet = ""; draw(performance.now(), true); } else schedule(); });
  core.onVisible((v) => (v ? schedule() : stop()));
  let pending = false;
  G.addEventListener("resize", () => {
    if (pending) return;
    pending = true;
    G.requestAnimationFrame(() => { pending = false; resize(); });
  }, { passive: true });

  return {
    resize,
    // A gentle light around a rectangle (the viewport) when an alert lands. At most one a second.
    glow(rect) {
      const now = performance.now();
      if (core.mqReduce.matches || (glows.length && now - glows[glows.length - 1][4] < 1000)) return;
      glows.push([rect.left, rect.top, rect.width, rect.height, now]);
      schedule();
    },
    schedule,
    get canvas() { return cv; },
  };
}
