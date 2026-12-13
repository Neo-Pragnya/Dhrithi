# Benchmark results

Measured by `make bench` (`benchmarks/bench.py`); medians of several runs, in microseconds.
Machine: macOS-27.2.1-arm64-arm-64bit (arm64), Python 3.12.11, dhrithi 0.1.0, release (maturin develop --release).

- **reference**: the specification's pure-Python function (`Lab/check_specs.py`).
- **dhrithi API**: the same operation through the public Python API, including the JSON bridge.
- **Rust core only**: the core crate alone (`cargo run --release -p dhrithi-core --example bench`).

The work differs: Dhrithi also runs the strict reader and full closed-schema validation and builds
a complete report; on import it validates every event and classifies it in a store. The reference
functions check only what their vectors need.

| Operation | Unit | Reference (µs) | dhrithi API (µs) | Rust core only (µs) | API speed-up |
|---|---|---:|---:|---:|---:|
| canonicalize + digest, fixture bundle (1 rule) | per call | 4.10 | 2.26 | 2.25 | 1.82x |
| canonicalize + digest, 1000-rule bundle | per call | 1,564.6 | 1,061.0 | 1,170.6 | 1.47x |
| coverage, fixture bundle + receipt (R01) | per call | 4.99 | 12.58 | 2.77 | 0.40x |
| coverage, 1000-rule bundle + receipt | per call | 1,933.9 | 3,978.6 | 1,629.0 | 0.49x |
| import 10,000 events (8,000 distinct), in memory | per batch | 60,714.0 | 95,547.9 | 61,601.4 | 0.64x |
| import 10,000 events into the SQLite store (synchronous=FULL, one transaction per event) | per batch | — | 580,587.4 | — | — |

## Findings

- Through the Python API, Dhrithi is **slower** than the reference in 3 of 5 compared operations (speed-up below 1x). The JSON-text bridge (serialize in Python, parse strictly in Rust, serialize the report, parse it again in Python) costs more than the work itself.
- The Rust core alone is also slower than the reference for: import 10,000 events (8,000 distinct), in memory. The reference's canonical form comes from CPython's C-implemented `json.dumps`; the core additionally runs the strict reader and closed-schema validation on every call.
- These rows time one call per record from Python objects. The bytes-in and batch entry points, which cross into Rust once, are faster than the reference; they are measured in `ledger-RESULTS.md`. Rust was chosen for the strict reader, one implementation behind every binding, and the store's correctness under concurrency (see `docs/adr/0001-rust-core.md`).
- The SQLite figure is dominated by one durable (`synchronous=FULL`) transaction per event; the batch import (`record_events`) is measured in `ledger-RESULTS.md`.
