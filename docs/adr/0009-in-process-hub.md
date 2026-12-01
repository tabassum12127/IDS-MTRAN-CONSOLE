# 0009 One in-process Range hub per server, one scheduler thread

Status: accepted. Owner: role D.

## Context

Many browser sessions (an admin on a laptop, red teamers on phones) must see one shared Range. Free hosting gives one small process; a separate API service would double the deployables and the cost.

## Decision

- `idsc/service/range_hub.py` holds the Range: players, campaigns, caps, the audit log and a 20,000-event ring buffer (an in-memory `Store`). `idsc/ui/access.range_hub()` creates it once per process with `st.cache_resource`, which Streamlit 1.67 shares across sessions (checked with two browser tabs).
- One daemon thread ticks about ten times a second. Each tick advances every campaign and the office background, runs the summaries through the shared window engine, scores them in batches of 64 and stores them. The thread never calls Streamlit. Pages read with a cursor (`events_since`) inside fragments.
- It sleeps when no campaign runs and no admin page polled in the last 15 seconds.
- Every hub action begins with `auth.require(actor, roles)`. A red teamer only ever receives their own events.
- Caps: 25 players (10 minute idle timeout), 2 campaigns each, intensity 1 to 5 (2, 5, 10, 20, 40 events a second), 10 to 60 seconds with a 5 second cooldown, and 200 scored events a second shared in proportion. Above the cap every campaign is scaled by the same factor and the pages say "range busy: intensity reduced" with a skipped count.
- `service` may import `range` and `auth`, and `evaluation` may import `service` and `auth` so `evaluation/range_report.py` can drive the hub headless. `tests/test_architecture.py` encodes both.

## Consequences

- One deployable and one process. The app must run as a single instance: a second instance would hold a second, separate Range.
- State lives in memory and resets when the host sleeps or redeploys.
