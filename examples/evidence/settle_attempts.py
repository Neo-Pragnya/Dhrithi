"""Settling reservations: dispatched, a terminal outcome, a release that refunds, and what is refused.

After a reservation is admitted, the runtime reports what happened to it with dhrithi.settlement/1 commands.
Synthetic inputs; an in-memory store.
"""

import dhrithi
from dhrithi import ReservationRequest, observe, reserve, settlement

BUNDLE = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
store = dhrithi.EvidenceStore.memory("acme")


def attempt(n: int) -> ReservationRequest:
    return ReservationRequest(
        producer="fixture-runtime",
        deployment_id="guide-canary-01",
        subject="guide-agent",
        release_id="guide-r7",
        bundle_sha256=BUNDLE,
        run_id="guide-17",
        trace_id="trace-17",
        rule_id="retrieval-attempt-ceiling",
        operation="retrieve",
        action_key=f"guide-17/retrieve/{n}",
        action_id=f"action-{n}",
        lease_id="lease-a",
        epoch=1,
        worker_id="worker-a",
        limit_inclusive=3,
        time=f"2026-01-01T00:00:0{n}Z",
    )


def report(n: int, observation: str, lease: str = "lease-a") -> None:
    out = observe(
        store,
        settlement(
            "guide-17",
            f"guide-17/retrieve/{n}",
            observation,
            lease_id=lease,
            epoch=1,
            time="2026-01-01T00:00:30Z",
        ),
    )
    print(
        f"attempt {n} {observation:<10} -> {out.status:<17} state {out.state!s:<10} "
        f"used {out.used} refunded {out.refunded} reason {out.reason}"
    )


for n in (1, 2, 3):
    print(f"reserve attempt {n}:", reserve(store, attempt(n)).status)
print()

report(1, "dispatched")  # the call was sent
report(1, "timeout")  # it timed out: the attempt stays counted
report(1, "timeout")  # the same terminal again: a duplicate, nothing changes
report(1, "succeeded")  # a different terminal: refused, the first one is kept
report(2, "succeeded")  # never dispatched: an outcome cannot come first
report(2, "released")  # never dispatched, so released: the slot comes back
report(3, "dispatched")
report(3, "released")  # already sent: a dispatched attempt cannot be refunded
report(3, "dispatched", lease="lease-b")  # another lease may not write
report(9, "dispatched")  # no such reservation
print()

print("attempt 4 after the refund:", reserve(store, attempt(4)).status)
