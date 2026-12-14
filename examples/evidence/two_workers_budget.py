"""Two workers, one budget: reservations against one ceiling, a refused fourth attempt, a replay, and fencing.

Two workers of one agent run ("guide-17") share the rule "at most 3 retrieval attempts per run". Each attempt is
reserved in the budget ledger before it is sent. Synthetic inputs; an in-memory store.
"""

import dataclasses

import dhrithi
from dhrithi import ReservationRequest, budget_state, grant_epoch, reserve

BUNDLE = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
store = dhrithi.EvidenceStore.memory("acme")


def attempt(n: int, worker: str, lease: str, epoch: int) -> ReservationRequest:
    """The reservation request for attempt n of run guide-17."""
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
        lease_id=lease,
        epoch=epoch,
        worker_id=worker,
        limit_inclusive=3,
        time=f"2026-01-01T00:00:0{n}Z",
    )


# Each worker holds a lease on the run; granting gives the lease its first fencing epoch.
print("epoch lease-a:", grant_epoch(store, "guide-17", "lease-a"))
print("epoch lease-b:", grant_epoch(store, "guide-17", "lease-b"))

# Four attempts, alternating workers, against one ceiling of 3.
for n, worker, lease in [
    (1, "worker-a", "lease-a"),
    (2, "worker-b", "lease-b"),
    (3, "worker-a", "lease-a"),
    (4, "worker-b", "lease-b"),
]:
    out = reserve(store, attempt(n, worker, lease, 1))
    print(
        f"attempt {n} by {worker}: {out.status:<8} used {out.used_before} -> {out.used_after}"
        f" | new_reservation {out.new_reservation} | {out.decision['action']}"
    )

# Worker A's acknowledgement for attempt 1 was lost, so it sends the same request again.
replay = reserve(
    store, dataclasses.replace(attempt(1, "worker-a", "lease-a", 1), time="2026-01-01T00:00:09Z")
)
print(
    "attempt 1 again:",
    replay.status,
    "| admitted",
    replay.admitted,
    "| used",
    replay.used,
    "| same decision:",
    replay.decision_id,
)

# The same action key with a different request is not a retry: it is refused.
other = dataclasses.replace(attempt(1, "worker-a", "lease-a", 1), operation="search")
print("attempt 1 as 'search':", reserve(store, other).status)

# Worker A stalls; its lease is handed to a replacement, which gets epoch 2.
print("epoch lease-a, replacement:", grant_epoch(store, "guide-17", "lease-a"))
stale = reserve(store, attempt(5, "worker-a", "lease-a", 1))
print("old worker-a, epoch 1:", stale.status, "| reason", stale.reason, "| used", stale.used)

state = budget_state(store, "guide-17")
print(
    "ledger:",
    state.ledgers[0]["rule_id"],
    "used",
    state.used("retrieval-attempt-ceiling"),
    "of",
    state.ledgers[0]["limit_inclusive"],
)
print("reservations:", [(r["action_key"].split("/")[-1], r["state"]) for r in state.reservations])
print("audit log entries:", len(state.events))
print("decision events stored:", len(store.events()))
