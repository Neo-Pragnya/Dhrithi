---
title: "12. Using it from a service"
description: "Records as bytes, many at a time: batch validation, coverage and import, telling a negative result from an exception, the size bound, and measured speed."
---

# 12. Using it from a service

A service receives records as bytes, often many at once, and must keep running when one of them is bad. This
lesson shows the calls made for that: batch functions that take bytes, how to tell a negative result from an
error, and the limits to plan for. Time: about 15 minutes. The script is
[`examples/learn/12_service.py`](../../examples/learn/12_service.py).

## Run it

<!-- example: learn/12_service.py -->
```python
"""Lesson 12: using Dhrithi from a service.

Handles records the way a service receives them: as bytes, many at a time. Shows batch validation, batch
coverage, a batch import, the difference between a negative result and an exception, and the size bound. Run from
the examples/learn/ folder.
"""

import json
from pathlib import Path

import dhrithi

DATA = Path("../data")
contract = (DATA / "contract.json").read_bytes()
receipt = (DATA / "receipt.json").read_bytes()
decision = (DATA / "decision.json").read_bytes()

# 1. Validate a batch of deliveries. One bad record does not stop the others; results keep input order.
checks = dhrithi.validate_many(
    [contract, receipt, b'{"schema": "dhrithi.receipt/1", "a": 1, "a": 2}']
)
for c in checks:
    print("validate_many:", c.valid, c.kind, c.codes, (c.sha256 or "")[:12])

# 2. Assess many receipts against one bundle: one deployment per receipt here.
summaries = dhrithi.assess_coverage_many(
    contract, [receipt, receipt], ["guide-canary-01", "guide-canary-02"]
)
print("assess_coverage_many:", [str(s.status) for s in summaries])

# 3. Import a batch of events in one store transaction. Repeats inside the batch count as redeliveries.
store = dhrithi.EvidenceStore.memory("tenant-a", "guide-canary-01")
changed = json.dumps(dict(json.loads(decision), time="2026-01-01T00:00:10Z")).encode()
batch = dhrithi.record_events(store, [decision, decision, changed, b"not json"])
print("record_events:", batch.statuses)
print("counts:", batch.counts())

# 4. A valid input with a bad outcome is a result. A malformed input is an exception with a code and issues.
report = dhrithi.assess_coverage(contract, receipt, "guide-canary-02")
print("negative result, no exception:", report.status)
try:
    dhrithi.assess_coverage(contract, b'{"schema": "dhrithi.receipt/1"}', "guide-canary-01")
except dhrithi.DhrithiError as err:
    print("exception:", type(err).__name__, err.code, "| issues:", len(err.issues))
    for issue in err.issues[:3]:
        print("  ", issue.code, issue.path)

# 5. A record is at most 1 MiB (1,048,576 bytes). A larger one is refused before it is parsed.
big = b'{"schema": "dhrithi.receipt/1", "producer": "' + b"x" * (1024 * 1024) + b'"}'
print("size", len(big), "->", dhrithi.validate(big).codes)
```

What it prints:

<!-- expected: learn/12_service.py -->
```text
validate_many: True contract () 259b66771e8a
validate_many: True receipt () 059d9659d976
validate_many: False None ('duplicate_key',) 
assess_coverage_many: ['supported', 'identity_mismatch']
record_events: ('accepted', 'duplicate', 'conflict', 'rejected')
counts: {'accepted': 1, 'duplicate': 1, 'conflict': 1, 'rejected': 1}
negative result, no exception: identity_mismatch
exception: ValidationError missing_field | issues: 6
   missing_field $.receipt.producer
   missing_field $.receipt.deployment_id
   missing_field $.receipt.subject
size 1048623 -> ('input_too_large',)
```

## 1. Batch validation

`validate_many` takes a list of records (bytes, text or mappings) and returns one `RecordCheck` per record, **in
input order**. A bad record does not stop the others: here the third has a repeated key and gets `valid: False`
with `duplicate_key`, while the first two are valid and come with their digests.

## 2. Batch coverage

`assess_coverage_many(bundle, receipts, deployments)` reads and digests the bundle once, then assesses each
receipt. `deployments` is one ID for all receipts, or one per receipt. Here the same receipt is `supported` for
`guide-canary-01` and `identity_mismatch` for `guide-canary-02`. Each item is a summary with `status`; its full
`report` is built only when you read it. An item can also be the `DhrithiError` for a malformed receipt, so check
with `isinstance` before reading `status`.

## 3. Batch import

`record_events(store, events)` imports many events in **one store transaction**. The rules are those of
[lesson 8](08-keeping-evidence.md), applied in input order, so repeats inside the batch count too: the second copy
is a `duplicate`, the changed one a `conflict`, and bytes that are not JSON are `rejected` and logged. `counts()`
sums them up. If the store itself fails, none of the batch is kept.

## 4. Negative results are not exceptions

This is the rule to build your error handling on:

- A **valid input with a bad outcome** returns normally: `identity_mismatch`, `insufficient_coverage`, a rejected
  admission, a conflict, a failed verdict. Your code reads the status.
- A **malformed input** raises a `DhrithiError`. `err.code` is the leading reason code and `err.issues` lists
  every problem with its path. Here a receipt with only a `schema` field has six missing fields.

So `except dhrithi.DhrithiError` catches bad input, and never hides a negative answer. The four exception
families, and every code, are in [lesson 5](05-validating-and-reason-codes.md).

## 5. Limits

| Limit | Value | Reason code |
| --- | --- | --- |
| Size of one record | 1 MiB (1,048,576 bytes) | `input_too_large` |
| Nesting depth | 32 | `nesting_too_deep` |
| Integers | ±(2^53 − 1) | `unsafe_integer` |

The size bound is checked before anything is parsed, so an oversized delivery costs almost nothing to refuse.

Batches of 64 records or more are prepared in parallel, on a thread pool Dhrithi owns, with the GIL released.
Results never depend on the thread count. `DHRITHI_THREADS=1` turns parallelism off.

## How fast

The project's committed benchmarks (one machine, release build, each Dhrithi output checked equal to a pure-Python
reference first) show where the time goes. From [benchmarks/README.md](../../benchmarks/README.md):

| Operation | Reference µs | Dhrithi µs | Speed-up |
| --- | ---: | ---: | ---: |
| Coverage, batch (per receipt) | 10.76 | 4.28 | 2.5x |
| In-memory import, batch (per event) | 10.30 | 2.58 | 4.0x |
| Decision validation, batch | 61.90 | 1.74 | 35.5x |
| **One coverage call, from bytes** | 10.76 | 11.74 | **0.92x** |
| **One coverage call, 1-rule fixture, from objects** | 4.89 | 7.24 | **0.68x** |
| **One coverage call, 1000-rule bundle, from objects** | 1,982.2 | 2,661.8 | **0.74x** |
| **In-memory import, 10,000 events one call each, from objects** | 57,602 | 91,489 | **0.63x** |

The rows in bold are **slower** than plain Python: a single call made from Python objects pays fixed costs (strict
reading, closed-schema validation, crossing into the core) that outweigh the work. The batch and bytes paths are
the fast ones. For a service, that means: pass bytes as they arrive, and use the `_many` functions and
`record_events` when you have more than one record.

## What you learned

- Use the batch functions with bytes; results come back in input order and one bad record does not stop the rest.
- Read statuses for negative answers; catch `DhrithiError` for malformed input.
- One record is at most 1 MiB. Single calls from Python objects are slower than plain Python; batches are faster.

Go deeper: [Bytes and batch API](../reference/batch-api.md).

**Next:** [13. Where to go next](13-where-to-go-next.md).
