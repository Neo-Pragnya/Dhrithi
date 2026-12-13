# Benchmarks

Every number here is measured on one machine: Apple M3 Ultra, macOS 27.2, Python 3.12.11, rustc 1.100.0, with a
release build. The pure-Python reference functions are the specification's (`Lab/check_specs.py`), or a
reference written for the signal records. Outputs are checked equal before timing, and each time is a best or a
median of several runs. None of this describes a production system.

| File | Script | What it measures |
| --- | --- | --- |
| [RESULTS.md](RESULTS.md) | `make bench` (needs `SPEC_VAULT`) | One call per record from Python objects: digest, coverage, in-memory and SQLite import, plus the Rust core alone |
| [ledger-RESULTS.md](ledger-RESULTS.md) | `benchmarks/ledger_bench.py` | The same operations from raw bytes, one call and batch, against the first build and the reference; SQLite batch import; reservation throughput |
| [signals-RESULTS.md](signals-RESULTS.md) | `make bench-signals` | Observation windows and SLO evaluation, one window and series of 1,000 to 100,000 |

## Summary

Speed-up is the reference time divided by Dhrithi's time, through the public Python API. Above 1x, Dhrithi is
faster.

| Operation | Reference µs | Dhrithi µs | Speed-up | Source |
| --- | ---: | ---: | ---: | --- |
| Bytes to validated digest, batch | 9.84 | 1.41 | 7.0x | ledger |
| Decision validation, batch | 61.90 | 1.74 | 35.5x | ledger |
| Coverage, batch (per receipt) | 10.76 | 4.28 | 2.5x | ledger |
| In-memory import, batch (per event) | 10.30 | 2.58 | 4.0x | ledger |
| In-memory import, one call per event, from bytes | 10.30 | 8.33 | 1.2x | ledger |
| Canonicalize + digest, 1-rule bundle, from objects | 4.10 | 2.26 | 1.8x | main |
| Canonicalize + digest, 1000-rule bundle, from objects | 1,564.6 | 1,061.0 | 1.5x | main |
| Window projection, series of 100,000 | 342,245 | 28,875 | 11.9x | signals |
| SLO burn rate, 100,000 windows | 79,760 | 20,870 | 3.8x | signals |
| One observation window | 26.81 | 17.37 | 1.5x | signals |
| One SLO window | 12.01 | 9.19 | 1.3x | signals |
| **One coverage call, from bytes** | 10.76 | 11.74 | **0.92x** | ledger |
| **One coverage call, 1-rule fixture, from objects** | 4.99 | 12.58 | **0.40x** | main |
| **One coverage call, 1000-rule bundle, from objects** | 1,933.9 | 3,978.6 | **0.49x** | main |
| **In-memory import, 10,000 events one call each, from objects** | 60,714 | 95,548 | **0.64x** | main |
| SQLite import, FULL durability, batch | — | 7.86 per event | — | ledger |
| SQLite import, FULL durability, one call per event | — | 70.05 per event | — | ledger |

### Where Dhrithi is slower, and why

The rows in bold are slower than the reference. All of them are single calls made from Python, where fixed costs
outweigh the work.

- **Coverage, one call.** Dhrithi reads both records strictly, validates the whole receipt against its closed
  schema, and builds a typed report with one object per rule and reason. The reference reads only the fields
  its vectors need. In the "from objects" rows the reference also starts from parsed dicts, while Dhrithi has
  to serialize them to JSON for the core. When the bundle text is the same as on the previous call, Dhrithi
  reuses the parsed bundle. Use `assess_coverage_many` to assess many receipts: it is 2.5x faster than the
  reference.
- **In-memory import, one call per event, from objects.** Dhrithi validates every event against the closed
  decision schema and joins it to its scope before it stores it. The reference only classifies the event.
  From bytes, one call per event is 1.2x faster than the reference, and `record_events` is 4.0x faster.
- **SQLite import.** There is no reference. Most of the time goes to the SQL itself, on the v1 table layout
  with its five-column unique text key. The batch speed is reported as measured.

The Rust core alone takes 2.77 µs for the 1-rule coverage case and 61,601 µs for the 10,000-event import (see
`RESULTS.md`). The slowness in those rows is the cost of the Python boundary, not of the rules.
