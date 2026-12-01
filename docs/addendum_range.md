# Addendum to the project plan: the Red Team Range

**What it is.** The Red Team Range is a feature inside the IDS-MTran Console. Visitors sign in with a codename, pick an attack from a fixed list of 20 scenarios, and watch whether the model detects it. The admin decides who may join (closed, invite code or open) and can pause everything at once.

**What it does, exactly.** The Range creates labelled connection summaries inside the application: rows of numbers and names, such as "a connection from bot-07 to web-01, service http, flag S0, 0 bytes". It feeds them to the same feature code and the same model the console uses for real data. It never puts attack traffic on any network and never creates packets, payloads or real addresses. The targets are named machines of a fictional office (web-01, mail, ssh-02 and so on).

**Safety boundary.**

1. Records only: numbers and fixed names. No packets, no payload text, no exploit code, no real addresses.
2. The Range code imports no networking or process modules. An automated test checks this on every change.
3. Nobody can type a target, an address or free text. The only free text is a codename of 3 to 16 letters, digits, underscores or hyphens, escaped wherever it is shown.
4. The browser sends only a choice (scenario, target, intensity, duration, stealth). The server checks it against the list and its limits.
5. Every red team page says: "Simulation only. Nothing is sent to any network."
6. The Learn cards are defensive: what each attack is, what it looks like in the data, why it is or is not detected and how to defend against it.
7. No IP addresses are stored. The audit log holds codenames, scenarios, settings and times only.

**Why it exists.** It shows the examiners the model working live on attacks they choose, rather than on a fixed recording. It demonstrates the novelty flag with four attacks the model never saw in training. It makes the limits visible, for example that a sensor that sees only packet headers misses most password-guessing and privilege-escalation attacks. And it is a teaching tool: each run ends with a plain explanation of why the attack was caught or missed.

**What it is not.** Range results are not evidence of real-world accuracy. The simulator uses the same behaviour definitions as the training data, so its detection rates are upper bounds. Range events are labelled SIMULATED and are excluded from every accuracy figure the project reports.
