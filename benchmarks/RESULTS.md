# Benchmark results

Measured by `make bench` (`benchmarks/bench.py`); medians of several runs, in microseconds.
Machine: macOS-27.2.1-arm64-arm-64bit (arm64), Python 3.12.11, dhrithi 0.1.1, release (maturin develop --release).

- **reference**: the specification's pure-Python function (`Lab/check_specs.py`).
- **dhrithi API**: the same operation through the public Python API, including the JSON bridge.
- **Rust core only**: the core crate alone (`cargo run --release -p dhrithi-core --example bench`).

The work differs: Dhrithi also runs the strict reader and full closed-schema validation and builds
a complete report; on import it validates every event and classifies it in a store. The reference
functions check only what their vectors need.

| Operation | Unit | Reference (µs) | dhrithi API (µs) | Rust core only (µs) | API speed-up |
|---|---|---:|---:|---:|---:|
| canonicalize + digest, fixture bundle (1 rule) | per call | 4.05 | 2.19 | 2.26 | 1.85x |
| canonicalize + digest, 1000-rule bundle | per call | 1,588.8 | 988.8 | 1,192.7 | 1.61x |
| coverage, fixture bundle + receipt (R01) | per call | 4.89 | 7.24 | 2.90 | 0.68x |
| coverage, 1000-rule bundle + receipt | per call | 1,982.2 | 2,661.8 | 1,662.8 | 0.74x |
| import 10,000 events (8,000 distinct), in memory | per batch | 57,602.0 | 91,488.6 | 61,859.8 | 0.63x |
| import 10,000 events into the SQLite store (synchronous=FULL, one transaction per event) | per batch | — | 585,528.7 | — | — |

## Findings

- Through the Python API, Dhrithi is **slower** than the reference in 3 of 5 compared operations (speed-up below 1x). The boundary (serialize the arguments in Python, parse them strictly in Rust, hand the result back to Python) costs more than the work itself.
- The Rust core alone is also slower than the reference for: import 10,000 events (8,000 distinct), in memory. The reference's canonical form comes from CPython's C-implemented `json.dumps`; the core additionally runs the strict reader and closed-schema validation on every call.
- These rows time one call per record from Python objects. The bytes-in and batch entry points, which cross into Rust once, are faster than the reference; they are measured in `ledger-RESULTS.md`. Rust was chosen for the strict reader, one implementation behind every binding, and the store's correctness under concurrency (see `docs/adr/0001-rust-core.md`).
- The SQLite figure is dominated by one durable (`synchronous=FULL`) transaction per event; the batch import (`record_events`) is measured in `ledger-RESULTS.md`.
