# 0013 An optional meta object on ids-event/1, and source kind range

Status: accepted. Owner: role D.

## Context

Range events need to say which player and scenario made them, which target role they aimed at and what clock scale was in force, without breaking any reader of `ids-event/1`.

## Decision

- The change is additive and keeps the schema string `ids-event/1`. `source.kind` gains `range`. `Event` gains an optional `meta` object that may hold only `attacker`, `scenario`, `target` and `sim_scale`; `Event.from_json` refuses any other key. Events without `meta` serialise exactly as before.
- The store gains a `meta` column. A file store written by version 1 is migrated with `ALTER TABLE` on open.
- Range events are labelled with their true family but never reach a baseline recording, the drift reference or any accuracy figure: `BaselineRecorder.add` and the runner's agreement count skip `source.kind == "range"`, and the Range writes to its own ring buffer, not to a session store.

## Consequences

- Old recorded sessions and capture files still load.
- `tests/service/test_range_hub.py` checks that Range events never shape a baseline.
