# tools (role D)

Scripts run by hand or by CI. Never imported by the app.

- `make_demo_assets.py`: writes the demo dataset, the two demo bundles and the demo replay sample, all marked demo. Refuses to run when the real dataset is present.
- `bench.py`: drives 50 events per second through the real runner thread and writes p50 and p95 event-to-store latency, throughput and peak memory to `reports/bench.json`.
- `smoke.py`: renders every page with Streamlit's AppTest, empty and with data, and fails on any exception. CI runs it in a clean environment built from `requirements.txt` only (gate C8).

- `share.sh`: runs the app on port 8600 with Live capture off and prints a public link through a Cloudflare quick tunnel, so a partner can use this laptop's copy. Needs `cloudflared`. Run it with `./tools/share.sh`; `Ctrl+C` stops both.

Run the Python ones with `python -m tools.<name>`.
