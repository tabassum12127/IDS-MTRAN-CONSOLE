# idsc/capture (role C)

The passive capture helper, run separately from the app:

```bash
sudo .venv/bin/python -m idsc.capture --iface en0 --seconds 900 --out live/events.jsonl --i-have-permission
```

It runs `tcpdump` (or `dumpcap` on Windows) with a 96-byte snap length so only headers are captured, feeds the packets through `idsc/streams`, hashes every address and writes one `ids-event/1` JSON line per connection. It refuses to start without `--i-have-permission` and explains missing administrator rights in plain words.

Input: a network interface. Output: a JSON Lines file the Live capture source tails.

Test: the parsing it relies on is covered by `pytest -q tests/streams`. Capturing itself needs administrator rights, so it is tested by hand (docs/development.md).
