---
title: "Evidence 9. Many at once"
description: "Import, digest and validate many raw JSON deliveries in one call, see one bad record kept apart from the rest, and read the measured speeds, including where a single call is slower than plain Python."
---

# Evidence 9. Many at once

A queue hands you deliveries in bunches, as raw bytes. Calling `record_event` once per delivery works, but each call
crosses from Python into Dhrithi's Rust core and back, and that crossing has a fixed cost. The **batch functions**
take a list of byte strings, cross once, and give one answer per item, in input order. One bad item never spoils the
others. Time: about 15 minutes.

## The functions

| Function | Takes | Gives, per item |
| --- | --- | --- |
| `record_events(store, items)` | a list of bytes | an `ImportOutcome` (`accepted`, `duplicate`, `conflict`), or the error `record_event` would have raised |
| `digest_many(items)` | a list of bytes | the canonical SHA-256, or a `ValidationError` |
| `validate_many(items, kind=None)` | a list of bytes | a `RecordCheck`: `valid`, `kind`, `sha256`, `codes` |
| `assess_coverage_many(bundle, receipts, deployments)` | one bundle, many receipts | a `CoverageSummary` |

Each gives exactly the answer of the single-record function for the same input. The test suite compares the two.

## Run it

[`examples/evidence/batch_import.py`](../../examples/evidence/batch_import.py) builds six deliveries: the decision
event, the same bytes again, a changed copy, a second event, a copy with a duplicate key, and two bytes that are not
UTF-8 text. Synthetic inputs.

<!-- example: evidence/batch_import.py -->
```python
"""Many at once: import six deliveries in one call, digest and validate a batch, and see one bad record kept apart.

The deliveries are raw JSON bytes, as a queue would hand them over: the synthetic decision event, the same bytes
again, a changed copy, a second event, a copy with a duplicate key, and bytes that are not UTF-8 text.
Every answer equals what the single-record functions give for the same input.
"""

import json
from pathlib import Path

import dhrithi

raw = Path("data/decision.json").read_bytes()
resent = Path("data/decision-resent.json").read_bytes()
event = json.loads(raw)
second = json.dumps(dict(event, event_id="evt-005", action_id="action-005")).encode("ascii")
duplicate_key = raw.replace(b'"current": 3,', b'"current": 3,\n  "current": 2,')
not_text = b"\xff\xfe"

deliveries = [raw, raw, resent, second, duplicate_key, not_text]

store = dhrithi.EvidenceStore.memory("acme")
batch = dhrithi.record_events(store, deliveries)
print("statuses:", list(batch.statuses))
print("counts:", batch.counts())
print("item 1:", batch[1].status, "| sequence", batch[1].receipt.sequence)
print("item 4:", type(batch[4]).__name__, batch[4].code)
print("item 5:", type(batch[5]).__name__, batch[5].code)
print(
    "stored:",
    len(store.events()),
    "| conflicts:",
    len(store.conflicts()),
    "| rejections:",
    len(store.rejections()),
)
print()

digests = dhrithi.digest_many([raw, duplicate_key, second])
for d in digests:
    print("digest:", d if isinstance(d, str) else f"{type(d).__name__} {d.code}")
print("same as content_digest:", digests[0] == dhrithi.content_digest(event))
print()

for check in dhrithi.validate_many([raw, duplicate_key]):
    print("check:", check.valid, check.kind, check.sha256, list(check.codes))
```

<!-- expected: evidence/batch_import.py -->
```text
statuses: ['accepted', 'duplicate', 'conflict', 'accepted', 'rejected', 'rejected']
counts: {'accepted': 2, 'duplicate': 1, 'conflict': 1, 'rejected': 2}
item 1: duplicate | sequence 1
item 4: ValidationError duplicate_key
item 5: ValidationError invalid_json
stored: 2 | conflicts: 1 | rejections: 2

digest: 62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f
digest: ValidationError duplicate_key
digest: ce19cbf995132d7c4e18b7965d08338208890e3c7868c14a4f9957dc256ad0e7
same as content_digest: True

check: True decision 62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f []
check: False None None ['duplicate_key']
```

## What each line tells you

1. **`statuses`.** One entry per delivery, in order. Items 0 to 3 follow the rules of lesson 1, and they apply
   inside the batch too: item 1 repeats item 0 within the same call and is a `duplicate`; item 2 is a `conflict`.
   Items 4 and 5 are `rejected`.
2. **`counts`.** The same, totalled.
3. **`item 1: duplicate | sequence 1`.** The item is the full `ImportOutcome`, receipt included.
4. **`item 4: ValidationError duplicate_key`, `item 5: ValidationError invalid_json`.** A refused item holds the
   error object, not an outcome, so you can read its `code`. Both rejections are logged in the store.
5. **`stored: 2 | conflicts: 1 | rejections: 2`.** The whole batch was one store transaction. If the store itself
   had failed, none of it would have been kept.
6. **`digest_many`.** The duplicate-key copy gets its error in its slot; the items around it get their digests. The
   first digest equals `content_digest` of the parsed event: the bytes path and the object path agree.
7. **`validate_many`.** A `RecordCheck` per item. `valid`, `kind` and `sha256` are plain values; the full list of
   issues is built only if you read it.

One difference from a loop of `record_event`: the batch takes bytes, so a delivery that is not UTF-8 is logged as an
`invalid_json` rejection and reported in its slot. `record_event` also accepts bytes, but decodes them before the
native call, so such a delivery raises `invalid_json` there and no rejection is logged. See
[Open questions](../open-questions.md) §9.

## How fast

These numbers come from the committed tables in [`benchmarks/`](../../benchmarks/README.md), measured on one machine
(Apple M3 Ultra, macOS 27.2, Python 3.12.11, release build) against pure-Python reference functions, with dhrithi
0.1.1. They describe that machine, not a production system. Speed-up is the reference time divided by Dhrithi's
time; above 1x, Dhrithi is faster.

| Operation | Reference µs | Dhrithi µs | Speed-up |
| --- | ---: | ---: | ---: |
| Bytes to validated digest, batch | 9.84 | 1.41 | 7.0x |
| Decision validation, batch | 61.90 | 1.74 | 35.5x |
| Coverage, batch (per receipt) | 10.76 | 4.28 | 2.5x |
| In-memory import, batch (per event) | 10.30 | 2.58 | 4.0x |
| In-memory import, one call per event, from bytes | 10.30 | 8.33 | 1.2x |
| Canonicalize + digest, 1-rule bundle, from objects | 4.05 | 2.19 | 1.8x |
| Canonicalize + digest, 1000-rule bundle, from objects | 1,588.8 | 988.8 | 1.6x |
| Window projection, series of 100,000 | 342,245 | 28,875 | 11.9x |
| SLO burn rate, 100,000 windows | 79,760 | 20,870 | 3.8x |
| One observation window | 26.81 | 17.37 | 1.5x |
| One SLO window | 12.01 | 9.19 | 1.3x |
| **One coverage call, from bytes** | 10.76 | 11.74 | **0.92x** |
| **One coverage call, 1-rule fixture, from objects** | 4.89 | 7.24 | **0.68x** |
| **One coverage call, 1000-rule bundle, from objects** | 1,982.2 | 2,661.8 | **0.74x** |
| **In-memory import, 10,000 events one call each, from objects** | 57,602 | 91,489 | **0.63x** |
| SQLite import, FULL durability, batch | — | 7.86 per event | — |
| SQLite import, FULL durability, one call per event | — | 70.05 per event | — |

### Where Dhrithi is slower than plain Python

The four rows in bold are **slower than the pure-Python reference**. All of them are single calls made from Python:

- **One coverage call** is slower in every form measured: 0.92x from bytes, 0.68x on the 1-rule fixture and 0.74x
  on the 1000-rule bundle from Python objects. Dhrithi reads both records strictly, validates the whole receipt
  against its closed schema, and builds a full report; the reference reads only the fields it needs. From objects,
  Dhrithi must also turn them back into JSON for the core.
- **Importing 10,000 events one call at a time from Python objects** is 0.63x. Each event is validated against the
  closed decision schema and joined to its scope before it is stored; the reference only classifies it.

The Rust core alone takes 2.90 µs for the 1-rule coverage case and 61,860 µs for the 10,000-event import, so most of
the extra time in those rows is the cost of crossing between Python and Rust, not of the rules.

### What to do with that

| You have | Use | Measured |
| --- | --- | --- |
| Many deliveries as bytes | `record_events` | 4.0x the reference per event in memory; 7.86 µs per event into SQLite at full durability, against 70.05 µs one call at a time |
| Many records to digest or check | `digest_many`, `validate_many` | 7.0x and 35.5x |
| Many receipts for one bundle | `assess_coverage_many` | 2.5x, where a single call is 0.92x |
| One delivery as bytes | `record_event` with the bytes | 1.2x |

The SQLite rows show where the time goes when every commit is synced to disk: one transaction for the whole batch
instead of one per event.

## Threads and durability

- Batches of 64 or more are prepared in parallel on Dhrithi's own thread pool, then stored in input order. The
  results never depend on the thread count. `DHRITHI_THREADS=1` turns parallelism off; any other positive integer
  sets the pool size.
- `EvidenceStore.open(..., durability="full")` is the default: every commit is synced. `durability="normal"` may
  lose the last commits on power failure but never corrupts the file. Nothing else changes durability.

## Common mistakes

- **Decoding bytes to text first.** Hand the bytes over as they arrived; the batch reads them strictly and reports
  non-UTF-8 input in its slot.
- **Expecting a batch to stop at the first bad item.** It never does. Check each slot, or `counts()`.
- **Reading the speed-ups as a promise for one call.** One call from Python can be slower than plain Python; the
  gain is in batches and bytes.

## What you learned

- Batch functions take a list of bytes, cross into Rust once, and answer per item in input order.
- A bad item holds its error in its slot; a batch import is one store transaction.
- Batches and bytes are faster than the reference; single coverage calls and per-event imports from objects are
  still slower, and the tables say by how much.

This is the last lesson. [Where this applies](../applications/retrying-agent-attempts.md) shows a retrying agent that
must not exceed its attempts, and [audit hand-over](../applications/audit-handover.md) a folder handed to an
auditor. The exact rules are in the [batch API reference](../reference/batch-api.md).
