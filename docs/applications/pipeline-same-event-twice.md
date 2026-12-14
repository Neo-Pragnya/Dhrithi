---
title: "A pipeline receives the same event twice"
description: "At-least-once delivery into a SQLite evidence store: redelivered events are recognised as duplicates, a reused event ID is kept as a conflict, and the file survives a restart."
---

# A pipeline that receives the same event twice

## The situation

Decision events reach an evidence pipeline through a queue that delivers **at least once**: if the pipeline does
not acknowledge a batch, the queue sends it again. The pipeline imports a batch, then crashes before it
acknowledges, so after the restart part of the batch arrives a second time, mixed with new events. Separately, a
faulty producer reuses an event ID for a different decision. The counts derived from the store must still be
right.

## What Dhrithi does

The evidence store identifies an event by its key (tenant, deployment, schema major, producer, `event_id`) and the
digest of its canonical bytes:

- same key, same digest → `duplicate`: nothing new is stored;
- same key, different digest → `conflict`: the first payload stays, the second is written to a conflict record;
- each batch is one SQLite transaction: it is kept whole or not at all.

So the pipeline needs no deduplication of its own, and a reused ID is visible instead of silently overwriting the
first decision.

## The script

[`examples/applications/pipeline_same_event_twice.py`](../../examples/applications/pipeline_same_event_twice.py)
runs the whole story against a SQLite file in a temporary folder:

<!-- example: applications/pipeline_same_event_twice.py -->
```python
"""Application: a pipeline that receives the same event twice.

A queue delivers decision events to an evidence pipeline at least once. The pipeline imports a batch into a SQLite
evidence store, then crashes before it acknowledges the batch, so the queue delivers part of it again together
with new events. Later a faulty producer reuses an event ID for a different decision. The script shows that the
store ends up with each decision once, that the clash is kept rather than overwritten, and that the file survives a
reopen. All inputs are synthetic. Run from the examples/applications/ folder; the store is a temporary file.
"""

import json
import tempfile
from pathlib import Path

import dhrithi

DATA = Path("../data")
bundle = json.loads((DATA / "contract.json").read_text(encoding="utf-8"))
template = json.loads((DATA / "decision.json").read_text(encoding="utf-8"))


def event(n, current):
    """Decision event n of run guide-17: admitted if current + 1 fits the limit of 3, else rejected."""
    action = "admit_before_dispatch" if current + 1 <= 3 else "reject_before_dispatch"
    return dict(
        template,
        event_id=f"evt-00{n}",
        action_id=f"action-00{n}",
        time=f"2026-01-01T00:00:0{n}Z",
        current=current,
        action=action,
    )


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "evidence.db"

    with dhrithi.EvidenceStore.open(path, "tenant-a", "guide-canary-01") as store:
        first = dhrithi.record_events(store, [event(1, 0), event(2, 1), event(3, 2)], bundle=bundle)
        print("first delivery: ", first.statuses)
        # The pipeline crashes here, before acknowledging. The queue redelivers 2 and 3, plus a new event 4.
        again = dhrithi.record_events(store, [event(2, 1), event(3, 2), event(4, 3)], bundle=bundle)
        print("redelivery:     ", again.statuses)
        # A faulty producer reuses evt-004 for a different decision.
        clash = dhrithi.record_events(store, [event(4, 2)], bundle=bundle)
        print("reused event ID:", clash.statuses)

    # Reopen the file, as the restarted pipeline would.
    with dhrithi.EvidenceStore.open(path, "tenant-a", "guide-canary-01") as store:
        events = store.events()
        print("events kept:    ", [e.receipt.event_id for e in events])
        print("sequence:       ", [e.receipt.sequence for e in events])
        conflict = store.conflicts()[0]
        kept = store.get(conflict.producer, conflict.event_id)
        print(
            "conflict on:    ",
            conflict.event_id,
            "| first payload kept:",
            kept.payload["current"] == 3,
        )
```

What it prints:

<!-- expected: applications/pipeline_same_event_twice.py -->
```text
first delivery:  ('accepted', 'accepted', 'accepted')
redelivery:      ('duplicate', 'duplicate', 'accepted')
reused event ID: ('conflict',)
events kept:     ['evt-001', 'evt-002', 'evt-003', 'evt-004']
sequence:        [1, 2, 3, 4]
conflict on:     evt-004 | first payload kept: True
```

## Reading the result

- **First delivery**: three new events, all `accepted`.
- **Redelivery** after the crash: events 2 and 3 are `duplicate`, event 4 is new and `accepted`. Importing the
  same batch twice changed nothing.
- **Reused event ID**: a different decision under `evt-004` is a `conflict`.
- **After reopening the file**: four events, sequence numbers 1 to 4 with no gaps from the redelivery, and the
  conflict record names `evt-004`. The stored `evt-004` is still the first payload (`current` 3).

The pipeline can acknowledge after each batch commits. If it crashes before acknowledging, redelivery is
harmless.

## Practical notes

- Open every handle for a tenant the same way: pinned to a deployment, as here, or unpinned. Mixing them is refused
  (`store_scope_mode_mismatch`).
- The default durability is SQLite `synchronous=FULL`. See the [batch API reference](../reference/batch-api.md) for
  the documented alternative.
- Do not open the store file with another SQLite library in the same process while a Dhrithi handle on it is open;
  see the [Python API reference](../reference/python-api.md#evidence-store).

## Related

- [Lesson 8: keeping evidence](../learn/08-keeping-evidence.md)
- [Architecture: the store](../concepts/architecture.md#the-store)
