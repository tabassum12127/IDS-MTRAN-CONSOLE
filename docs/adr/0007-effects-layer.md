# 0007 Draw the Field and interface motion in one client module

Status: accepted. Owner: role E.

## Context

The interface upgrade adds an ambient particle layer (the Field) and motion for numbers, rows, bars and panels. Streamlit runs Python on the server and replaces page nodes on every rerun, so Python cannot animate, and anything mounted inside a page is rebuilt each second by the fragments. The layer must survive reruns and page changes, never slow the pipeline and degrade honestly where scripts are blocked.

Two mechanisms were checked against the installed Streamlit 1.67: a zero-height `components.html` iframe that reaches into the parent document, and the inline component API `st.components.v2.component`, whose JavaScript runs in the app page itself (no iframe).

## Decision

- Use `st.components.v2.component("idsc_fx", js=fx.js, isolate_styles=False)`. It needs no access to a parent frame, so it also works where hosts isolate iframes.
- `idsc/ui/fx/fx.js` is one vanilla ES2020 file with no dependencies. Its default export runs on every fragment tick; everything else installs once behind a global guard (`window.__idscFx`) and owns the canvases, the frame loop and one `MutationObserver`.
- `idsc/ui/fx/fx.py` mounts it from a one-second fragment in `app.py`, inside the status bar container, so it is present on every page. It reads new events with `Store.since`, samples normal traffic to 30 a second and passes a small JSON payload. The worker thread never touches it.
- DOM motion never relies on CSS keyed to new elements. Python marks values with `data-fx-*` attributes; the observer remembers the last value per id and animates from it on the new node. Persistent nodes (the pulse canvas, the Effects control, the selector thumbs) are moved into Streamlit's newest nodes before the browser paints.
- If the module cannot install, the page keeps a CSS grid and the status bar says "Effects limited". `fx.mount` never raises.

## Consequences

- One JavaScript file and one CSS file; no build step, no CDN, no new Python dependency. It works offline.
- `fx.js` is read when `fx.py` is imported, so a running server must be restarted to pick up changes to it.
- The layer depends on a few Streamlit test ids and key classes (`stMainBlockContainer`, `stButtonGroup`, `st-key-*`). A Streamlit upgrade can quietly switch off a single effect; `tests/ui/test_fx_browser.py` catches the important ones.
- Particles trail the counters by about three seconds, because each travels to the scoring line before it is tinted. The counters remain the truth.
