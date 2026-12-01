"""Every user-facing sentence in one place, in British English."""

DEMO = "DEMO DATA, NOT RESULTS"
SOURCES = {
    "replay": "Replay",
    "pcap": "PCAP upload",
    "recorded": "Recorded session",
    "live": "Live capture",
}
SOURCE_HELP = {
    "replay": "Labelled IDS-Synth rows from the test split, played at their original pace.",
    "pcap": "A packet capture file. Only headers are read; addresses are hashed.",
    "recorded": "A live capture recorded earlier on the team's own network.",
    "live": "Events from the capture helper running on this laptop.",
}
PERMISSION = "I own this network or have written permission to monitor it"
HOSTED_LIVE = (
    "Live capture only works on the demonstration laptop: a hosted copy cannot see your "
    "network. Choose Recorded session to replay genuine live data captured earlier."
)
LIVE_HOWTO = "Start the capture helper in a terminal, then press Start here:"
NO_RECORDING = (
    "No recorded session yet. Record one on your own network (docs/development.md) and "
    "commit it as sample_data/recorded_session.jsonl."
)
FEED_EMPTY = ("No events yet", "Pick a source above and press Start.")
ALERTS_EMPTY = (
    "No alerts yet",
    "Start a source on the Live page. Events appear here once their attack score crosses "
    "the alert threshold or the model finds them unfamiliar.",
)
DRIFT_EMPTY = (
    "Not enough traffic yet",
    "Drift needs at least 200 scored events. Start a source on the Live page.",
)
UNVALIDATED = "UNVALIDATED"
FX_LIMITED = "Effects limited"
DRIFT_CARD = (
    "Drift means the traffic the model sees has moved away from the traffic it learned from. "
    "For each feature, the population stability index (PSI) compares recent values with a "
    "reference. Below 0.1 the feature is stable. Above 0.25 it has changed a lot, and the "
    "model's scores deserve less trust until it is retrained or a new baseline is recorded."
)
LIMITS = [
    "Trained and tested on IDS-Synth, a simulated office network, not real traffic.",
    "Attacks are 41% of IDS-Synth rows against well under 1% on real networks, so these "
    "scores must never be compared with NSL-KDD scores.",
    "Live and PCAP results have no true labels. They are unvalidated and show no accuracy.",
    "lite28 cannot see the 13 content features, so it is weaker on r2l and u2r attacks.",
]
DEMO_LIMIT = "This bundle holds demo weights trained on random demo data. Every number on this page is a placeholder."

SIMULATION_ONLY = "Simulation only. Nothing is sent to any network."
SIMULATED = "SIMULATED"

# Glossary help, shown as native help text next to technical terms.
GLOSSARY = {
    "PSI": "Population stability index: how far a feature's recent values have moved from a reference. Below 0.1 stable, above 0.25 a major change.",
    "novelty": "1 minus the model's top class probability. High novelty means the model is unsure; above the threshold the event is flagged unfamiliar.",
    "calibration": "Whether the model's confidence matches how often it is right. Temperature scaling divides the scores by one number fitted on validation data.",
    "occlusion": "Hide one feature at a time (set it to a typical value) and measure how much the predicted class loses. The biggest drops explain the decision.",
    "window feature": "A count or rate over recent connections: the last 2 seconds, or the last 255 connections to the same host. Floods and scans show up here.",
    "held-out attack": "An attack type kept out of training and validation, so the test shows how the model copes with something new.",
    "attack score": "1 minus the probability of normal. At or above the alert threshold, the event raises an alert.",
    "macro F1": "The F1 score averaged over the five classes, so rare classes count as much as common ones.",
}

# "About this page" cards: purpose, how to read it, the legend and one worked example.
ABOUT = {
    "live": (
        "Watch scored events arrive from one source and see which ones the model flags.",
        "Pick a source and press Start. The Stream Viewport shows every event travelling from its source, along a lane for its destination, through the scoring band, into one of six outcome bins. The KPI strip and pulse strip summarise the same stream.",
        "Colour and shape mark the class: small teal dots are normal; dots with a ring are attacks; a halo means unfamiliar; a large dot with a number is a cluster of events. Each bin names its class.",
        "Replay at 10x: a burst of orange ringed dots heats one lane and lands in the DoS bin. The Alerts counter rises as the alert dots fly to it.",
    ),
    "alerts": (
        "Review events the model alerted on or found unfamiliar, and record a verdict.",
        "Filter on the left, select a row, and read the explanation on the right. The bars show how much the prediction drops when each feature is hidden.",
        "Class pills always carry the class name. A coral bar crosses the alert threshold.",
        "A probe with a large drop for diff_srv_rate was flagged because one source touched many services on one host in two seconds.",
    ),
    "drift": (
        "Check whether the traffic still looks like the traffic the model learned from.",
        "Each row is a feature. The bar is its PSI against the training data and, after you record one, against your own baseline.",
        "Dashed lines mark 0.1 (stable below) and 0.25 (major change above).",
        "A PSI of 0.4 for count means the number of connections per host in two seconds has changed a lot, so scores deserve less trust.",
    ),
    "model": (
        "See how good the model is, measured on the held-out test split, with honest limits.",
        "Every number comes from a file under models/ or reports/. Intervals come from resampling whole attack campaigns, so they reflect campaign-to-campaign variation.",
        "Bars and charts use the class colours with names. The reliability diagram's dashed line is perfect calibration.",
        "A macro F1 of 0.90 with an interval of 0.87 to 0.92 means another set of campaigns would most likely score in that range.",
    ),
    "range_control": (
        "Run the Red Team Range: who may join, how much load it takes, and what everyone is doing.",
        "The status row shows attackers online, campaigns, events per second and capacity. Settings change the access mode, caps and the simulated clock. The table lists campaigns and their detection rates.",
        "In the viewport each origin chip is a red teamer or the office background; lanes are the Sandbox Office hosts.",
        "Set the mode to Invite code, show the code on the projector, and a phone joins as a red teamer. Its first SYN flood heats the web-01 lane within a second.",
    ),
    "range_console": (
        "Launch simulated attacks on the Sandbox Office and see whether the model catches them.",
        "Pick an attack, read its card, set intensity, duration and stealth, then Launch. Your own events stream through the viewport; the report afterwards explains why they were caught or missed.",
        "Four attacks are marked Unseen by the model: they test the novelty flag. Ringed dots are your attack events; teal dots are normal office traffic near your target.",
        "A port scan at high stealth sends one probe every few seconds, so the window features stay calm and many probes are missed. Try it after a fast scan and compare.",
    ),
    "learn": (
        "Understand each attack in the catalogue from the defender's side.",
        "Each card says what the attack is, its footprint in the data, why detection works or fails, and how to defend against it.",
        "Families: DoS, Probe, R2L (remote to local) and U2R (user to root). Unseen attacks are marked.",
        "Credential guessing hides in content features, so the header-only sensor misses it while the network and host sensor catches it.",
    ),
    "about": (
        "Read what this project is, how it works and what its results honestly mean.",
        "Sections run from the problem through the approach, the model, the data, the evaluation and the Range.",
        "Diagrams label every part in words.",
        "Start with the pipeline diagram: packets or records become features, the model scores them, and the console explains the result.",
    ),
}
