# 0011 A slow-motion simulated clock, and thinning to natural rates

Status: accepted. Owner: role C.

## Context

Window features count connections in the last 2 seconds and the last 255 to a host. Real floods run at hundreds of connections a second, while the Range can only show and score a few dozen a second per player. Slow attacks (privilege escalation, one session every couple of minutes) have the opposite problem: shown at a watchable rate they would look like a flood.

## Decision

- One global scale (default 10, admin range 1 to 30) makes simulated time run slower than wall time: one simulated second lasts `scale` wall seconds. Intensity 5 (40 events a wall second) then means 400 connections a simulated second, the median flood rate in IDS-Synth. The scale is stored in each event's `meta`.
- Each stream has a natural rate taken from the generator. A campaign shown no faster than its natural rate is remembered whole by the window engine. One shown faster is scored as if it had run at its natural rate all along: its own last 255 connections, re-timed at natural spacing, are passed to `WindowEngine.peek()` and it is not remembered, so it does not distort other streams.
- Normal office sessions are remembered with the probability that keeps the remembered stream at the natural rate measured in IDS-Synth (1.4 connections a simulated second). Sessions that are not remembered still see their own earlier connections.
- At start the windows are filled with eight simulated hours of normal traffic, so host histories look like the training data's.
- `tests/range/test_distribution.py` runs every scenario with campaigns the size of the dataset's median campaign and checks that the median of ten window features lies inside IDS-Synth's 5th to 95th percentile for that scenario. All 20 pass.

## Consequences

- Range window features follow the training distribution, so detection in the Range means something, as an upper bound.
- The thinning is an approximation and is explained here rather than hidden. Very low intensities weaken floods on purpose; that is the stealth lesson.
