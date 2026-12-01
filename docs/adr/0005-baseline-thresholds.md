# 0005 Set the alert threshold from a recorded baseline

Status: accepted. Owner: role B.

## Context

A model trained on IDS-Synth, where 41% of rows are attacks, is tuned for a far higher attack rate than any real network. A fixed threshold of 0.5 on the attack score would raise too many alerts on ordinary traffic.

## Decision

The attack score is 1 minus the calibrated probability of `normal`. The threshold starts at 0.5. On the Live page the user can record a baseline of normal traffic (default 15 minutes, at least 200 records). The threshold then becomes the 99.9th percentile of the baseline's attack scores. If the baseline already contained events above the old threshold, the page warns that the baseline may not have been normal.

The baseline also stores per-feature reference bins, so the Drift page can compare recent traffic with the user's own network as well as with the training data.

## Consequences

- Alerts adapt to the network where the app runs, instead of to the dataset.
- A baseline recorded during an attack would hide that attack; the warning and the instruction to record on normal traffic address this.
