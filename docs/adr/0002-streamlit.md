# 0002 Build one Streamlit app

Status: accepted. Owner: role E.

## Context

Five students with mixed experience have six weeks. Everyone writes Python; few write JavaScript. The app needs free public hosting, live-updating pages and charts.

## Decision

One Streamlit application (`app.py`) with four pages in top navigation. Pages refresh only their live parts with `st.fragment(run_every=...)`. Charts use Altair, which ships with Streamlit. Custom styling lives in one CSS file with few Streamlit selectors.

## Consequences

- One language for the whole team, and free hosting on Streamlit Community Cloud.
- Streamlit reruns scripts on every interaction, so long work must live outside the page: the runner thread (ADR 0004) does the scoring and pages only read results.
- Streamlit's internal HTML changes between versions, so custom CSS is kept small and the version is pinned in `requirements.txt`.
- `st.html` strips inline SVG, so the pulse strip is drawn with plain elements.
