# 0004 Store results in memory per browser session

Status: accepted. Owner: role D.

## Context

On the hosted copy several examiners may open the app at once. They must not see each other's uploads or results. Free hosts have no persistent disk.

## Decision

Each browser session gets its own SQLite database in memory, created with `check_same_thread=False` and guarded by a lock, because the runner thread writes while the page reads. The newest 20,000 events are kept. Setting `IDSC_DB=path` switches to a file for a laptop that should keep results.

One runner per session owns one worker thread, a stop event and a bounded queue of 5,000 events. When the queue is full the oldest events are dropped and counted as "events skipped" on the Live page.

## Consequences

- Viewers are isolated without accounts or logins.
- Results vanish when the browser tab closes, which is the right default for a demonstration.
- Memory is bounded by the retention limit and the queue limit.
