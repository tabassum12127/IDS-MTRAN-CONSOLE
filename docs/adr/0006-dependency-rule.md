# 0006 Enforce a dependency rule between packages

Status: accepted. Owner: role B, enforced by role D.

## Context

Five people work in parallel. Without rules, packages start importing each other in circles and nobody can change their own part safely.

## Decision

| Package | May import from the project |
| --- | --- |
| `idsc/core` | nothing |
| `idsc/data`, `idsc/streams` | `idsc.core.schema` only |
| `idsc/capture` | `core`, `streams` |
| `idsc/store` | `core`, `data`, `streams` |
| `idsc/service` | `core`, `data`, `streams`, `store` |
| `idsc/ui` | `core`, `service`, `store` |
| `training` | `core`, `data`, `evaluation.metrics` |
| `evaluation` | `core`, `data` |
| `app.py` | `core`, `service`, `store`, `ui` |

`tests/test_architecture.py` reads every import with Python's `ast` module and fails the build on any violation. The app never imports `training`.

Two edges were added during the build and are recorded here: `service` imports `store` (the pipeline writes results), and `training` imports `evaluation.metrics` (so a bundle's `metrics.json` and `reports/metrics.json` use the same code).

## Consequences

- Each role can change its package knowing exactly who depends on it.
- The hosted app never pulls in PyTorch by accident.
- Adding an edge is a deliberate decision: change the table here and in the test together.
