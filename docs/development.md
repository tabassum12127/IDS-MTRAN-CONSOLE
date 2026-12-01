# Development notes

Everything here is optional. The app is already trained and ready to publish; see [HOW_TO_SETUP.md](../HOW_TO_SETUP.md) for that. These notes are for running the tests, retraining the model and using live data.

All commands run in the project folder with the virtual environment active (`source .venv/bin/activate`).

## Tests and checks

```bash
pip install -r requirements-dev.txt
python -m playwright install chromium
```

```bash
pytest -q
```

```bash
ruff check . && ruff format --check .
```

Success: no failures and `All checks passed!`. Tests that need the IDS-Synth dataset or Chromium skip themselves when those are missing.

```bash
python -m tools.smoke
```

Renders every page, empty and with data, and prints `ok` for each.

## The dataset

Training, evaluation and the dataset tests need IDS-Synth. Put `ids_synth.csv`, `metadata.json`, `README.md` and `generate_realistic_ids_dataset.py` in `reference/ids_synth/`. The whole `reference/` folder is git-ignored and never goes into the repository. The app itself never needs it.

## Retrain the model

The shipped bundles are `models/full41-1.0.0` and `models/lite28-1.0.0`. Retraining takes about three hours on an M-series Mac and about 2 GB of free disk.

```bash
pip install -r requirements-train.txt
```

```bash
caffeinate -i python -m evaluation.sanity
```

```bash
caffeinate -i python -m training.search
```

```bash
caffeinate -i python -m training.finalise
```

```bash
python -m evaluation.explanation_fidelity --bundle models/lite28-1.0.0
```

```bash
python -m evaluation.range_report --runs 3
```

```bash
python -m tools.bench --rate 50 --seconds 30
```

The search writes its progress to `training/runs/` (git-ignored) and can be restarted: finished runs are skipped. `training.finalise` is the only step that reads the test split; it exports the bundles and rewrites `reports/metrics.json`, `reports/novelty.json` and `reports/REPORT.md`. The protocol is recorded in `reports/search.json`.

The demo bundles (`models/*-demo`) stay in place: the tests use them, and the app always prefers a bundle that is not a demo.

## Replay sample

The hosted app replays `sample_data/replay_sample.csv`, a slice of the real test split. To rebuild it from the dataset:

```bash
python -m idsc.data.sample
```

## PCAP upload with a public capture

Why: shows the feature engine works on real packet headers, not only on the dataset.

Only use captures you are allowed to use. Never commit capture files to the repository; they can contain other people's data.

- [ ] Pick a small capture (the upload limit is 50 MB and 500,000 packets):
  - The Wireshark sample captures page (wiki.wireshark.org/SampleCaptures) has many small files. Check the note beside each file.
  - The CTU-13 dataset from the Stratosphere Laboratory, Czech Technical University (stratosphereips.org, datasets) contains botnet captures for research. Read and follow its licence and citation request (García et al., 2014). Its files are large, so cut one down with Wireshark's `editcap`: `editcap -c 400000 big.pcap small.pcap`.
  - The Suricata project's test suite (GitHub, OISF/suricata-verify) holds many tiny captures. Check its licence file.
- [ ] In the app: Source, PCAP upload, choose the file, press Start. A progress bar shows while headers are read.
  Success: a message such as `12,345 packets read, 678 connections found`, then events in the feed marked PCAP and UNVALIDATED. No accuracy figure is shown, because uploaded traffic has no true labels.

## Live capture on macOS

Why: the demonstration shows the model on the team's own traffic. Capture is passive (it only listens), reads headers only (96 bytes per packet, so payloads are never captured) and replaces every address with a keyed hash before anything is written.

Only capture on a network you own or have written permission to monitor. A university network usually needs written permission from IT services; a phone hotspot or home router you control is simpler.

- [ ] Find your network interface name:

  ```bash
  networksetup -listallhardwareports
  ```

  Wi-Fi is usually `en0`.

- [ ] Create the output folder as yourself, so the app can read what the helper writes:

  ```bash
  mkdir -p live
  ```

- [ ] Start the capture helper in one Terminal window. `sudo` is needed because macOS only lets administrators read from a network interface; it asks for your Mac password.

  ```bash
  sudo .venv/bin/python -m idsc.capture --iface en0 --seconds 900 --out live/events.jsonl --i-have-permission
  ```

  Success: `Capturing headers on en0 for 900 s into live/events.jsonl`. If it says it needs administrator rights, you left out `sudo`. If it says tcpdump was not found, run `which tcpdump`; it ships with macOS at `/usr/sbin/tcpdump`.

- [ ] In the app (second Terminal, `streamlit run app.py`): Source, Live capture, tick "I own this network or have written permission to monitor it", press Start. Browse a few web pages; events appear marked LIVE and UNVALIDATED.
- [ ] **Record a 15-minute baseline.** With live capture running, open Settings on the Live page, leave the length at 15 minutes and press Start baseline recording. Use the network normally. When the bar reaches 100%, press Finish baseline.
  Why: the alert threshold becomes the 99.9th percentile of the attack scores of your own normal traffic, instead of a guess. If the app warns that the baseline already contained alerts, something unusual happened during recording; record again.
- [ ] **Record the session the hosted copy will replay.** Stop the app's live source, then run the helper for 15 minutes straight into `sample_data/`:

  ```bash
  sudo .venv/bin/python -m idsc.capture --iface en0 --seconds 900 --out sample_data/recorded_session.jsonl --i-have-permission
  sudo chown $USER sample_data/recorded_session.jsonl
  ```

  Open the file in VS Code and check every `src` and `dst` starts with `h:`. Commit it. The hosted copy can then show genuine live data under Source, Recorded session.

- [ ] Keep `.idsc_key` (the hashing key, created on first use) out of git. It is already in `.gitignore`. Anyone with the key and a guess at an address could check the guess, so do not share it.
