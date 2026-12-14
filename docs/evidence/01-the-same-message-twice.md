---
title: "Evidence 1. The same message twice"
description: "Why a message can arrive more than once, what counts as the same event, and how Dhrithi stores it exactly once and keeps a changed copy apart as a conflict."
---

# Evidence 1. The same message twice

Messages between programs get delivered more than once, and a record of evidence must not count them twice or
let a later copy overwrite the first. This page explains why repeats happen, what Dhrithi treats as *the same
event*, and the three answers its evidence store gives: `accepted`, `duplicate` and `conflict`. Reading time:
about 10 minutes. You need Dhrithi installed ([Install and first run](../learn/02-first-run.md)).

## Why the same message arrives twice

A runtime sends a decision event to a collector. The collector stores it and sends back "got it". If that
answer is lost (a network timeout, a restart, a full queue), the runtime cannot tell whether the event arrived.
The safe thing for it to do is to send it again. Most queues and message buses work this way. The name for it is
**at-least-once delivery**: every message arrives, and some arrive more than once.

So the receiving side must handle repeats. Two wrong answers are common:

- **Store every copy.** The evidence now says the runtime refused a fourth attempt twice. Counts are wrong.
- **Let the latest copy win.** If the copy differs from the first (a bug, a replay of an edited file, a clock
  that moved), the original record is silently replaced. An auditor can no longer see what was first reported.

Dhrithi does neither. It stores the first copy, recognises an exact repeat, and keeps a *different* copy apart as
a **conflict**, with both versions kept and named by their digests.

## In one picture

![Three deliveries of the key (fixture-runtime, evt-004): the first is accepted as sequence 1, the second has the same bytes and is a duplicate, the third has a different time and so different bytes, and is a conflict; the store keeps one event and one conflict record](../assets/figures/ev-redelivery.svg)

The figure is drawn from a real run on the synthetic files in
[`examples/evidence/data/`](../../examples/evidence/data/decision.json).

## What "the same event" means

Every decision event carries a `producer` (the program that wrote it) and an `event_id` (its name for this event).
Together they are the event's **key**. The store looks the key up inside a **namespace** made of three parts:

| Part | Here | Meaning |
| --- | --- | --- |
| `tenant` | `acme` | Whose evidence this is. You name it when you open the store. |
| `deployment_scope` | `*` | One deployment, if the store is pinned to it; `*` when it is not (lesson 2). |
| `schema_major` | `1` | The major version of the record format (`dhrithi.decision/1`). |

Then the store compares content. It does not compare the text as it arrived, because the same JSON can be written
in many ways (spaces, line breaks, the order of keys). It compares the SHA-256 of the **canonical bytes**: the one
fixed way Dhrithi writes any JSON document (keys sorted, no spaces, ASCII only). Two copies with the same canonical
bytes are the same event, however they were spelled.

| Key seen before? | Same canonical bytes? | Outcome | What the store does |
| --- | --- | --- | --- |
| no | — | `accepted` | Stores the event with the next sequence number. |
| yes | yes | `duplicate` | Nothing new. Returns the receipt of the original. |
| yes | no | `conflict` | Keeps the original unchanged. Writes a conflict record with both digests and the new payload. |

A delivery that is not a valid decision event at all is not an outcome: `record_event` raises an error, and the
store logs a **rejection** (reason code and the SHA-256 of the raw bytes, never the payload).

## Try it

The two input files differ in one field. `decision.json` is the decision event from the first lesson.
`decision-resent.json` has the same producer and event ID, but its `time` is one second later:

<!-- console: evidence -->
```console
$ diff data/decision.json data/decision-resent.json
12c12
<   "time": "2026-01-01T00:00:09Z",
---
>   "time": "2026-01-01T00:00:10Z",
```

This script delivers the event four times into an in-memory store. It is
[`examples/evidence/redelivery.py`](../../examples/evidence/redelivery.py), run from `examples/evidence/`:

<!-- example: evidence/redelivery.py -->
```python
"""Redelivery: the same decision event delivered twice is stored once; a changed copy is a conflict.

Reads data/decision.json and data/decision-resent.json (a synthetic fixture: the second file has the same
producer and event_id, but its "time" field differs). Uses an in-memory evidence store, so nothing is written
to disk. Prints every field of each outcome, as "The same message twice" explains.
"""

import json
from pathlib import Path

import dhrithi

event = json.loads(Path("data/decision.json").read_text(encoding="utf-8"))
resent = json.loads(Path("data/decision-resent.json").read_text(encoding="utf-8"))

store = dhrithi.EvidenceStore.memory("acme")

print("key:", event["producer"], event["event_id"])
print("changed field:", "time", event["time"], "->", resent["time"])
print()

# 1. First delivery: a new key, so the event is stored.
first = dhrithi.record_event(store, event)
print("1st delivery:", first.status)
print("  sequence:", first.receipt.sequence)
print(
    "  tenant / deployment_scope / schema_major:",
    first.receipt.tenant,
    "/",
    first.receipt.deployment_scope,
    "/",
    first.receipt.schema_major,
)
print("  payload_sha256:  ", first.receipt.payload_sha256)
print("  delivered_sha256:", first.delivered_sha256)

# 2. The same bytes again (a retry after a lost acknowledgement): nothing new is stored.
again = dhrithi.record_event(store, event)
print(
    "2nd delivery:",
    again.status,
    "| sequence:",
    again.receipt.sequence,
    "| same digest:",
    again.delivered_sha256 == first.receipt.payload_sha256,
)

# 3. The same key spelled differently (indented, keys reordered): same canonical bytes, still a duplicate.
respelled = json.dumps(event, indent=4, sort_keys=True)
print("3rd delivery (re-spelled):", dhrithi.record_event(store, respelled).status)

# 4. The same key with different content: a conflict. The first event stays as it was.
changed = dhrithi.record_event(store, resent)
print("4th delivery (changed):", changed.status)
print("  original_sha256:   ", changed.conflict.original_sha256)
print("  conflicting_sha256:", changed.conflict.conflicting_sha256)
print(
    "  conflict_id:",
    changed.conflict.conflict_id,
    "| original_sequence:",
    changed.conflict.original_sequence,
)
print()

# What the store holds now.
print("events stored:", len(store.events()))
print("stored time:", store.get(event["producer"], event["event_id"]).payload["time"])
kept = store.conflicts()[0]
print(
    "conflicts recorded:",
    len(store.conflicts()),
    "| conflicting time:",
    kept.conflicting_payload["time"],
)
```

Its output, exactly as the docs check records it:

<!-- expected: evidence/redelivery.py -->
```text
key: fixture-runtime evt-004
changed field: time 2026-01-01T00:00:09Z -> 2026-01-01T00:00:10Z

1st delivery: accepted
  sequence: 1
  tenant / deployment_scope / schema_major: acme / * / 1
  payload_sha256:   62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f
  delivered_sha256: 62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f
2nd delivery: duplicate | sequence: 1 | same digest: True
3rd delivery (re-spelled): duplicate
4th delivery (changed): conflict
  original_sha256:    62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f
  conflicting_sha256: 0608c19121398a8aac5872dd8c6362e31380e62776fc076348847d777b463d72
  conflict_id: 1 | original_sequence: 1

events stored: 1
stored time: 2026-01-01T00:00:09Z
conflicts recorded: 1 | conflicting time: 2026-01-01T00:00:10Z
```

## Reading the output

**The first delivery.** `record_event` returns an `ImportOutcome`:

| Field | Value here | Meaning |
| --- | --- | --- |
| `status` | `accepted` | A new key: the event is stored. |
| `receipt.sequence` | `1` | The store's own running number for this event. A redelivery returns the same number. |
| `receipt.tenant` | `acme` | The tenant the store handle was opened for. |
| `receipt.deployment_scope` | `*` | Not pinned to one deployment. |
| `receipt.schema_major` | `1` | Read as `dhrithi.decision/1`. |
| `receipt.payload_sha256` | `62ae4535…` | The digest of the event *as stored*. |
| `delivered_sha256` | `62ae4535…` | The digest of the delivery just made. Equal here, because this delivery is the stored one. |
| `conflict` | `None` | No conflict. |

`receipt.producer` and `receipt.event_id` are also there: the key.

**The second delivery** is the same bytes. Its status is `duplicate`, its receipt is the original one (sequence
`1`), and its `delivered_sha256` equals the stored digest. Nothing was written.

**The third delivery** is the same event written differently: indented with four spaces and keys sorted. The
canonical bytes are the same, so it is a `duplicate` too. Formatting never creates a conflict.

**The fourth delivery** changes `time`. Same key, different canonical bytes: `conflict`.

| Field | Value here | Meaning |
| --- | --- | --- |
| `conflict.original_sha256` | `62ae4535…` | The digest of the event the store keeps. |
| `conflict.conflicting_sha256` | `0608c191…` | The digest of the delivery that disagreed. |
| `conflict.conflict_id` | `1` | The conflict record's own number. |
| `conflict.original_sequence` | `1` | Which stored event it conflicts with. |

The outcome returned by `record_event` leaves `conflicting_payload` empty (`None`); the store keeps it, and
`store.conflicts()` returns it. That is how the last line can print the conflicting `time`.

**What the store holds.** One event, with the original time `00:00:09Z`, and one conflict record holding the
changed copy. Nothing was overwritten.

## Step through it

Pick what arrives and step through the deliveries. Each outcome was recorded from a real call to
`dhrithi.record_event`. (On GitHub, where the stepper does not run, the same record is in the
[redelivery data](../../website/src/data/ev/redelivery.json).)

<!-- explainer: ev/redelivery -->

## What each outcome asks you to do

| Outcome | Is it a problem? | What to do |
| --- | --- | --- |
| `accepted` | No. | Nothing. |
| `duplicate` | No. A retry, handled. | Acknowledge the sender as for `accepted`, so it stops retrying. |
| `conflict` | Yes: two different records claim the same name. | Investigate the producer. Read both versions with `store.conflicts()`. The original stays the evidence of record. |
| raises (`ValidationError`, `StoreError`) | The delivery is unusable, or not for this store. | Read the reason code ([reason codes](../reference/reason-codes.md)); the store's `rejections()` log keeps the code and raw digest. |

On the command line, `dhrithi import` exits `0` when every file was accepted or a duplicate, `1` when any was a
conflict or rejected, and `2` for an input error such as a store opened the wrong way. Lesson 2 shows it.

## Common mistakes

- **Reusing an event ID for a new event.** The second event is reported as a conflict, not stored. Give every
  event its own ID; a retry must reuse the ID, a new event must not.
- **Changing a field on retry**, such as stamping a fresh `time` when resending. The retry becomes a conflict.
  Resend the stored bytes, or at least the same content.
- **Treating `duplicate` as an error.** It is the system working. Only `conflict` and rejections need attention.

## What you learned

- At-least-once delivery means repeats are normal. The store must recognise them.
- The same event = the same key `(producer, event_id)` in the same namespace, with the same canonical bytes.
- `accepted` stores, `duplicate` changes nothing, `conflict` keeps the first copy and records the second apart.

**Next:** [2. Your first evidence store](02-first-evidence-store.md): keep evidence on disk, across restarts,
and see how tenants and pinned handles keep namespaces apart. The full model is in
[Evidence store and redelivery](../concepts/evidence-store-and-redelivery.md).
