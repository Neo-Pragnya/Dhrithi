---
title: "8. Keeping evidence"
description: "The evidence store keeps decision events; a repeated delivery is recognised as a duplicate and a changed one as a conflict, so retries do no harm."
---

# 8. Keeping evidence, and why a repeated delivery does no harm

Decision events have to be kept somewhere, so they can be counted and checked later. In real systems a message is
often delivered **more than once**: a sender retries after a timeout, a queue redelivers after a restart. If each
delivery were stored as new, one decision would count twice. Dhrithi's **evidence store** prevents that. Time:
about 10 minutes. The script is [`examples/learn/08_evidence.py`](../../examples/learn/08_evidence.py).

## What "the same event" means

The store identifies an event by its **key**: the tenant, the deployment, the schema major, the producer and the
`event_id`. It also keeps the digest of the event's canonical bytes ([lesson 4](04-the-same-bytes-everywhere.md)).
When an event arrives:

| The store already has … | Result | What happens |
| --- | --- | --- |
| nothing under this key | `accepted` | Stored, with a receipt (sequence number and digest) |
| this key with the same digest | `duplicate` | Nothing new is stored; the original receipt comes back |
| this key with a different digest | `conflict` | The first payload is kept; the new one is written to a conflict record |

So a retry is harmless, and a real disagreement (two different payloads claiming to be the same event) is kept
and visible instead of being silently overwritten.

## Run it

The script imports the fixture's decision event three times into an in-memory store: as it is, again unchanged,
and again with a different `time`.

<!-- example: learn/08_evidence.py -->
```python
"""Lesson 8: keeping evidence, and why a repeated delivery does no harm.

Imports one decision event into an in-memory evidence store three times: as it is, again unchanged, and again
with a changed payload under the same event ID. Run from the examples/learn/ folder.
"""

import json
from pathlib import Path

import dhrithi

event = json.loads(Path("../data/decision.json").read_text(encoding="utf-8"))
store = dhrithi.EvidenceStore.memory("tenant-a", "guide-canary-01")

first = dhrithi.record_event(store, event)
print("first delivery: ", first.status)

again = dhrithi.record_event(store, event)
print("same again:     ", again.status, "| same receipt:", again.receipt == first.receipt)

changed = dict(event, time="2026-01-01T00:00:10Z")
clash = dhrithi.record_event(store, changed)
print("changed payload:", clash.status)

print("events stored:  ", len(store.events()))
print("conflicts kept: ", len(store.conflicts()))
conflict = store.conflicts()[0]
print("first payload kept:", conflict.original_sha256 == first.receipt.payload_sha256)
```

What it prints:

<!-- expected: learn/08_evidence.py -->
```text
first delivery:  accepted
same again:      duplicate | same receipt: True
changed payload: conflict
events stored:   1
conflicts kept:  1
first payload kept: True
```

- The first delivery is `accepted`.
- The same delivery again is a `duplicate`, and it gets back the same receipt as the first.
- The changed payload under the same `event_id` is a `conflict`.
- The store holds one event and one conflict record, and the stored event is still the first payload.

## In memory or on disk

`EvidenceStore.memory(tenant, deployment)` is for tests and dry runs. `EvidenceStore.open(path, tenant,
deployment)` uses a SQLite file, and every import is one transaction. A handle is bound to one tenant; with a
deployment it is *pinned* to that deployment and refuses events for any other (`out_of_scope`).

## What you learned

- Delivery can repeat; the store makes that safe.
- Same key, same bytes: `duplicate`. Same key, different bytes: `conflict`, with the first payload kept.
- An invalid event is never stored as an event: `record_event` raises with its reason code, and the store logs
  the rejection (see `store.rejections()`). Input that never becomes JSON text, such as bytes that are not UTF-8,
  raises without a log entry ([open question 9](../open-questions.md#9-non-utf-8-deliveries-in-a-batch-import)).

Go deeper: the [Python API](../reference/python-api.md) lists the store's methods, and the
[batch API](../reference/batch-api.md) imports many events in one transaction.

**Next:** [9. Spending within a budget](09-spending-within-a-budget.md).
