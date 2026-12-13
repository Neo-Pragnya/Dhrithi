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
| canonicalize + digest, fixture bundle (1 rule) | per call | 4.11 | 11.56 | 3.76 | 0.36x |
| canonicalize + digest, 1000-rule bundle | per call | 1,577.2 | 5,057.0 | 1,893.8 | 0.31x |
| coverage, fixture bundle + receipt (R01) | per call | 5.44 | 26.49 | 3.85 | 0.21x |
| coverage, 1000-rule bundle + receipt | per call | 1,968.9 | 10,052.1 | 2,058.7 | 0.20x |
| import 10,000 events (8,000 distinct), in memory | per batch | 58,906.5 | 209,458.9 | 87,523.0 | 0.28x |
| import 10,000 events into the SQLite store (synchronous=FULL, one transaction per event) | per batch | — | 992,819.9 | — | — |

## Findings

- Through the Python API, Dhrithi is **slower** than the reference in 5 of 5 compared operations (speed-up below 1x). The JSON-text bridge (serialize in Python, parse strictly in Rust, serialize the report, parse it again in Python) costs more than the work itself.
- The Rust core alone is also slower than the reference for: canonicalize + digest, 1000-rule bundle; coverage, 1000-rule bundle + receipt; import 10,000 events (8,000 distinct), in memory. The reference's canonical form comes from CPython's C-implemented `json.dumps`; the core additionally runs the strict reader and closed-schema validation on every call.
- No speed claim is made for 0.1.0. Rust was chosen for the strict reader, one implementation behind every binding, and the store's correctness under concurrency (see `docs/adr/0001-rust-core.md`), not for speed on these sizes.
- The SQLite figure is dominated by one durable (`synchronous=FULL`) transaction per event; a batch import is a Stage B candidate.
