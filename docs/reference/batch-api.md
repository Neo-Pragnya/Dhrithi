# Bytes and batch API

> **In plain words.** These functions take raw JSON bytes, as a queue delivers them, and many records per call. They
> cross from Python into the Rust core once, answer per item in input order, and never let one bad item fail the
> rest. They give the same answers as the single-record functions. See
> [Evidence lesson 9](../evidence/09-many-at-once.md).

These functions take JSON as bytes, as it arrives, and handle many records per call. Each one gives the same
answers as the single-record functions in the [Python API](python-api.md). Tests compare the two on the same inputs
(`tests/test_ledger_fast_paths.py`, `crates/dhrithi-core/tests/ledger_fast_paths.rs`).

## Digests and validation

| Function | Returns |
| --- | --- |
| `digest_bytes(data)` | The canonical SHA-256 of JSON bytes |
| `canonicalize_bytes(data)` | `(canonical_bytes, sha256)` |
| `digest_many(items)` | `list[str \| ValidationError]` in input order. One bad record does not fail the others |
| `validate_bytes(data, kind=None)` | A `RecordCheck` |
| `validate_many(items, kind=None)` | `list[RecordCheck]` |

The digest is computed in one pass over the bytes. That pass does the strict read, the profile checks (duplicate
keys, floats, non-ASCII, unsafe integers, size and depth) and the canonical serialization, and builds no tree. The
SHA-256 is computed only after the read succeeds, so a duplicate key is refused before any digest exists.

`RecordCheck` has `valid`, `kind`, `schema` and `sha256` as plain values. Its `issues`, `codes` and `report()` (a
`ValidationReport`) are built only when read. `schema` follows the rule of `validate`: the record's own value when
it was refused for it (a newer major), else the schema of `kind` (see the [Python API](python-api.md)).

## Coverage

`assess_coverage_many(bundle, receipts, deployments)` assesses many receipts against one bundle. `deployments` is
one deployment ID for all receipts, or one per receipt. The bundle is read and digested once. Each item is a
`CoverageSummary` with `status`, and a `report` built only when read. That report equals `assess_coverage` for the
same inputs.

## Import

`record_events(store, events, *, bundle=None)` imports many decision events in **one store transaction** and
returns an `ImportBatch`. That is a sequence of per-event outcomes in input order, with `statuses` (a tuple of
strings) and `counts()`. The rules are those of `record_event`:
- the first delivery of a key is `accepted`;
- a later identical delivery is `duplicate`, and a later different one is `conflict`, including repeats inside the
  same batch;
- an invalid, out-of-scope or unjoined event is `rejected` and logged.

Each item is an `ImportOutcome`, or the `DhrithiError` that `record_event` would have raised. If the store itself
fails, the whole batch fails and none of it is kept.

For six deliveries (an event, the same bytes again, a changed copy, a second event, a copy with a duplicate key, and
bytes that are not UTF-8), [`examples/evidence/batch_import.py`](../../examples/evidence/batch_import.py) printed:

```text
statuses: ['accepted', 'duplicate', 'conflict', 'accepted', 'rejected', 'rejected']
counts: {'accepted': 2, 'duplicate': 1, 'conflict': 1, 'rejected': 2}
item 1: duplicate | sequence 1
item 4: ValidationError duplicate_key
item 5: ValidationError invalid_json
stored: 2 | conflicts: 1 | rejections: 2
```

Events are prepared (read, validated, canonicalized) in parallel for batches of 64 or more, then stored in input
order.

One difference from calling `record_event` in a loop: a delivery that is not UTF-8 is logged as an `invalid_json`
rejection and reported in its slot, because the batch takes bytes. `record_event` also accepts bytes, but decodes
them before the native call, so such a delivery raises `invalid_json` there and no rejection is logged. See
[Open questions](../open-questions.md) §9.

## Durability

`EvidenceStore.open(path, tenant, deployment_id=None, *, durability="full")` keeps the default, SQLite
`synchronous=FULL`. `durability="normal"` is an explicit, documented option: in WAL mode, a commit may be lost on
power failure, but the file is never corrupted. Nothing else changes durability.

## Threads

Batch entry points prepare independent records in parallel once a batch holds 64 records or more;
smaller batches run on the calling thread. Results are always in input order and never depend on the
thread count. The work runs on a thread pool owned by Dhrithi, never on rayon's global pool, so an
application's own rayon setup is left alone. The GIL is released for the whole call.

The environment variable `DHRITHI_THREADS` sets the pool size: a positive integer, read once per
process, when the first large batch runs. `DHRITHI_THREADS=1` turns parallelism off. If it is unset,
empty or not a positive integer, the pool uses the CPU count the operating system reports.

## Performance

[Evidence lesson 9](../evidence/09-many-at-once.md) quotes the summary table, including the rows where a single
call is slower than the pure-Python reference. Measured numbers, including the cases that are still slower than
plain Python, are in
[benchmarks/ledger-RESULTS.md](../../benchmarks/ledger-RESULTS.md).
