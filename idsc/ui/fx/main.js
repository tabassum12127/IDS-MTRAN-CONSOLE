// Entry point. Installs the core, the grid, the Stream Viewport and the interface motion once
// per page load; every fragment tick then hands the new data to update().

export default function (component) {
  if (!G.__idscFx) {
    try {
      G.__idscFx = install();
    } catch (err) {
      G.__idscFx = { limited: true, update() {} };
      console.warn("IDS-MTran effects could not install; the static grid stays.", err);
    }
  }
  G.__idscFx.update((component && component.data) || {}, component);
}

function install() {
  const core = makeCore();
  const doc = core.doc;
  let grid;
  try {
    grid = installGrid(core);
  } catch (err) {
    console.warn("The animated grid could not start; the CSS grid stays.", err);
    grid = { glow() {}, resize() {}, schedule() {} };
    core.root.classList.remove("idsc-fx-on");
  }
  const vp = installViewport(core, grid);
  const motion = installMotion(core);
  const adopt = () => { core.adoptControl(); vp.adopt(); motion.scan(); };
  new MutationObserver(adopt).observe(doc.body,
    { childList: true, subtree: true, attributes: true, attributeFilter: ["data-selected"] });
  core.start();
  grid.resize();
  adopt();
  if (core.debug) {
    const el = doc.createElement("div");
    el.className = "idsc-fxdebug";
    doc.body.append(el);
    setInterval(() => {
      const s = vp.stats;
      el.textContent = `mode ${core.mode}\nviewport ms/frame ${s.ms.toFixed(2)}\nparticles ${s.particles}\n` +
        `clusters ${s.clusters}\nevents counted ${s.counted}\nquality ${s.quality}`;
    }, 500);
  }
  G.__idscVp = vp;
  return {
    update(d, component) {
      if (core.applyTheme()) { grid.resize(); vp.retheme(); }
      vp.update(d, component);
      adopt();
    },
    core, grid, vp, motion,
  };
}
