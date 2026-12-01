# 0003 Live capture writes a file that the app tails

Status: accepted. Owner: role C.

## Context

Reading packets from a network interface needs administrator rights. A web app should never run with those rights. The hosted copy cannot see a viewer's network at all.

## Decision

A separate helper, `python -m idsc.capture`, runs with `sudo` on the demonstration laptop. It pipes `tcpdump` (or `dumpcap` on Windows) with a 96-byte snap length into the same parser used for uploads, hashes every address with a local key, and appends one `ids-event/1` JSON line per finished connection. The app's Live capture source reads new complete lines from that file. No compiled capture library is needed.

## Consequences

- The app never runs as administrator, and the helper can be stopped, checked and restarted on its own.
- The same file format records a session for the hosted copy (`sample_data/recorded_session.jsonl`).
- Connections enter the window engine in the order they finish rather than start. This is a known approximation, noted in the code.
