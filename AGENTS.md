# Working in Dhrithi

## Boundaries (non-negotiable)

- Never read, print, copy or commit `.env`. Stage named paths only; never `git add -A` or `git add .`.
- No push, tag, pull request or publish without the owner's go-ahead.
- Every rule lives in `crates/dhrithi-core`. The Python package converts types and raises errors; it decides nothing.
- Reason codes are a public contract: never rename or reuse one. Add a new code instead.
- Do not name third-party runtime products or outside individuals anywhere in the repo; write "an agent runtime"
  or "a runtime adapter". `tests/test_packaging.py` checks this.
- No speed claim without a committed measurement in `benchmarks/`.

## Work discipline

- Failing test first, through the public entry point (Python API, CLI or the conformance adapter), then the fix.
- Each acceptance criterion has a named test and a row in `scripts/traceability.py`, saying what the test does
  not prove.
- Store changes go through a new entry at the end of `MIGRATIONS` in `crates/dhrithi-core/src/store/sqlite.rs`;
  never edit a shipped migration.

## Commands

```bash
make install            # uv sync: dev tools plus the extension (maturin, editable)
make verify             # the full local gate
make acceptance-wheel   # Gherkin capabilities against the built wheel, then wheel-only conformance
make conformance-spec   # the specification's own runner, four suites (needs SPEC_VAULT)
make dist               # host wheel + sdist;  make dist-linux: manylinux2014 x86_64 + aarch64 via zig
make scan               # distribution scan of the host wheel and sdist
make bench              # benchmarks/results.json and RESULTS.md
```

`acceptance/harness.py`, `scripts/scan_dist.py` and `scripts/prepush_scan.py` are byte-identical copies from
Ananke Plexus. Change them there.
