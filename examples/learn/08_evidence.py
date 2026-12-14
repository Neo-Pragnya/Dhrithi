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
