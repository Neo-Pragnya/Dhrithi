"""Lesson 9: spending within a budget.

Reserves retrieval attempts against a limit of 3 for one run: three are admitted, the fourth is rejected, and a
retransmitted request gets its earlier answer back without spending anything. Run from the examples/learn/
folder.
"""

import dhrithi

store = dhrithi.EvidenceStore.memory("tenant-a", "guide-canary-01")
BUNDLE = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"


def request(n: int, worker: str = "worker-a") -> dhrithi.ReservationRequest:
    """The reservation for attempt n of run guide-17 (action_key names the attempt)."""
    return dhrithi.ReservationRequest(
        producer="runtime-1",
        deployment_id="guide-canary-01",
        subject="guide-agent",
        release_id="guide-r7",
        bundle_sha256=BUNDLE,
        run_id="guide-17",
        trace_id=f"trace-17-{n}",
        rule_id="retrieval-attempt-ceiling",
        operation="retrieve",
        action_key=f"guide-17/retrieve/{n}",
        action_id=f"action-{n}",
        lease_id="lease-a",
        epoch=1,
        worker_id=worker,
        limit_inclusive=3,
        time=f"2026-01-01T00:00:0{n}Z",
    )


for n in (1, 2, 3, 4):
    out = dhrithi.reserve(store, request(n))
    print(
        f"attempt {n}: {out.status:9} used {out.used_before} -> {out.used_after} of {out.limit_inclusive}"
    )

# The same attempt sent again (a retry of the message, from another worker) is a replay: nothing new is spent.
out = dhrithi.reserve(store, request(2, worker="worker-b"))
print(f"attempt 2 again: {out.status} | new_reservation: {out.new_reservation} | used: {out.used}")

# Every admission and rejection was also written as a decision event.
actions = [e.payload["action"] for e in store.events()]
print("decision events:", actions)
