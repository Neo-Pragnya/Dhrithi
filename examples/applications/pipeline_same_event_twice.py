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
