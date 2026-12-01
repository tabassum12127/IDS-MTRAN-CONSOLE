# idsc/service (role D)

The engine between sources and storage.

- `settings.py`: one `Settings` dataclass, read from `IDSC_*` environment variables.
- `runner.py`: one worker thread per browser session. Moves due events into a bounded queue (5,000, oldest dropped and counted) and scores batches of up to 64, waiting at most 100 ms. The thread never calls Streamlit.
- `pipeline.py`: scores a batch, stores it and feeds any baseline; builds sources; computes drift rows and the sustained-drift warning.
- `baseline.py`: records normal traffic and sets the threshold to the 99.9th percentile.

Input: a source and a bundle. Output: rows in the store and counters for the KPI strip.

Test: `pytest -q tests/service` (the runner is tested through `run_once`, not the thread).
