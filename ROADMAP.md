# Roadmap

## Now: 0.1.2

0.1.0 covered the eight Dhrithi packets of the specification, from the wire profile to regression cases. 0.1.1 and
0.1.2 keep that scope; 0.1.2 settles open questions 20 to 23. The [changelog](CHANGELOG.md) lists what each
release changed and fixed. Every acceptance ID has a passing
named test: DHR-COMPILE, DHR-WIRE, DHR-BUDGET, DHR-PROVENANCE, DHR-OBS, DHR-SLO, DHR-BIND and DHR-REGRESS. The
cross-package cases INT-QUALITY, INT-GUIDE, INT-PROMISE and INT-RELEASE AC02–AC04 are covered too.
[Traceability](docs/traceability.md) lists each test and what it does not prove.

## Next

| Item | What it adds | Notes |
| --- | --- | --- |
| Runtime adapters and interception conformance | Adapters that let a real agent runtime emit receipts and decision events, plus a conformance suite that checks interception at the enforcement point | Dhrithi itself still enforces nothing; this would turn `exercised` and `complete` from "not assessed" into evidence |
| Importers into other tools' trace models | Convert Dhrithi records (decisions, coverage reports, evidence reports) into the trace and evidence models other tools read | One-way and lossless where possible; each importer is versioned on its own |
| More rule types | Rules beyond the reserved-attempt ceiling: deadlines, token budgets, destination slots, lower bounds | Each needs a new schema major or minor; `dhrithi.contract/1` does not change meaning |
| Manifest signatures | Signed evidence manifests and receipts, verified offline | The verifier joins by digest today; it does not authenticate |
| npm / WASM build | The core compiled to WebAssembly with a JavaScript package | The core has no I/O except the SQLite store; the store would be optional there |
| `dhrithi-core` on crates.io | The Rust core published as its own crate | Today it is built only into the Python wheel |

Smaller open points are listed in [docs/open-questions.md](docs/open-questions.md).

Nothing here is promised until it's released.
