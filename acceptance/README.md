# Acceptance suite

Gherkin scenarios that drive the installed `dhrithi` command, plus a release gate.

- `harness.py` is a byte-identical copy of the shared harness from Ananke Plexus (change it there). It gives every
  scenario a sandbox (its own project folder seeded from `fixtures/projects/default/`, its own `HOME`) and runs
  commands with the target's `bin/` first on `PATH`.
- `conftest.py` adds the one Dhrithi-specific step: `the output names the package version`.
- `capabilities.yaml` lists the capabilities a release must prove. Their IDs are the specification's packet IDs
  (`DHR-COMPILE`, `DHR-WIRE`, `DHR-BUDGET`, `INT-QUALITY`, `INT-RELEASE`) plus `packaging` and `wire-profile`.
  A feature proves a capability with the tag `@cap_<id>` (lower case, dashes as underscores).
- Scenario titles that start with an acceptance ID (`DHR-WIRE-AC03 …`) are picked up by
  `scripts/traceability.py` as evidence for that ID.

## Run

```sh
make acceptance          # against the dev environment
make acceptance-wheel    # build the wheel, install it in a fresh venv, run the suite there,
                         # then run the conformance vectors from a venv holding only the wheel
```

The gate writes `acceptance/report/{acceptance.json,summary.md}`:

- **BLOCK**: a blocker capability fails or has no scenario.
- **CONDITIONAL**: anything else falls short, or the CLI surface coverage is below `surface_target`.
- **PROMOTE**: otherwise.

## Steps

The generic steps are documented in `harness.py`: `Given a fresh project`, `Given the file "…" with content:`,
`When I run "…"`, `When I run:` (multi-line), `Then it succeeds`, `Then the exit code is N`,
`Then the JSON output at "path" equals VALUE`, and others. Assert behaviour (exit codes, JSON paths), never
wording that is free to change.
