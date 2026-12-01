// IDS-MTran Console effects: shared core. fx.py joins core.js, grid.js, viewport.js, motion.js
// and main.js into one ES module for Streamlit's inline component API. Vanilla ES2020, no
// dependencies. Everything installs once per page load and survives reruns.

const G = globalThis;
const CLASSES = ["normal", "dos", "probe", "r2l", "u2r"];
const MODES = ["full", "calm", "off"];
const MODE_KEY = "idsc-fx-mode";

function makeCore() {
  const doc = document;
  const root = doc.documentElement;
  const mq = (q) => G.matchMedia(q);
  const mqReduce = mq("(prefers-reduced-motion: reduce)");
  const mqFine = mq("(pointer: fine)");
  const mqNarrow = mq("(max-width: 720px)");
  const debug = /[?&]fxdebug=1\b/.test(location.search);

  const css = (name) => getComputedStyle(root).getPropertyValue(name).trim();
  function readTheme() {
    const t = { bg: css("--idsc-bg"), teal: css("--idsc-teal"), coral: css("--idsc-coral"),
      hl: css("--idsc-hl"), ink: css("--idsc-ink"), muted: css("--idsc-muted"),
      surface: css("--idsc-surface"), grid: css("--idsc-grid") || css("--idsc-teal"), c: {} };
    for (const k of CLASSES) t.c[k] = css(`--idsc-c-${k}`);
    t.c.normal = t.teal; // normal traffic is small and cool teal
    const m = /^#?([0-9a-f]{6})$/i.exec(t.bg);
    const n = m ? parseInt(m[1], 16) : 0;
    t.dark = ((n >> 16) & 255) * 0.3 + ((n >> 8) & 255) * 0.59 + (n & 255) * 0.11 < 110;
    return t;
  }
  function rgba(hex, a) {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
    const n = m ? parseInt(m[1], 16) : 0x888888;
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  }
  function offscreen(w, h) {
    const c = doc.createElement("canvas");
    c.width = Math.max(1, Math.round(w));
    c.height = Math.max(1, Math.round(h));
    return c;
  }

  // cubic-bezier(0.23, 1, 0.32, 1), the --idsc-ease-out token, solved once into a table.
  const EASE = new Float32Array(101);
  (() => {
    const [x1, y1, x2, y2] = [0.23, 1, 0.32, 1];
    const bx = (t) => 3 * x1 * t * (1 - t) ** 2 + 3 * x2 * t * t * (1 - t) + t ** 3;
    const by = (t) => 3 * y1 * t * (1 - t) ** 2 + 3 * y2 * t * t * (1 - t) + t ** 3;
    for (let i = 0; i <= 100; i++) {
      let lo = 0, hi = 1;
      for (let k = 0; k < 24; k++) { const m = (lo + hi) / 2; if (bx(m) < i / 100) lo = m; else hi = m; }
      EASE[i] = by((lo + hi) / 2);
    }
  })();
  const easeOut = (t) => (t <= 0 ? 0 : t >= 1 ? 1 : EASE[Math.round(t * 100)]);

  // ---------- Modes and the Effects control ----------
  const listeners = [];
  let stored = "auto", mode = "full", theme = readTheme(), themeKey = JSON.stringify(theme);
  try { const v = G.localStorage.getItem(MODE_KEY); if (MODES.includes(v)) stored = v; } catch (e) { /* private mode */ }
  function defaultMode() {
    if (mqReduce.matches || (navigator.connection && navigator.connection.saveData)) return "off";
    if (!mqFine.matches || mqNarrow.matches) return "calm";
    return "full";
  }
  const control = doc.createElement("label");
  control.className = "idsc-fx-control";
  control.innerHTML = 'Effects <select aria-label="Visual effects"><option value="auto"></option>' +
    '<option value="full">Full</option><option value="calm">Calm</option><option value="off">Off</option></select>';
  const select = control.querySelector("select");
  select.addEventListener("change", () => setMode(select.value));
  function setMode(m) {
    stored = MODES.includes(m) ? m : "auto";
    try { G.localStorage.setItem(MODE_KEY, stored); } catch (e) { /* private mode */ }
    mode = stored === "auto" ? defaultMode() : stored;
    select.value = stored;
    select.options[0].textContent = `Auto (${mode[0].toUpperCase()}${mode.slice(1)})`;
    root.dataset.idscFx = mode;
    for (const f of listeners) f(mode);
  }
  for (const q of [mqReduce, mqFine, mqNarrow]) q.addEventListener("change", () => setMode(stored));

  // Pointer, shared by the grid parallax and the viewport depth layers.
  const pointer = { x: -1e4, y: -1e4, on: false };
  G.addEventListener("pointermove", (e) => {
    if (e.pointerType !== "mouse") { pointer.on = false; return; }
    pointer.x = e.clientX; pointer.y = e.clientY; pointer.on = true;
  }, { passive: true });
  doc.addEventListener("pointerleave", () => { pointer.on = false; }, { passive: true });
  G.addEventListener("blur", () => { pointer.on = false; });

  let visible = !doc.hidden;
  const visibility = [];
  doc.addEventListener("visibilitychange", () => {
    visible = !doc.hidden;
    for (const f of visibility) f(visible);
  });

  function applyTheme() {
    const t = readTheme(), key = JSON.stringify(t);
    if (key === themeKey) return false;
    themeKey = key; theme = t;
    return true;
  }

  // Keep the Effects control inside the status bar slot Streamlit re-renders.
  function adoptControl() {
    const slot = doc.querySelector(".idsc-fx-slot");
    if (slot && control.parentNode !== slot) slot.append(control);
  }

  root.classList.add("idsc-fx-on");
  // Present mode for projectors: larger type, hidden chrome, a viewport that fills the screen.
  if (/[?&]present=1\b/.test(location.search)) root.classList.add("idsc-present");
  return {
    doc, root, mqReduce, mqFine, mqNarrow, debug, rgba, offscreen, easeOut, pointer, css,
    get theme() { return theme; }, applyTheme,
    get mode() { return mode; }, get visible() { return visible; },
    setMode, onMode: (f) => listeners.push(f), onVisible: (f) => visibility.push(f),
    adoptControl, start() { setMode(stored); },
  };
}
