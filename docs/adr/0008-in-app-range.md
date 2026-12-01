# 0008 The Red Team Range creates labelled records inside the app, never traffic

Status: accepted. Owner: role C.

## Context

The first build forbade generating attack traffic of any kind. Release v2 adds a Red Team Range where visitors launch attacks and watch the model respond. The rule is replaced by a sharper one: the project never puts attack traffic on any network and never creates packets, payloads or real addresses. Inside the application only, the Range creates labelled connection summaries (rows of numbers and names) from a closed list of scenarios.

## Decision

- Players never send events or free text. They send a request (scenario, target role, intensity, duration, stealth). `idsc/range/catalogue.py` accepts it only if every field is a catalogue value.
- The catalogue is exactly the 20 IDS-Synth scenarios. The behaviours are ported from `reference/ids_synth/generate_realistic_ids_dataset.py` with the same distributions.
- Targets are named virtual hosts of a fictional Sandbox Office (`idsc/range/sandbox.py`). There are no addresses anywhere in the Range.
- `idsc/range/` imports only `idsc.core.schema` from the project and no networking, process or file modules. `tests/range/test_safety.py` enforces this by reading the code with `ast`, and checks that summaries hold only numbers and catalogue names.
- Learn cards are defensive: what the attack is, its footprint in the data, why detection works or fails and how to defend.
- The only free text is the codename (`^[A-Za-z0-9_-]{3,16}$`), escaped wherever it is shown. The audit log holds codenames, scenarios, settings and times; no addresses are stored.

## Consequences

- Nothing the Range does can reach a network, and detection can be scored because every record has a true label.
- Range results share behaviour definitions with the training data, so they are upper bounds, labelled SIMULATED and excluded from every reported accuracy figure.
