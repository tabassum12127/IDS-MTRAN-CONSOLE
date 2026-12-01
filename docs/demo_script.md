# Demonstration script (5 minutes)

Before you start: open the hosted URL (or `streamlit run app.py` on the laptop) at least five minutes early so it is awake. Check the status bar does not say DEMO DATA, NOT RESULTS.

| Time | Who | Do | Say |
| --- | --- | --- | --- |
| 0:00 | E | Open the Live page | "IDS-MTran Console runs a trained intrusion detection model on stored, uploaded and live traffic." |
| 0:20 | A | Source Replay, Model lite28, Speed 20x, Start | "These are labelled rows from the test split. Attacks in it were never seen in training, and four types appear only here." |
| 0:50 | E | Point at the KPI strip and the pulse strip | "Coral bars crossed the alert threshold. Ticks and crosses compare each verdict with the true label." |
| 1:20 | B | Alerts page, select a coral row | "These are calibrated probabilities. The bars show which features mattered: we hide each one and measure the drop." |
| 2:00 | B | Model page | "Test metrics with 95% intervals from resampling whole campaigns, the reliability diagram, novelty threshold and ONNX parity. And our honest limits: simulated data, 41% attacks." |
| 2:40 | C | Live page, PCAP upload, a small public capture, Start | "Only headers are read, addresses are hashed before storage, and results are marked UNVALIDATED because there are no true labels." |
| 3:20 | C | On the laptop: Live capture with the helper running, or Recorded session on the hosted copy | "This is our own network, captured passively with permission." |
| 3:50 | D | Drift page, then the terminal with `reports/bench.json` | "Drift tells us when to stop trusting scores. At 50 events per second, 95% are stored within the time in this file." |
| 4:30 | E | Back to Live | "Five roles, one pipeline. Questions welcome." |

## Fallbacks

- **Hosted copy will not load:** switch to the Render URL. If that also fails, use the laptop.
- **No network at all:** the laptop runs everything offline except the hosted step; skip it.
- **Live capture refuses to start:** use Recorded session and say so.
- **Laptop fails:** play the recorded screen capture from the USB stick and talk over it.
- **A question you cannot answer:** say which file holds the answer and offer to show it afterwards. Never guess a number.
