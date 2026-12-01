# idsc/data (role A)

Loads IDS-Synth and keeps its splits apart.

- `loader.py`: reads `reference/ids_synth/ids_synth.csv`, checks the columns, normalises split names and returns the train, validation and test frames. Falls back to the demo stand-in in `data_cache/` when the real file is absent.
- `sample.py`: builds `sample_data/replay_sample.csv` (at most 8,000 rows) from contiguous time slices around each test campaign, novel campaigns first. Run `python -m idsc.data.sample`.
- `demo.py`: the demo stand-in, random values with random labels, used only until the real data arrives.

Imports only `idsc.core.schema` from the project.

Test: `pytest -q tests/data`.
