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
