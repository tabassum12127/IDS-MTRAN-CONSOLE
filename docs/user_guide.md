# User guide

How to use IDS-MTran Console. No knowledge of the code is needed.

## Words used on the pages

- **Event:** one network connection, from its first packet to its last, described by up to 41 numbers called features.
- **Attack score:** 1 minus the model's probability that the event is normal. 0 means surely normal; 1 means surely an attack.
- **Alert threshold:** events with an attack score at or above it raise an alert. It starts at 0.5; recording a baseline sets it for your network.
- **Unfamiliar:** the model's top probability is unusually low, so the event does not look like anything it learned. At most 5% of known validation records get this flag.
- **UNVALIDATED:** the event came from a capture, so there is no true label to check the model against. These events never show an accuracy figure.
- **PSI (population stability index):** how far a feature's recent values have moved from a reference. Below 0.1 is stable, above 0.25 is a major change.
- **Bundle:** one trained model with everything needed to run it. `full41` uses all 41 features; `lite28` uses the 28 that packet headers can give.

## The status bar

Always at the top: the source in use, the model bundle and its version, and whether the runner is idle, running, stopped or finished. A coral DEMO DATA, NOT RESULTS tag means a demo bundle is loaded and every number is a placeholder.

Beside the run state sit the Effects control and a short legend for the moving dots behind the pages. Each dot is one scored event: it enters in its destination's lane, takes its class colour at the faint scoring line and, if it is an alert, arcs to the Alerts counter. "normal sampled" means busy normal traffic is drawn in part; alerts, unfamiliar flags and attacks are always drawn. While nothing runs the dots are ambient and the legend says so. Choose Calm for fewer dots or Off for a still grid; Auto picks Off when your system asks for reduced motion. If the bar says "Effects limited", the browser blocked the effects and the pages work as normal.

## Live

1. Choose a **Source**:
   - Replay plays labelled test rows at their original pace. Pick `lite28` or `full41` under **Model**.
   - PCAP upload reads a capture file up to 50 MB and 500,000 packets. Only headers are read and addresses are hashed.
   - Recorded session replays a live capture the team recorded earlier.
   - Live capture reads from the capture helper. It only works on the demonstration laptop, and you must tick "I own this network or have written permission to monitor it" first.
2. Set the **Speed** (1x to 100x). Long quiet gaps in the data are shortened to 2 seconds.
3. Press **Start**. **Stop** ends the run; the results stay.
4. Read the page from top to bottom:
   - The KPI strip counts events scored, events per second, alerts, unfamiliar flags, median model latency and events skipped. Events are skipped only when the machine cannot keep up; the count is never hidden.
   - The pulse strip shows the attack score of the last 300 events. Teal bars are below the alert threshold, coral bars at or above it, and the dashed line is the threshold.
   - The feed lists the newest 50 events, newest first: time, source, predicted class, attack score and, for replay, a tick or cross against the true label.
5. **Settings** holds the alert threshold and baseline recording. To record a baseline, start a source of normal traffic, press Start baseline recording, wait until the bar is full, then press Finish baseline.

## Alerts

Every event that raised an alert or was flagged unfamiliar. Filter by class, unfamiliar only or verdict. Select a row to open its detail:

- calibrated probability for each class
- the five features that mattered most, found by hiding each one in turn, with one sentence in plain English
- Confirm or False positive, which records your verdict

**Export verdicts** downloads `analyst_feedback.csv` with every verdict and the event's features, for retraining later.

## Drift

The ten features whose recent values have moved most, compared with the training data and, once recorded, your baseline. A warning appears when the largest PSI stays above 0.25 for the sustain period (30 minutes by default; set 1 minute for a demonstration).

## Model

Pick a bundle (stop the source first). The page shows the model card, test metrics with 95% intervals, recall for each class, the confusion matrix, the reliability diagram (dots on the dashed line mean the probabilities are honest), the novelty threshold, export parity, explanation fidelity, a comparison with two baseline methods and the honest limits.


## Signing in

Choose Admin (username and password), Red team (codename, plus the range code when the Range is invite only) or Viewer (read-only, if the team turned it on). Sign-ins last until you press Log out, close or refresh the tab, or stay idle for two hours.

## The Stream Viewport

On Live, Range Control and the Range Console. Each particle is one scored event: it starts at its origin chip (a source, a red teamer or Background), runs along the lane of its destination, takes its class colour at the scoring band and lands in an outcome bin. Ringed dots are attacks, a dashed halo means unfamiliar, a large dot labelled x37 is a cluster of 37 events (used above 60 events a second). Counters always count every event.

- Hover (mouse) or tap a particle to read it; click to pin a card with its probabilities and top features.
- Pause freezes the stream and shows a rewind slider for the last 10 seconds.
- 0.5x, 1x and 2x change how fast particles travel.
- The class chips and the origin chips hide or show particles; counters keep counting.
- Table lists the same events as rows; with effects Off it is shown automatically.
- Fullscreen fills the screen; add `?present=1` to the address for projector mode.

## Range Control (admin)

Who may join (Closed, Invite code, Open), the range code, caps, the office background rate, the simulated clock and the sensor (headers only, or network and host). Pause range is the kill switch. The players table and the audit log show who did what. Simulator check lists the detection rate of every scenario run headless.

## Range Console (red team)

Pick one of the 20 attacks, read its card, choose target, intensity, duration and stealth, press Launch. While it runs you see your own events, a progress ring and counters (sent, detected, evaded, unfamiliar). Afterwards a report explains why it was caught or missed and suggests what to try next. Simulation only: nothing is sent to any network.

## Learn and About

Learn has one defensive card per attack. About explains the whole project for any visitor.
