# 0012 The Stream Viewport lives in the client and moves into Streamlit's slot

Status: accepted. Owner: role E. Replaces the full-page particle layer of 0007.

## Context

The first effects layer drew particles behind the whole page. Release v2 frames them in a Stream Viewport with origins, lanes, a scoring band, outcome bins, a legend, an inspector, pause and rewind, and a table view. Streamlit replaces page nodes on every rerun, which would destroy that state every second.

## Decision

- Python renders an empty `<div class="idsc-vp-slot" data-scope="...">`. The client module (`viewport.js`) owns the viewport's DOM and state and moves its root element into the newest slot whenever Streamlit re-renders (a `MutationObserver` plus every data tick). If the slot disappears the root is detached and its state kept.
- `fx.py` joins `core.js`, `grid.js`, `viewport.js`, `motion.js` and `main.js` into one inline ES module. The page background keeps only the grid: slow noise-driven luminance waves at up to 15 frames a second, soft pointer parallax and a glow near the viewport when alerts land.
- Every event is sent; nothing is sampled. Up to 60 events a second become particles; above that, events of one tick sharing a lane, bin and origin merge into one cluster particle labelled with its count. Counters count every event.
- Particles are pure functions of time, so Pause freezes the display clock and the rewind slider redraws any moment of the last 10 seconds. Speed scales travel time.
- A pinned event goes back to Python as a component trigger; its probabilities and top occlusion features come back with the next tick.
- Budgets carry over: about 3 ms a frame with adaptive quality (trails go first, then the glow layer and depth parallax), hidden-tab and offscreen pause, Full, Calm and Off modes, and reduced motion (Off by default, which shows the table view).

## Consequences

- Restarting the server is needed to pick up JavaScript changes, as before.
- The viewport depends on `st.components.v2` and a handful of Streamlit test ids; `tests/ui/test_fx_browser.py` watches the important ones.
