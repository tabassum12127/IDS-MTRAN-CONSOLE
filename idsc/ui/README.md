# idsc/ui (role E)

The four pages and what they share.

- `pages/live.py`, `pages/alerts.py`, `pages/drift.py`, `pages/model.py`: one `render()` each.
- `components.py`: status bar, KPI strip, pulse strip, feed, cards and empty states, as small HTML blocks.
- `charts.py`: Altair charts in the console's colours.
- `theme.py` and `style.css`: the design tokens and the only stylesheet (see `docs/design.md`).
- `copy.py`: every sentence a user reads, in one place.
- `fx/`: the Field and the interface motion. `fx.py` sends each tick's new events (read from the store, normal traffic sampled) to `fx.js`, one vanilla JavaScript file that draws the particle layer and runs every data-driven animation. Python never animates. See `docs/motion.md` and `docs/adr/0007-effects-layer.md`.

Pages read from the store and the runner in `st.session_state`; they never score anything themselves. Every number shown comes from a file under `models/` or `reports/`, or from events scored in this session.

Test: `pytest -q tests/ui`, or `python -m tools.smoke` without pytest. `tests/ui/test_fx_browser.py` drives the effects layer in headless Chromium and skips when Playwright's Chromium is missing. Add `?fxdebug=1` to the address to see frames per second and milliseconds per frame.

After changing `fx/fx.js`, restart Streamlit: the file is read once when the server imports `fx.py`.
