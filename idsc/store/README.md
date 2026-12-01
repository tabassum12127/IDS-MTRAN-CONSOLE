# idsc/store (role D)

`sqlite.py`: the result store. In memory per browser session by default, or a file when `IDSC_DB` is set. Safe to write from the runner thread while a page reads, using `check_same_thread=False` and a lock.

- keeps the newest 20,000 events
- returns recent events, alerts, features for drift and latencies for the benchmark
- records analyst verdicts and exports them as `analyst_feedback.csv`

Input: events and predictions. Output: rows for the pages.

Test: `pytest -q tests/store`.
