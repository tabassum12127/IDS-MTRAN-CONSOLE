# idsc/streams (role C)

Turns traffic into events.

- `flows.py`: groups packets into connections by their five-part address key and derives duration, bytes each way and the KDD flag (SF, S0, REJ and so on). Services come from a fixed port table.
- `windows.py`: the 2-second and last-255-connection window features.
- `features.py`: finished flows plus window features become `live28` events with hashed addresses.
- `pcap.py`: reads pcap and pcapng files, headers only. `live.py`: tails the capture helper's file or replays a recorded one. `replay.py`: paces labelled rows.
- `privacy.py`: the keyed hash, `h:` plus 12 hex characters.

Imports only `idsc.core.schema` from the project.

Test: `pytest -q tests/streams` (gate C4 is `test_window_roundtrip.py`; it skips until the real dataset is present).
